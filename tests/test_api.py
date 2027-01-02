"""Tests for the MeteoRomania API client."""

from html import escape
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.meteoromania.api import (
    MeteoRomaniaApiClient,
    MeteoRomaniaApiError,
)

# ---------------------------------------------------------------------------
# Sample responses
# ---------------------------------------------------------------------------

SAMPLE_XML_ONE_ALERT = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare
    culoare="0"
    numeTipMesaj="Avertizare meteorologica"
    intervalul="15 februarie - 16 februarie"
    mesaj="&lt;img src=&quot;/images/galben.png&quot;&gt;&lt;br&gt;Interval de valabilitate: 15 februarie ora 10:00 - 16 februarie ora 06:00&lt;br&gt;Fenomene vizate: intensificari ale vantului&lt;br&gt;In zona montana vantul va avea intensificari sustinute."
  />
</avertizari>"""

SAMPLE_XML_TWO_ALERTS = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="0" numeTipMesaj="Avertizare meteorologica" intervalul="15 - 16 februarie"
    mesaj="&lt;img src=&quot;/images/galben.png&quot;&gt;&lt;br&gt;Interval de valabilitate: 15 feb&lt;br&gt;Fenomene vizate: vant&lt;br&gt;vant puternic" />
  <avertizare culoare="1" numeTipMesaj="Cod portocaliu" intervalul="16 - 17 februarie"
    mesaj="&lt;img src=&quot;/images/portocaliu.png&quot;&gt;&lt;br&gt;Interval de valabilitate: 16 feb&lt;br&gt;Fenomene vizate: ninsori&lt;br&gt;ninsori abundente" />
</avertizari>"""

SAMPLE_XML_EMPTY = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari/>"""

SAMPLE_XML_RED_ALERT = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="2" numeTipMesaj="Cod rosu" intervalul="16 februarie"
    mesaj="&lt;img src=&quot;/images/rosu.png&quot;&gt;&lt;br&gt;Interval de valabilitate: 16 februarie ora 06:00 - 18:00&lt;br&gt;Fenomene vizate: viscol&lt;br&gt;Viscol puternic in zona de munte." />
</avertizari>"""

SAMPLE_XML_UNKNOWN_COLOR = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="9" numeTipMesaj="Test" intervalul="test"
    mesaj="&lt;br&gt;Interval de valabilitate: test&lt;br&gt;Fenomene vizate: test&lt;br&gt;detalii" />
</avertizari>"""

# The feed sometimes splits a complete interval across a stray <br>, leaving the
# "Interval de valabilitate:" line ending in a bare fragment ("1") with the rest
# of the date on the following line. Without stitching, the fragment becomes the
# interval and the "Fenomene vizate:" line is swallowed into the description.
SAMPLE_XML_SPLIT_INTERVAL = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="0" numeTipMesaj="Avertizare meteorologica" intervalul="1 iulie"
    mesaj="&lt;img src=&quot;/images/galben.png&quot;&gt;&lt;br&gt;Interval de valabilitate: 1&lt;br&gt;iulie, ora 12 - 1 iulie, ora 21&lt;br&gt;Fenomene vizate: val de caldura intens si persistent&lt;br&gt;Zone afectate: nordul tarii." />
</avertizari>"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_session(xml_bytes: bytes, *_ignored):
    """Build a mock ``aiohttp.ClientSession`` that serves the ANM XML feed."""
    session = MagicMock()

    def _get(url, **kwargs):
        resp = AsyncMock()
        resp.raise_for_status = MagicMock()
        resp.read = AsyncMock(return_value=xml_bytes)
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=resp)
        ctx.__aexit__ = AsyncMock(return_value=False)
        return ctx

    session.get = _get
    return session


# ---------------------------------------------------------------------------
# fetch_alerts integration-style tests
# ---------------------------------------------------------------------------


async def test_fetch_alerts_parses_through_the_injected_executor():
    """Inside Home Assistant the feed parse is handed to the executor, not run on the loop."""
    calls = []

    async def run_blocking(func, *args):
        calls.append(func.__name__)
        return func(*args)

    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_ONE_ALERT), run_blocking)
    result = await client.fetch_alerts()

    assert calls == ["parse"]
    assert result["alert_count"] == 1


async def test_fetch_alerts_single():
    """A header-less message collapses into a default alert with one warning."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_ONE_ALERT))
    result = await client.fetch_alerts()

    assert result["has_alerts"] is True
    assert result["alert_count"] == 1

    alert = result["alert 1"]
    assert alert["type"] == "ATENȚIONARE METEOROLOGICĂ"
    # The alert rolls up to its most severe warning's colour (COD GALBEN here).
    assert alert["color_code"] == "GALBEN"

    warning = alert["warning 1"]
    assert warning["color_code"] == "GALBEN"
    assert "15 februarie" in warning["interval"]
    assert "intensificari" in warning["title"]
    assert "vantul" in warning["phenomena"]


