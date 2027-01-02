import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from datetime import datetime
from html import unescape
from typing import Any
from xml.etree.ElementTree import ParseError

import aiohttp
from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from .const import COUNTY_CODE, MONTH_NUM, NOWCASTING_WARNING, NOWCASTING_WATCH

_LOGGER = logging.getLogger(__name__)

URL_XML = "https://www.meteoromania.ro/avertizari-xml.php"
# Short-term (about two hours) messages, which the same page lists below the others.
URL_NOWCASTING_XML = "https://www.meteoromania.ro/avertizari-nowcasting-xml.php"
HEADERS = {"User-Agent": "Mozilla/5.0"}

# Numeric ``culoare`` attribute -> colour name.
_COLOR_BY_CULOARE = {"0": "GALBEN", "1": "PORTOCALIU", "2": "ROSU"}

# Warning colour severity, most severe first, for rolling warnings up to their alert.
_COLOR_SEVERITY = {"ROSU": 3, "PORTOCALIU": 2, "GALBEN": 1, "NECUNOSCUT": 0}

# A warning block starts at this marker line inside an alert's HTML message.
_INTERVAL_MARKER = "interval de valabilitate"

# "COD GALBEN" colour header that precedes a warning block.
_COD_COLOR_RE = re.compile(r"^COD\s+(GALBEN|PORTOCALIU|ROȘU|ROSU)", re.IGNORECASE)
# Any "COD ..." line - marks the boundary between two warning blocks.
_COD_BOUNDARY_RE = re.compile(r"^COD\s+", re.IGNORECASE)
# Message-type headers that delimit blocks inside an element's HTML message.
# An INFORMARE opens an alert; ATENȚIONARE/AVERTIZARE blocks are its warnings.
_INFORMARE_HEADER_RE = re.compile(r"^INFORMARE\s+METEOROLOGIC", re.IGNORECASE)
_ATENTIONARE_HEADER_RE = re.compile(
    r"^(ATEN[ȚT]IONARE|AVERTIZARE)\s+METEOROLOGIC", re.IGNORECASE
)

