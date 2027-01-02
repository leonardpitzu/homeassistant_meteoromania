import logging
import re

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    COD_COLOR,
    COLOR_EMOJI,
    COLOR_RGB,
    COUNTY_CODE,
    COUNTY_KEYWORDS,
    DOMAIN,
    GENERIC_NOTICE_LABEL,
    MONTH_NUM,
    NATIONWIDE_PATTERNS,
    NOWCASTING_WARNING,
    NOWCASTING_WATCH,
    PHENOMENA_MAP,
    UNLOCALIZED_ZONE_MARKERS,
)
from .coordinator import MeteoRomaniaConfigEntry, MeteoRomaniaDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MeteoRomaniaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([MeteoRomaniaSensor(entry.runtime_data, entry.entry_id)])


class MeteoRomaniaSensor(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:alert"
    # The full nationwide alert tree (plus per-county/relief code dicts and the
    # signed map URLs) is large and only useful live for the dashboard card;
    # keep it out of the recorder so history stores just the on/off state.
    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, coordinator: MeteoRomaniaDataUpdateCoordinator, entry_id: str):
        super().__init__(coordinator)
        self._entry_id = entry_id
        self._attr_unique_id = f"{entry_id}_alert"
        # Cache the (regex-heavy) attribute build for one coordinator update -
        # HA reads extra_state_attributes several times per update.
        self._attrs_cache_key: object = object()
        self._attrs_cache: dict = {}

    @property
    def is_on(self):
        return bool(self.coordinator.data and self.coordinator.data.get("has_alerts", False))

    @property
    def extra_state_attributes(self):
        cache_key = (self.coordinator.last_updated, self.coordinator.county)
        if cache_key == self._attrs_cache_key:
            return self._attrs_cache

        data = self.coordinator.data
        if not data:
            attrs = {"last_updated": self.coordinator.last_updated}
        else:
            county = self.coordinator.county
            alerts_list = _build_local_alerts(data, county) if county else None
            attrs = {
                **{key: _published(key, value) for key, value in data.items()},
                "last_updated": self.coordinator.last_updated,
            }
            if alerts_list is not None:
                attrs["local_alerts"] = alerts_list
                attrs["local_summary"] = _format_local_summary(alerts_list)

        self._attrs_cache_key = cache_key
        self._attrs_cache = attrs
        return attrs

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry_id)},
            name="MeteoRomania",
            manufacturer="Administrația Națională de Meteorologie",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://www.meteoromania.ro/"
        )


# ANM's per-county and per-relief code dicts drive the county filter and the map
# renderer straight from coordinator.data; publishing them as well only inflates
# every state update, so they are stripped on the way out.
_INTERNAL_ALERT_KEYS = frozenset({"county_codes", "zone_codes"})


def _published(key: str, value):
    """Strip an alert's internal-only keys; pass anything else through.

    Copies rather than deleting in place - these dicts belong to the coordinator
    and the map endpoint still reads the codes from them.
    """
    if not (key.startswith("alert ") and isinstance(value, dict)):
        return value
    return {k: v for k, v in value.items() if k not in _INTERNAL_ALERT_KEYS}


# ── Diacritics transliteration ─────────────────────────────────────────
_RO_DIACRITICS = str.maketrans(
    "ăâîșțĂÂÎȘȚşţŞŢ",
    "aaistAAISTstST",
)


def strip_diacritics(text: str) -> str:
    """Replace Romanian diacritical characters with ASCII equivalents."""
    return text.translate(_RO_DIACRITICS)


def _truncate_words(text: str, limit: int = 46) -> str:
    """Truncate *text* to at most *limit* chars without cutting a word in half."""
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(' ', 1)[0]
    return (cut or text[:limit]).rstrip(' ,;-')


# Legacy cedilla letters, which ANM mixes with the comma-below ones in one message.
_CEDILLA = str.maketrans("şţŞŢ", "șțȘȚ")
# Sentence end: a full stop after a letter and before a capital. ANM sometimes drops
# the space ("20 cm.În nordul"), and "15...35" must stay whole.
_SENTENCE_END_RE = re.compile(r"(?<=[^\W\d])\.\s*(?=[A-ZĂÂÎȘȚ])")
# Every region term known for any county: tells whether a text is localized at all.
_ALL_REGION_KEYWORDS = sorted({kw for kws in COUNTY_KEYWORDS.values() for kw in kws})


# ── Local summary helpers ─────────────────────────────────────────────