async def test_fetch_alerts_multiple():
    """Two <avertizare> elements become two separate alerts."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_TWO_ALERTS))
    result = await client.fetch_alerts()

    assert result["alert_count"] == 2
    assert result["alert 1"]["warning 1"]["color_code"] == "GALBEN"
    assert result["alert 2"]["warning 1"]["color_code"] == "PORTOCALIU"


async def test_fetch_alerts_empty():
    """No XML avertizare elements → has_alerts False, count 0."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_EMPTY))
    result = await client.fetch_alerts()

    assert result["has_alerts"] is False
    assert result["alert_count"] == 0


async def test_fetch_alerts_red():
    """Red (rosu.png) image maps the warning to ROSU."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_RED_ALERT))
    result = await client.fetch_alerts()

    assert result["alert 1"]["warning 1"]["color_code"] == "ROSU"


async def test_fetch_alerts_unknown_color():
    """Unknown culoare value with no image maps to NECUNOSCUT."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_UNKNOWN_COLOR))
    result = await client.fetch_alerts()

    assert result["alert 1"]["warning 1"]["color_code"] == "NECUNOSCUT"


async def test_fetch_alerts_split_interval():
    """A line-break-split interval is stitched, keeping the title/phenomena intact."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_SPLIT_INTERVAL))
    result = await client.fetch_alerts()

    warning = result["alert 1"]["warning 1"]
    # Fragment "1" + continuation "iulie, ora 12 ..." form the full interval.
    assert warning["interval"] == "1 iulie, ora 12 - 1 iulie, ora 21"
    # The "Fenomene vizate:" line becomes the title, not part of the description.
    assert warning["title"] == "val de caldura intens si persistent"
    assert "iulie, ora 12" not in warning.get("phenomena", "")
    assert "Zone afectate" in warning["phenomena"]


SAMPLE_XML_LONE_INFORMARE = (
    """\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="0" numeTipMesaj="x" intervalul="x"
    mesaj="INFORMARE METEOROLOGICĂ&lt;br&gt;Interval de valabilitate: 1 mai&lt;br&gt;Fenomene vizate: vreme calduroasa&lt;br&gt;detalii" />
</avertizari>"""
).encode()


async def test_lone_informare_has_no_warnings():
    """An INFORMARE-only element becomes an alert with no warnings."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_LONE_INFORMARE))
    result = await client.fetch_alerts()

    alert = result["alert 1"]
    assert alert["type"] == "INFORMARE METEOROLOGICĂ"
    assert not any(key.startswith("warning ") for key in alert)



# Free-text informare: every structured field is blank or "conform textului".
SAMPLE_XML_FREE_TEXT_INFORMARE = (
    """\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare tipMesaj="2" numeTipMesaj="Informare meteorologică" culoare="" numeCuloare=""
    fenomeneVizate="conform textului;" intervalul="conform textului;" zonaAfectata="conform textului;"
    mesaj="&lt;p&gt;&lt;strong&gt;INFORMARE METEOROLOGICĂ&lt;br /&gt; &lt;span&gt;Interval de valabilitate: 10 ianuarie, ora 10 &amp;ndash; 12 ianuarie, ora 20&lt;/span&gt;&lt;br /&gt;&lt;span&gt; Fenomene vizate și zone afectate: conform textului&lt;/span&gt;&lt;/strong&gt;&lt;/p&gt;&lt;p&gt;&amp;Icirc;n Muntenia va ploua.&lt;/p&gt;&lt;p&gt;&lt;em&gt;&amp;Icirc;n funcţie de evoluţia şi intensitatea fenomenelor meteorologice, Administraţia Naţională de Meteorologie va actualiza prezentul mesaj&lt;/em&gt;&lt;em&gt;.&lt;/em&gt;&lt;/p&gt;" />
</avertizari>"""
).encode()