# Tags that end a line on ANM's page; inline ones (span, strong) can sit mid-word.
_BLOCK_TAGS = ["p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]

# An informare "title" that only points at the text; it names no phenomenon.
_TITLE_POINTER_RE = re.compile(r"^conform\s+textului", re.IGNORECASE)
# Closing boilerplate of an informare ("ANM will update this message").
_UPDATE_FOOTER_RE = re.compile(
    r"\s*[ÎI]n\s+func[țţt]ie\s+de\s+evolu[țţt]ia\b.*?\bactualiza\s+prezentul\s+mesaj\s*\.?",
    re.IGNORECASE,
)


_MONTH_NAME = {int(num): name for name, num in MONTH_NUM.items()}


def _fold(text: str) -> str:
    """Lowercase without diacritics, so "Botoşani" and "Botoșani" compare equal."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


_CODE_BY_FOLDED_COUNTY = {
    _fold(name).replace("-", " "): code for name, code in COUNTY_CODE.items()
}
_COUNTY_NAME = "(?:" + "|".join(
    name.replace(" ", r"[\s-]+") for name in _CODE_BY_FOLDED_COUNTY
) + r")\b"
# "judetul X" / "judetului X" name one county; "judetele X, Y si Z" a list. Names
# elsewhere are localities ("Varadia de Mures" is in Arad), so they don't count.
_COUNTY_MENTION_RE = re.compile(
    rf"\bjudet(?:ul|ului)\s+{_COUNTY_NAME}"
    rf"|\bjudete(?:le|lor)\s+{_COUNTY_NAME}(?:(?:\s*,\s*|\s+)(?:si\s+)?{_COUNTY_NAME})*"
    r"|\bbucuresti\b"
)


class MeteoRomaniaApiError(Exception):
    """Raised when alert data cannot be retrieved or parsed."""


def _parse_judete(element) -> dict[str, int]:
    """Extract ANM's authoritative per-county codes from an ``<avertizare>``.

    Each alert element carries ``<judet cod="XX" culoare="N"/>`` children - the
    same per-county colouring ANM paints on the map - where ``culoare`` is
    0 (none), 1 (galben), 2 (portocaliu) or 3 (roșu). Returns ``{cod: culoare}``.
    This is exact and replaces the prose keyword heuristic for local relevance.
    """
    codes: dict[str, int] = {}
    for judet in element.findall("judet"):
        cod = judet.attrib.get("cod")
        culoare = judet.attrib.get("culoare", "")
        if cod and culoare.isdigit():
            codes[cod] = int(culoare)
    return codes


def _parse_zone(element) -> dict[str, int]:
    """Extract per-relief-zone codes from an ``<avertizare>``.

    ANM colours mountains/relief separately from the county lowland via
    ``<zona cod="XX_munte_1" culoare="N"/>`` children, whose ``cod`` matches the
    map's relief path ids. Returns ``{zone_id: culoare}`` (only non-zero kept).
    """
    codes: dict[str, int] = {}
    for zona in element.findall("zona"):
        cod = zona.attrib.get("cod")
        culoare = zona.attrib.get("culoare", "")
        if cod and culoare.isdigit() and int(culoare) > 0:
            codes[cod] = int(culoare)
    return codes


def _counties_named(area: str) -> set[str]:
    """Return the codes of the counties a nowcasting message's *area* names."""
    return {
        _CODE_BY_FOLDED_COUNTY[re.sub(r"[\s-]+", " ", name)]
        for mention in _COUNTY_MENTION_RE.findall(_fold(area))
        for name in re.findall(rf"\b{_COUNTY_NAME}", mention)
    }


def _format_moment(value: str) -> str:
    """'2027-01-02T10:50' -> '2 ianuarie, ora 10:50', as in the other messages."""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    return f"{moment.day} {_MONTH_NAME[moment.month]}, ora {moment:%H:%M}"


def _most_severe_color(warnings: list[dict]) -> str:
    """Return the most severe ``color_code`` among *warnings*.

    No alert carries a COD colour of its own - not even one opened by an
    INFORMARE header, whose block is an uncoloured preamble. ANM shows an alert
    with the colour of its highest-severity warning, so roll the warnings up the
    same way for the alert-level ``color_code``.
    """
    return max(
        (w.get("color_code", "NECUNOSCUT") for w in warnings),
        key=lambda c: _COLOR_SEVERITY.get(c, 0),
        default="NECUNOSCUT",
    )


class MeteoRomaniaApiClient:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        run_blocking: Callable[..., Awaitable[Any]] | None = None,
    ) -> None:
        """Bind the HTTP session and, inside Home Assistant, the executor.

        ``run_blocking`` (``hass.async_add_executor_job``) keeps the
        BeautifulSoup and XML parse of the whole feed off the event loop; without
        it, as in the tests and the standalone runner, the parse runs inline.
        """
        self._session = session
        self._run_blocking = run_blocking

    async def fetch_alerts(self):
        return await self._fetch_and_parse(URL_XML, self.parse)

    async def fetch_nowcasting(self) -> list[dict]:
        """Fetch the active nowcasting messages, one alert dict each."""
        return await self._fetch_and_parse(URL_NOWCASTING_XML, self.parse_nowcasting)

    async def _fetch_and_parse(self, url: str, parse: Callable[[bytes], Any]) -> Any:
        timeout = aiohttp.ClientTimeout(total=30, connect=10)
        try:
            xml_content = await self._fetch(url, timeout)
        except Exception as err:  # noqa: BLE001 - surface any fetch failure uniformly
            raise MeteoRomaniaApiError(f"Could not fetch alerts XML: {err}") from err
        if self._run_blocking is not None:
            return await self._run_blocking(parse, xml_content)
        return parse(xml_content)

    def parse(self, xml_content: bytes) -> dict:
        """Parse the raw ANM XML feed into the alert dict.

        Pure, synchronous and free of any network/HA dependency so it can be
        reused by the local ``tools/meteo_alerts_romania_parser.py`` runner.

        Each ``<avertizare>`` element is one alert. Inside an element the
        message text carries the structure: an ``INFORMARE`` block is the
        alert's own header and the ``ATENȚIONARE`` (COD) blocks that follow are
        its warnings. Elements without an INFORMARE are plain warning alerts.
        The ``<judet>``/``<zona>`` children carry ANM's authoritative per-county
        and per-relief colours.
        """
        try:
            root = ET.fromstring(xml_content)
        except (ParseError, DefusedXmlException) as err:
            raise MeteoRomaniaApiError(f"Could not parse alerts XML: {err}") from err

        alerts = {}
        alert_idx = 0
        for i, element in enumerate(root.findall(".//avertizare"), start=1):
            try:
                fallback_color = _COLOR_BY_CULOARE.get(
                    element.attrib.get("culoare", "").strip(), "NECUNOSCUT"
                )
                lines, soup = self._extract_lines(
                    unescape(element.attrib.get("mesaj", ""))
                )
                blocks = self._parse_blocks(
                    lines, self._detect_image_colors(soup), fallback_color
                )
            except Exception:  # noqa: BLE001 - one malformed element must not drop the rest
                _LOGGER.exception("Skipping malformed MeteoRomania avertizare %d", i)
                continue

            if not blocks:
                _LOGGER.warning("No warnings recognised in MeteoRomania avertizare %d", i)
                continue
            alert_idx += 1
            alert = self._build_alert(blocks)
            # ANM's authoritative per-county (and per-relief) codes ride along as
            # <judet>/<zona> children - used for local relevance and map colouring.
            county_codes = _parse_judete(element)
            if county_codes:
                alert["county_codes"] = county_codes
            zone_codes = _parse_zone(element)
            if zone_codes:
                alert["zone_codes"] = zone_codes
            alerts[f"alert {alert_idx}"] = alert

        return {
            "has_alerts": bool(alerts),
            "alert_count": len(alerts),
            **alerts,
        }

    def parse_nowcasting(self, xml_content: bytes) -> list[dict]:
        """Parse the nowcasting feed: each ``<avertizare>`` is one alert, one warning.

        Everything is in plain attributes here. The feed has no ``<judet>`` codes,
        so they are derived from the counties the area text names; when it names
        none, they are left out and local relevance falls back to the prose.
        """
        try:
            root = ET.fromstring(xml_content)
        except (ParseError, DefusedXmlException) as err:
            raise MeteoRomaniaApiError(f"Could not parse nowcasting XML: {err}") from err

        alerts = []
        for i, element in enumerate(root.findall(".//avertizare"), start=1):
            title = self._plain_text(element.attrib.get("semnalare", ""))
            area = self._plain_text(element.attrib.get("zona", ""))
            if not title:
                _LOGGER.warning("No text in MeteoRomania nowcasting message %d", i)
                continue
            color = _COLOR_BY_CULOARE.get(
                element.attrib.get("culoare", "").strip(), "NECUNOSCUT"
            )
            limits = (element.attrib.get(k, "") for k in ("dataInceput", "dataSfarsit"))
            warning = {
                "color_code": color,
                "interval": " \u2013 ".join(_format_moment(v) for v in limits if v),
                "title": title,
            }
            if area:
                warning["phenomena"] = area
            kind = _fold(element.attrib.get("numeTipMesaj", ""))
            alert = {
                "type": NOWCASTING_WARNING if kind.startswith("avertizare") else NOWCASTING_WATCH,
                "color_code": color,
                "warning 1": warning,
            }
            counties = _counties_named(area)
            if counties and color != "NECUNOSCUT":
                alert["county_codes"] = dict.fromkeys(sorted(counties), _COLOR_SEVERITY[color])
            alerts.append(alert)
        return alerts

    # ---------------- helpers ----------------

    def _plain_text(self, html: str) -> str:
        """Flatten an attribute's HTML to one line, without the trailing separator."""
        lines, _ = self._extract_lines(unescape(html))
        return re.sub(r"\s+([,;])", r"\1", " ".join(lines)).rstrip(" ;")

    async def _fetch(self, url: str, timeout: aiohttp.ClientTimeout) -> bytes:
        """Fetch a URL and return the response body as bytes."""
        async with self._session.get(url, headers=HEADERS, timeout=timeout) as resp:
            resp.raise_for_status()
            return await resp.read()

    def _parse_blocks(self, lines, image_colors, fallback_color):
        """Parse one element's HTML lines into a flat list of message blocks.

        Each block is one "Interval de valabilitate" section tagged with its
        ``kind`` ("informare" or "atentionare") from the most recent message
        header. Colour comes from a preceding "COD <colour>" header, else the
        next map image colour, else the element's ``culoare``; informare
        blocks carry no COD colour.

        A COD line always opens a warning. Without an interval of its own the
        warning takes the one stated for the whole message (or for the informare
        above it), and stays without one if the message states none.
        """
        blocks = []
        colors = iter(image_colors)
        pending_color = None
        kind = "atentionare"
        shared_interval = ""

        def block_color():
            nonlocal pending_color
            if pending_color:
                color, pending_color = pending_color, None
                return color
            if kind == "informare":
                return "NECUNOSCUT"
            image_color = next(colors, "NECUNOSCUT")
            return image_color if image_color != "NECUNOSCUT" else fallback_color

        i = 0
        while i < len(lines):
            line = lines[i]

            if _INFORMARE_HEADER_RE.match(line):
                kind = "informare"
                i += 1
                continue
            if _ATENTIONARE_HEADER_RE.match(line):
                kind = "atentionare"
                i += 1
                continue
            if _COD_COLOR_RE.match(line):
                pending_color = line.split()[1].replace("ROȘU", "ROSU")
                kind = "atentionare"
                i += 1
                if self._is_section_without_interval(lines, i):
                    block = {
                        "kind": kind,
                        "color_code": block_color(),
                        "interval": shared_interval,
                    }
                    i = self._read_block_text(block, lines, i)
                    blocks.append(block)
                continue

            if _INTERVAL_MARKER in line.lower():
                interval = self._clean_color_prefix(
                    line.split(":", 1)[1].strip() if ":" in line else line
                )
                next_i = i + 1
                # The interval value can be split across a stray line break:
                # either a bare "Interval de valabilitate:" with the date on the
                # next line, or a complete interval broken mid-value (e.g. "...: 1"
                # then "iulie, ora 12 - 1 iulie, ora 21"). A complete interval
                # always carries the "ora <time>" marker, so when it is missing the
                # value is a fragment - stitch the continuation line back on.
                if "ora" not in interval.lower() and next_i < len(lines):
                    nxt = lines[next_i]
                    if not (_COD_BOUNDARY_RE.match(nxt)
                            or _INTERVAL_MARKER in nxt.lower()
                            or "fenomen" in nxt.lower()
                            or _INFORMARE_HEADER_RE.match(nxt)
                            or _ATENTIONARE_HEADER_RE.match(nxt)):
                        cont = self._clean_color_prefix(nxt)
                        interval = f"{interval} {cont}".strip()
                        next_i += 1
                if (kind != "informare" and not pending_color and next_i < len(lines)
                        and _COD_COLOR_RE.match(lines[next_i])):
                    shared_interval = interval
                    i = next_i
                    continue
                if kind == "informare":
                    shared_interval = interval
                block = {"kind": kind, "color_code": block_color(), "interval": interval}
                i = self._read_block_text(block, lines, next_i)
                blocks.append(block)
                continue

            i += 1

        return blocks

    def _is_section_without_interval(self, lines, i):
        """True if the text from line *i* to the next COD or header states no interval."""
        start = i
        while i < len(lines):
            line = lines[i]
            if _INTERVAL_MARKER in line.lower():
                return False
            if (_COD_BOUNDARY_RE.match(line)
                    or _INFORMARE_HEADER_RE.match(line)
                    or _ATENTIONARE_HEADER_RE.match(line)):
                break
            i += 1
        return i > start

    def _read_block_text(self, block, lines, i):
        """Fill *block*'s title and phenomena from line *i* on; return the next index."""
        title, i = self._extract_warning_title(lines, i)
        block["title"] = self._clean_color_prefix(title)
        phenomena, i = self._extract_warning_phenomena(lines, i)
        if phenomena:
            block["phenomena"] = phenomena
        return i

    def _build_alert(self, blocks):
        """Build a single alert dict from one element's ordered blocks.

        An "informare" block, if present, supplies the alert's own header
        (type ``INFORMARE METEOROLOGICĂ`` with its interval/title/phenomena);
        otherwise the alert is a plain ``ATENȚIONARE METEOROLOGICĂ``. Every
        "atentionare" block becomes a numbered warning under the alert, and the
        alert's severity is that of its most severe warning.
        """
        informare = next((b for b in blocks if b["kind"] == "informare"), None)
        warnings = [b for b in blocks if b["kind"] != "informare"]
        color_code = _most_severe_color(warnings)

        if informare is not None:
            alert = {
                "type": "INFORMARE METEOROLOGICĂ",
                "interval": informare["interval"],
                "color_code": color_code,
            }
            title = informare.get("title", "")
            if title and not _TITLE_POINTER_RE.match(title):
                alert["title"] = title
            phenomena = _UPDATE_FOOTER_RE.sub("", informare.get("phenomena", "")).strip()
            if phenomena:
                alert["phenomena"] = phenomena
        else:
            alert = {
                "type": "ATENȚIONARE METEOROLOGICĂ",
                "color_code": color_code,
            }

        for idx, block in enumerate(warnings, start=1):
            warning = {
                "color_code": block["color_code"],
                "interval": block["interval"],
                "title": block["title"],
            }
            if block.get("phenomena"):
                warning["phenomena"] = block["phenomena"]
            alert[f"warning {idx}"] = warning

        return alert

    def _extract_lines(self, html):
        """Split the message into the lines a reader sees on ANM's page."""
        # Line breaks in the HTML source are plain spaces on the page.
        soup = BeautifulSoup(re.sub(r"\s+", " ", html), "html.parser")
        for br in soup.find_all("br"):
            br.replace_with("\n")
        for block in soup.find_all(_BLOCK_TAGS):
            block.insert_before("\n")
            block.insert_after("\n")

        lines = (" ".join(ln.split()) for ln in soup.get_text().split("\n"))
        return [ln for ln in lines if ln], soup

    def _detect_image_colors(self, soup):
        colors = []
        for img in soup.find_all("img"):
            src = (img.get("src") or "").lower()
            if "galben" in src:
                colors.append("GALBEN")
            elif "portocaliu" in src:
                colors.append("PORTOCALIU")
            elif "rosu" in src or "ro%c8%99u" in src:
                colors.append("ROSU")
            else:
                colors.append("NECUNOSCUT")
        return colors

    def _extract_warning_title(self, lines, j):
        """Return ``(title, next_index)`` from the "Fenomene vizate" line(s)."""
        title = ""
        if j < len(lines) and "fenomen" in lines[j].lower():
            line = lines[j]
            title = line.split(":", 1)[1].strip() if ":" in line else line.strip()
            j += 1
            # A bare "Fenomene vizate:" puts the phenomenon on the next line.
            if (not title and j < len(lines)
                    and "zone " not in lines[j].lower()
                    and "interval" not in lines[j].lower()):
                title = lines[j].strip()
                j += 1
        return title, j

    def _extract_warning_phenomena(self, lines, j):
        """Collect description lines until the next warning/section boundary."""
        desc = []
        while j < len(lines):
            line = lines[j]
            if (_COD_BOUNDARY_RE.match(line)
                    or _INTERVAL_MARKER in line.lower()
                    or line.upper().startswith("MESAJ")
                    or _INFORMARE_HEADER_RE.match(line)
                    or _ATENTIONARE_HEADER_RE.match(line)):
                break
            desc.append(line)
            j += 1
        return (" ".join(desc) if desc else ""), j

    def _clean_color_prefix(self, text):
        return re.sub(
            r"^COD\s+(GALBEN|PORTOCALIU|ROȘU|ROSU)\s*",
            "",
            text.strip(),
            flags=re.IGNORECASE,
        )