def _warning_relevant(full_text: str, county: str) -> bool:
    """Return True if a warning's *full_text* is relevant for *county*."""
    text_lower = full_text.lower()

    # Nationwide patterns always match.
    for pat in NATIONWIDE_PATTERNS:
        if pat.lower() in text_lower:
            return True

    # Warnings whose affected zones are given only "conform textului si hartii"
    # carry no explicit region list - include them for every county.
    for marker in UNLOCALIZED_ZONE_MARKERS:
        if marker.lower() in text_lower:
            return True

    # County-specific keywords.
    keywords = COUNTY_KEYWORDS.get(county, [county])
    for kw in keywords:
        if kw.lower() in text_lower:
            return True

    return False


def _names_any(text: str, keywords: list[str]) -> bool:
    """Return True if *text* has a word starting with one of *keywords*.

    Case-sensitive and anchored on the word start: free prose is full of words
    that contain a short county name ("dezvolta" has "olt", "aceiași" has "iași").
    """
    return any(re.search(rf"\b{re.escape(kw)}", text) for kw in keywords)


def _extract_phenomena_label(title: str, phenomena: str) -> str:
    """Pick the best concise English label for the warning."""
    combined = f"{title} {phenomena}"
    labels = []
    for pattern, label in PHENOMENA_MAP:
        if re.search(pattern, combined, re.IGNORECASE):
            if label not in labels:
                labels.append(label)
    return ", ".join(labels[:2]) if labels else _truncate_words(strip_diacritics(title))


def _short_time(t: str) -> str:
    """'10:00' -> '10h', '09:00' -> '9h', '10:30' -> '10:30', '22' -> '22h'."""
    if ":" not in t:
        return f"{int(t)}h"
    if t.endswith(":00"):
        return f"{int(t.split(':')[0])}h"
    return t


def _compact_interval(interval: str) -> str:
    """Shorten '22 aprilie, ora 10:00 - 24 aprilie, ora 10:00' to '22/4 10h-24/4 10h'."""
    m = re.match(
        r"(\d+)\s+(\w+),?\s+ora\s+(\d+(?::\d+)?)\s*[\u2013\-]\s*(\d+)\s+(\w+),?\s+ora\s+(\d+(?::\d+)?)",
        interval,
    )
    if m:
        d1, m1, t1, d2, m2, t2 = m.groups()
        mn1 = MONTH_NUM.get(m1.lower(), m1[:2])
        mn2 = MONTH_NUM.get(m2.lower(), m2[:2])
        st1 = _short_time(t1)
        st2 = _short_time(t2)
        if m1.lower() == m2.lower() and d1 == d2:
            return f"{int(d1)}/{mn1} {st1}-{st2}"
        return f"{int(d1)}/{mn1} {st1}-{int(d2)}/{mn2} {st2}"
    return _truncate_words(strip_diacritics(interval))


def _extract_wind_speed(text: str) -> str:
    """Try to pull a wind speed range from the warning text."""
    m = re.search(r"(\d{2,3})\s*(?:[.…]{2,}|-)\s*(\d{2,3})\s*km/h", text)
    if m:
        return f" {m.group(1)}-{m.group(2)}km/h"
    return ""


_SEVERITY_ORDER = {"ROSU": 0, "PORTOCALIU": 1, "GALBEN": 2, "NECUNOSCUT": 3}

_COLOR_ICON = {
    "ROSU": "alert_red",
    "PORTOCALIU": "alert_orange",
    "GALBEN": "alert_yellow",
    "NECUNOSCUT": "alert_yellow",
}


def _build_local_alerts(data: dict, county: str) -> list[dict]:
    """Build a list of warning dicts relevant for *county*.

    Each dict contains: icon, text, color, r, g, b. Warnings are sorted by
    severity (red > orange > yellow).

    Relevance and severity come from ANM's own per-county codes
    (``county_codes`` on each alert, from the feed's ``<judet>`` elements)
    whenever they are available - that is authoritative and precise to the
    county. Only when the feed omits them does it fall back to the prose
    keyword heuristic.
    """
    county_code = COUNTY_CODE.get(county)
    pairs: list[tuple[str, dict]] = []
    alert_keys = sorted(
        (k for k in data if k.startswith("alert ") and isinstance(data[k], dict)),
        key=_key_index,
    )
    for alert_key in alert_keys:
        alert = data[alert_key]
        warnings = _iter_warnings(alert)
        if not warnings:
            if not any(alert.get("county_codes", {}).values()):
                pairs.extend(_informare_pairs(alert, county))
                continue
            # Uncoloured text on a coloured map: the codes decide, the alert is the text.
            warnings = [alert]
        alert_pairs = _alert_map_pairs(alert, warnings, county_code) if county_code else None
        if alert_pairs is None:
            # No authoritative codes for this alert - degrade to prose matching.
            alert_pairs = _alert_prose_pairs(warnings, county)
        if alert.get("type") in (NOWCASTING_WARNING, NOWCASTING_WATCH):
            # Here the body is a list of localities, and "Ploiești" is not rain.
            alert_pairs = [(color, {**w, "phenomena": ""}) for color, w in alert_pairs]
        pairs.extend(alert_pairs)

    # Most severe first.
    pairs.sort(key=lambda p: _SEVERITY_ORDER.get(p[0], 3))

    results: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for color_code, w in pairs:
        title = w.get("title", "")
        phenomena = w.get("phenomena", "")
        full_text = f"{title} {phenomena}"

        label = _extract_phenomena_label(title, phenomena)
        speed = _extract_wind_speed(full_text) if "wind" in label.lower() else ""
        interval = _compact_interval(w.get("interval", ""))

        rgb = COLOR_RGB.get(color_code, COLOR_RGB["NECUNOSCUT"])
        text = f"{label}{speed} {interval}"
        key = (color_code, text)
        if key in seen:
            continue
        seen.add(key)
        results.append({
            "icon": _COLOR_ICON.get(color_code, "alert_yellow"),
            "text": text,
            "color": color_code,
            **rgb,
        })

    return results