async def test_free_text_informare_keeps_text_and_drops_boilerplate():
    """The "conform textului" title and the update footer say nothing: drop them."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_FREE_TEXT_INFORMARE))
    result = await client.fetch_alerts()

    assert result["alert 1"] == {
        "type": "INFORMARE METEOROLOGICĂ",
        "color_code": "NECUNOSCUT",
        "interval": "10 ianuarie, ora 10 \u2013 12 ianuarie, ora 20",
        "phenomena": "În Muntenia va ploua.",
    }


async def test_network_error():
    """Network failures propagate as exceptions."""
    session = MagicMock()

    def _get(url, **kwargs):
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(side_effect=Exception("Connection refused"))
        ctx.__aexit__ = AsyncMock(return_value=False)
        return ctx

    session.get = _get
    client = MeteoRomaniaApiClient(session)

    with pytest.raises(Exception, match="Connection refused"):
        await client.fetch_alerts()


async def test_malformed_xml_raises():
    """Invalid XML surfaces as MeteoRomaniaApiError, not a raw parser error."""
    client = MeteoRomaniaApiClient(_make_session(b"<not-valid-xml"))

    with pytest.raises(MeteoRomaniaApiError):
        await client.fetch_alerts()


# ---------------------------------------------------------------------------
# Helper-method unit tests
# ---------------------------------------------------------------------------


def test_extract_lines():
    """_extract_lines turns HTML with <br> into clean text lines."""
    client = MeteoRomaniaApiClient(MagicMock())
    lines, _soup = client._extract_lines("Line one<br>Line two<br><br>Line three")

    assert len(lines) == 3
    assert lines[0] == "Line one"
    assert lines[1] == "Line two"
    assert lines[2] == "Line three"


def test_detect_image_colors():
    """_detect_image_colors extracts colour names from <img> src attributes."""
    from bs4 import BeautifulSoup

    client = MeteoRomaniaApiClient(MagicMock())
    html = '<img src="galben.png"><img src="portocaliu.png"><img src="rosu.png"><img src="other.png">'
    soup = BeautifulSoup(html, "html.parser")

    assert client._detect_image_colors(soup) == ["GALBEN", "PORTOCALIU", "ROSU", "NECUNOSCUT"]


def test_parse_blocks_empty():
    """Lines without known markers produce no blocks."""
    client = MeteoRomaniaApiClient(MagicMock())
    assert client._parse_blocks(["random text"], [], "GALBEN") == []


def test_clean_color_prefix():
    """_clean_color_prefix strips leading COD XXXX markers."""
    client = MeteoRomaniaApiClient(MagicMock())
    assert client._clean_color_prefix("COD GALBEN some text") == "some text"
    assert client._clean_color_prefix("COD PORTOCALIU test") == "test"
    assert client._clean_color_prefix("no prefix") == "no prefix"
    assert client._clean_color_prefix("  COD GALBEN  spaced  ") == "spaced"


# ---------------------------------------------------------------------------
# Bug-fix regression tests
# ---------------------------------------------------------------------------

SAMPLE_XML_AVERTIZARE_BOUNDARY = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="1" numeTipMesaj="Avertizare" intervalul="conform textelor"
    mesaj="Interval de valabilitate: 22 apr&lt;br&gt;Fenomene vizate:&lt;br&gt;precipitatii mixte&lt;br&gt;descriere lunga.&lt;br&gt;AVERTIZARE METEOROLOGICA&lt;br&gt;COD GALBEN&lt;br&gt;Interval de valabilitate: 23 apr&lt;br&gt;Fenomene vizate: vant puternic&lt;br&gt;rafale de 50 km/h" />
</avertizari>"""


async def test_avertizare_boundary_not_in_phenomena():
    """AVERTIZARE METEOROLOGICA must not bleed into the previous warning."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_AVERTIZARE_BOUNDARY))
    result = await client.fetch_alerts()

    w1 = result["alert 1"]["warning 1"]
    assert "AVERTIZARE" not in w1.get("phenomena", "")

    w2 = result["alert 1"]["warning 2"]
    assert "vant puternic" in w2["title"]


SAMPLE_XML_FENOMENE_SPLIT = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="0" numeTipMesaj="Informare" intervalul="22 apr"
    mesaj="Interval de valabilitate: 22 apr&lt;br&gt;Fenomene vizate:&lt;br&gt;ninsori abundente&lt;br&gt;Zone afectate: toata tara&lt;br&gt;text detaliat" />
</avertizari>"""


async def test_fenomene_split_line_title():
    """When 'Fenomene vizate:' has no content after colon, next line becomes title."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_FENOMENE_SPLIT))
    result = await client.fetch_alerts()

    w = result["alert 1"]["warning 1"]
    assert w["title"] == "ninsori abundente"
    assert "Zone afectate" in w.get("phenomena", "")


SAMPLE_XML_FENOMEN_VARIANT = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="0" numeTipMesaj="Test" intervalul="23 apr"
    mesaj="Interval de valabilitate: 23 apr&lt;br&gt;Fenomen vizate: vant puternic&lt;br&gt;detalii despre vant" />
</avertizari>"""


async def test_fenomen_variant_matched():
    """'Fenomen vizate' (without final 'e') is handled like 'Fenomene vizate'."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_FENOMEN_VARIANT))
    result = await client.fetch_alerts()

    w = result["alert 1"]["warning 1"]
    assert w["title"] == "vant puternic"


SAMPLE_XML_INTERVAL_SPLIT = b"""\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="1" numeTipMesaj="Avertizare" intervalul="x"
    mesaj="COD PORTOCALIU&lt;br&gt;Interval de valabilitate:&lt;br&gt;26 iunie, ora 10 \xe2\x80\x93 27 iunie, ora 10&lt;br&gt;Fenomene vizate: canicula&lt;br&gt;Zone afectate: vest&lt;br&gt;detalii" />
</avertizari>"""


async def test_interval_split_line():
    """A bare 'Interval de valabilitate:' adopts the date from the next line."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_INTERVAL_SPLIT))
    result = await client.fetch_alerts()

    w = result["alert 1"]["warning 1"]
    assert w["color_code"] == "PORTOCALIU"
    assert "26 iunie" in w["interval"]
    assert w["title"] == "canicula"
    assert "Zone afectate" in w.get("phenomena", "")


# ---------------------------------------------------------------------------
# Message-type grouping: INFORMARE opens an alert, ATENȚIONARE are its warnings
# ---------------------------------------------------------------------------

SAMPLE_XML_INFORMARE_WITH_WARNINGS = (
    """\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="0" numeTipMesaj="x" intervalul="x"
    mesaj="INFORMARE METEOROLOGICĂ&lt;br&gt;Interval de valabilitate: 1 mai ora 10 – 2 mai ora 21&lt;br&gt;Fenomene vizate: vreme calduroasa&lt;br&gt;Zone afectate: toata tara&lt;br&gt;Nota: descriere generala&lt;br&gt;ATENȚIONARE METEOROLOGICĂ&lt;br&gt;COD GALBEN&lt;br&gt;Interval de valabilitate: 1 mai, intervalul orar 12 – 21&lt;br&gt;Fenomene vizate: temperaturi ridicate&lt;br&gt;Zone afectate: sud&lt;br&gt;detalii sud&lt;br&gt;COD PORTOCALIU&lt;br&gt;Interval de valabilitate: 1 mai, intervalul orar 14 – 20&lt;br&gt;Fenomene vizate: instabilitate atmosferica&lt;br&gt;Zone afectate: nord&lt;br&gt;detalii nord" />
</avertizari>"""
).encode()


async def test_informare_groups_atentionari_as_warnings():
    """Within one element, INFORMARE is the header and the CODs are its warnings."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_INFORMARE_WITH_WARNINGS))
    result = await client.fetch_alerts()

    assert result["alert_count"] == 1
    alert = result["alert 1"]
    assert alert["type"] == "INFORMARE METEOROLOGICĂ"
    # The alert takes the colour of its most severe warning.
    assert alert["color_code"] == "PORTOCALIU"
    assert "1 mai" in alert["interval"]
    assert alert["title"] == "vreme calduroasa"

    w1 = alert["warning 1"]
    assert w1["color_code"] == "GALBEN"
    assert w1["title"] == "temperaturi ridicate"

    w2 = alert["warning 2"]
    assert w2["color_code"] == "PORTOCALIU"
    assert w2["title"] == "instabilitate atmosferica"


# One interval for the whole message, then several COD sections under it. ANM's
# inline tags split words ("zone a" + "fectate") and even the interval marker.
SAMPLE_XML_SHARED_INTERVAL = (
    """\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="0" numeTipMesaj="x" intervalul="x"
    mesaj="&lt;p&gt;MESAJ 1/2&lt;/p&gt;&lt;p&gt;ATENȚIONARE METEOROLOGICĂ&lt;/p&gt;&lt;p&gt;Interval de &lt;/span&gt;&lt;span&gt; valabilitate: 5 mai, ora 10 &amp;ndash; 6 mai, ora 10&lt;/p&gt;&lt;p&gt;&lt;img src=&quot;galben.gif&quot;&gt;COD GALBEN&lt;/p&gt;&lt;p&gt;&lt;span&gt;Fenomene vizate și zone a&lt;/span&gt;&lt;span&gt;fectate: ploi în &lt;/span&gt;&lt;b&gt;Arad&lt;/b&gt;&lt;/p&gt;&lt;p&gt;Va ploua.&lt;/p&gt;&lt;p&gt;&lt;em&gt;Notă: și în est.&lt;/em&gt;&lt;/p&gt;&lt;p&gt;&lt;img src=&quot;portocaliu.gif&quot;&gt;COD PORTOCALIU&lt;/p&gt;&lt;p&gt;Fenomene vizate și zone afectate: vânt la munte&lt;/p&gt;&lt;p&gt;Rafale puternice.&lt;/p&gt;" />