def _key_index(key: str) -> int:
    """Trailing integer of a ``"<name> <n>"`` key, for natural ordering."""
    try:
        return int(key.rsplit(" ", 1)[1])
    except (IndexError, ValueError):
        return 0


def _iter_warnings(alert: dict) -> list[dict]:
    """Return an alert's warning dicts in document order."""
    return [
        alert[k]
        for k in sorted(
            (k for k in alert if k.startswith("warning ")), key=_key_index
        )
    ]


def _alert_map_pairs(
    alert: dict, warnings: list[dict], county_code: str
) -> list[tuple[str, dict]] | None:
    """Relevance/severity for one alert from ANM's per-county codes.

    Returns ``(display_color, warning)`` pairs for the county (possibly empty if
    the county is not affected by this alert), or ``None`` if this alert carries
    no ``county_codes`` so the caller can fall back to prose matching for it.
    """
    alert_codes = alert.get("county_codes")
    if not isinstance(alert_codes, dict):
        return None

    cod = alert_codes.get(county_code, 0)
    if cod == 0:
        return []
    # A code outside 1-3 is not ours to guess: keep it as unknown, don't fail the state.
    color = COD_COLOR.get(cod, "NECUNOSCUT")
    # The per-county code only gives the county's severity; use the warning(s)
    # of that colour for the display text. If none match (rare - the county's
    # code came from a block we can't colour-key), fall back to the single
    # most-severe warning for the text while keeping the authoritative colour.
    matches = [w for w in warnings if w.get("color_code") == color]
    if matches:
        return [(color, w) for w in matches]
    if warnings:
        best = min(
            warnings,
            key=lambda w: _SEVERITY_ORDER.get(w.get("color_code", ""), 3),
        )
        return [(color, best)]
    return []


def _alert_prose_pairs(warnings: list[dict], county: str) -> list[tuple[str, dict]]:
    """Fallback relevance for one alert from the prose keyword heuristic."""
    out: list[tuple[str, dict]] = []
    for w in warnings:
        title = w.get("title", "")
        phenomena = w.get("phenomena", "")
        if _warning_relevant(f"{title} {phenomena}", county):
            out.append((w.get("color_code", "NECUNOSCUT"), w))
    return out


def _informare_pairs(alert: dict, county: str) -> list[tuple[str, dict]]:
    """Local relevance of an alert without warnings (a standalone INFORMARE).

    ANM sends these with no colour and no county codes; the regions are only
    named in the prose, each sentence covering its own. So keep just the
    sentences about *county*: a lowland county must not get the mountains' snow.
    A text that names no known region applies to every county.
    """
    title = alert.get("title", "")
    text = f"{title}. {alert.get('phenomena', '')}".translate(_CEDILLA)
    sentences = _SENTENCE_END_RE.split(text)
    keywords = COUNTY_KEYWORDS.get(county, [county])
    relevant = [
        s for s in sentences
        if _names_any(s, keywords) or any(p in s.lower() for p in NATIONWIDE_PATTERNS)
    ]
    if not relevant:
        if _names_any(text, _ALL_REGION_KEYWORDS):
            return []
        relevant = sentences
    notice = {
        "title": title or GENERIC_NOTICE_LABEL,
        "phenomena": ". ".join(relevant),
        "interval": alert.get("interval", ""),
    }
    return [(alert.get("color_code", "NECUNOSCUT"), notice)]


def _format_local_summary(alerts: list[dict]) -> str:
    """Format a local_alerts list into a human-readable multi-line string."""
    if not alerts:
        return "No alerts for your area"
    lines = []
    for a in alerts:
        emoji = COLOR_EMOJI.get(a.get("color", ""), "⚪")
        lines.append(f"{emoji} {a['text']}")
    return "\n".join(lines)