</avertizari>"""
).encode()


async def test_shared_interval_gives_one_warning_per_cod_section():
    """Every COD section under a message-wide interval is a full warning."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_SHARED_INTERVAL))
    result = await client.fetch_alerts()

    interval = "5 mai, ora 10 \u2013 6 mai, ora 10"
    assert result["alert_count"] == 1
    assert result["alert 1"] == {
        "type": "ATENȚIONARE METEOROLOGICĂ",
        "color_code": "PORTOCALIU",
        "warning 1": {
            "color_code": "GALBEN",
            "interval": interval,
            "title": "ploi în Arad",
            "phenomena": "Va ploua. Notă: și în est.",
        },
        "warning 2": {
            "color_code": "PORTOCALIU",
            "interval": interval,
            "title": "vânt la munte",
            "phenomena": "Rafale puternice.",
        },
    }


def _interval(day: int) -> str:
    return f"Interval de valabilitate: {day} mai, ora 10 - {day + 1} mai, ora 10"


def _text(name: str) -> list[str]:
    return [f"Fenomene vizate și zone afectate: {name}", f"Text {name}."]


_INFO = "INFORMARE METEOROLOGICĂ"
_WARN = "ATENȚIONARE METEOROLOGICĂ"
_SEVERE = "AVERTIZARE METEOROLOGICĂ"
_YELLOW = "COD GALBEN"
_ORANGE = "COD PORTOCALIU"


# Each case: message lines, whether an informare opens the alert, and the expected
# warnings as (colour, first day of the interval or None, title).
@pytest.mark.parametrize(
    ("lines", "is_informare", "expected"),
    [
        pytest.param(
            [_WARN, _YELLOW, _interval(1), *_text("a")],
            False, [("GALBEN", 1, "a")], id="cod-then-interval"),
        pytest.param(
            [_WARN, _interval(1), _YELLOW, *_text("a")],
            False, [("GALBEN", 1, "a")], id="interval-then-cod"),
        pytest.param(
            [_WARN, _YELLOW, _interval(1), *_text("a"), _ORANGE, _interval(2), *_text("b")],
            False, [("GALBEN", 1, "a"), ("PORTOCALIU", 2, "b")], id="own-intervals"),
        pytest.param(
            [_WARN, _interval(1), _YELLOW, *_text("a"), _ORANGE, *_text("b"), _YELLOW, *_text("c")],
            False, [("GALBEN", 1, "a"), ("PORTOCALIU", 1, "b"), ("GALBEN", 1, "c")], id="shared-interval"),
        pytest.param(
            [_WARN, _interval(1), _YELLOW, *_text("a"), _ORANGE, _interval(2), *_text("b"), _YELLOW, *_text("c")],
            False, [("GALBEN", 1, "a"), ("PORTOCALIU", 2, "b"), ("GALBEN", 1, "c")], id="shared-and-own"),
        pytest.param(
            [_WARN, _interval(1), _YELLOW, *_text("a"), _SEVERE, _interval(2), _ORANGE, *_text("b")],
            False, [("GALBEN", 1, "a"), ("PORTOCALIU", 2, "b")], id="two-headers"),
        pytest.param(
            [_WARN, _YELLOW, *_text("a")],
            False, [("GALBEN", None, "a")], id="no-interval-at-all"),
        pytest.param(
            [_INFO, _interval(1), *_text("conform textului")],
            True, [], id="informare-alone"),
        pytest.param(
            [_INFO, _interval(1), *_text("i"), _WARN, _YELLOW, _interval(2), *_text("a")],
            True, [("GALBEN", 2, "a")], id="informare-own-interval"),
        pytest.param(
            [_INFO, _interval(1), *_text("i"), _WARN, _interval(2), _YELLOW, *_text("a"), _ORANGE, *_text("b")],
            True, [("GALBEN", 2, "a"), ("PORTOCALIU", 2, "b")], id="informare-shared-interval"),
        pytest.param(
            [_INFO, _interval(1), *_text("i"), _WARN, _YELLOW, *_text("a"), _ORANGE, *_text("b")],
            True, [("GALBEN", 1, "a"), ("PORTOCALIU", 1, "b")], id="informare-interval-inherited"),
        pytest.param(
            [_INFO, _interval(1), *_text("i"), _YELLOW, _interval(2), *_text("a"), _ORANGE, *_text("b")],
            True, [("GALBEN", 2, "a"), ("PORTOCALIU", 1, "b")], id="informare-no-second-header"),
    ],
)
def test_every_cod_section_is_a_warning(lines, is_informare, expected):
    """No message layout may lose a warning."""
    message = escape("".join(f"<p>{line}</p>" for line in lines))
    xml = f'<avertizari><avertizare culoare="0" mesaj="{message}"/></avertizari>'
    alert = MeteoRomaniaApiClient(MagicMock()).parse(xml.encode())["alert 1"]

    assert (alert["type"] == "INFORMARE METEOROLOGICĂ") is is_informare
    if is_informare:
        assert alert["interval"] == "1 mai, ora 10 - 2 mai, ora 10"
        assert alert["phenomena"].startswith("Text ")
    warnings = [w for key, w in alert.items() if key.startswith("warning ")]
    assert [(w["color_code"], w["interval"], w["title"], w["phenomena"]) for w in warnings] == [
        (color, f"{day} mai, ora 10 - {day + 1} mai, ora 10" if day else "", title, f"Text {title}.")
        for color, day, title in expected
    ]


# ---------------------------------------------------------------------------
# Per-county codes from the feed's <judet> elements (authoritative)
# ---------------------------------------------------------------------------

# An <avertizare> whose message has one warning, plus ANM's <judet> children
# carrying the authoritative per-county severity (culoare 0..3).
SAMPLE_XML_WITH_JUDETE = (
    """\
<?xml version="1.0" encoding="UTF-8"?>
<avertizari>
  <avertizare culoare="2" numeTipMesaj="Avertizare" intervalul="22 iulie"
    mesaj="&lt;img src=&quot;/images/rosu.png&quot;&gt;&lt;br&gt;Interval de valabilitate: 22 iulie, ora 18 – 23 iulie, ora 6&lt;br&gt;Fenomene vizate: vijelii&lt;br&gt;Zone afectate: judetul Tulcea">
    <judet cod="BV" culoare="0" useCoordGis="true"/>
    <judet cod="GL" culoare="2" useCoordGis="true"/>
    <judet cod="TL" culoare="3" useCoordGis="true"/>
    <zona cod="BV_munte_1" culoare="1" useCoordGis="true"/>
    <zona cod="BV_depresiune" culoare="0" useCoordGis="true"/>
  </avertizare>
</avertizari>"""
).encode()


async def test_fetch_alerts_attaches_county_codes_from_judete():
    """<judet> children are parsed into the alert's authoritative county_codes."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_WITH_JUDETE))
    result = await client.fetch_alerts()

    codes = result["alert 1"]["county_codes"]
    assert codes == {"BV": 0, "GL": 2, "TL": 3}


async def test_fetch_alerts_parses_relief_zones_nonzero_only():
    """<zona> children give per-relief codes; only non-zero are kept."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_WITH_JUDETE))
    result = await client.fetch_alerts()

    assert result["alert 1"]["zone_codes"] == {"BV_munte_1": 1}


async def test_fetch_alerts_no_county_codes_when_no_judete():
    """An alert without <judet> children carries no county_codes key."""
    client = MeteoRomaniaApiClient(_make_session(SAMPLE_XML_ONE_ALERT))
    result = await client.fetch_alerts()

    assert "county_codes" not in result["alert 1"]


