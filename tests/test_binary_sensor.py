"""Tests for the MeteoRomania binary sensor."""

from unittest.mock import AsyncMock, MagicMock, patch

from pytest_homeassistant.common import MockConfigEntry

from custom_components.meteoromania.binary_sensor import (
    _build_local_alerts,
    _compact_interval,
    _extract_phenomena_label,
    _format_local_summary,
    _warning_relevant,
    strip_diacritics,
)
from custom_components.meteoromania.const import CONF_COUNTY, DOMAIN

ENTITY_ID = "binary_sensor.meteoromania"

MOCK_ALERTS_ACTIVE = {
    "has_alerts": True,
    "alert_count": 1,
    "alert 1": {
        "type": "Avertizare meteorologica",
        "interval": "15 - 16 februarie",
        "color_code": "GALBEN",
    },
}

MOCK_ALERTS_NONE = {"has_alerts": False, "alert_count": 0}

# Carries ANM's authoritative per-county codes: Brașov orange, Tulcea clear.
MOCK_ALERTS_LOCAL = {
    "has_alerts": True,
    "alert_count": 1,
    "alert 1": {
        "type": "ATENȚIONARE METEOROLOGICĂ",
        "color_code": "PORTOCALIU",
        "county_codes": {"BV": 2, "TL": 0},
        "zone_codes": {"BV_munte_1": 2},
        "warning 1": {
            "color_code": "PORTOCALIU",
            "interval": "8 august, ora 12:00 – 8 august, ora 21:00",
            "title": "vijelii",
        },
    },
}


async def _setup(hass, alerts_data, options=None):
    """Set up the integration with mocked alert data and return the entry."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options or {})
    entry.add_to_hass(hass)

    with (
        patch(
            "custom_components.meteoromania.coordinator.async_get_clientsession",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.meteoromania.api.MeteoRomaniaApiClient.fetch_alerts",
            new_callable=AsyncMock,
            return_value=alerts_data,
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry


async def test_sensor_on_with_alerts(hass):
    """Binary sensor is ON when alerts are present."""
    entry = await _setup(hass, MOCK_ALERTS_ACTIVE)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "on"

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_sensor_off_without_alerts(hass):
    """Binary sensor is OFF when there are no alerts."""
    entry = await _setup(hass, MOCK_ALERTS_NONE)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "off"

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_attributes_include_alert_data(hass):
    """Extra state attributes contain the alert payload."""
    entry = await _setup(hass, MOCK_ALERTS_ACTIVE)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.attributes["has_alerts"] is True
    assert state.attributes["alert_count"] == 1
    assert "last_updated" in state.attributes

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_attributes_include_last_updated(hass):
    """Even with no alerts, last_updated is present."""
    entry = await _setup(hass, MOCK_ALERTS_NONE)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert "last_updated" in state.attributes

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


# ---------------------------------------------------------------------------
# Local summary unit tests (no HA context needed)
# ---------------------------------------------------------------------------

MOCK_DATA_MULTI = {
    "has_alerts": True,
    "alert_count": 1,
    "alert 1": {
        "type": "Avertizare",
        "interval": "conform textelor",
        "color_code": "PORTOCALIU",
        "warning 1": {
            "color_code": "GALBEN",
            "interval": "22 aprilie, ora 10:00 – 24 aprilie, ora 10:00",
            "title": "precipitații mixte la munte, vreme rece",
            "phenomena": "Zone afectate: Transilvania, în toate regiunile se va resimți vânt puternic.",
        },
        "warning 2": {
            "color_code": "GALBEN",
            "interval": "23 aprilie, ora 09:00 – 23 aprilie, ora 22:00",
            "title": "intensificări ale vântului",
            "phenomena": "Pe parcursul zilei de joi, în Moldova, Transilvania.",
        },
        "warning 3": {
            "color_code": "PORTOCALIU",
            "interval": "23 aprilie, ora 12:00 – 23 aprilie, ora 20:00",
            "title": "intensificări puternice ale vântului",
            "phenomena": "în județele Botoșani, Iași, zona joasă Suceava, rafale de 70...90 km/h.",
        },
    },
}


def test_compact_interval_same_day():
    assert _compact_interval("23 aprilie, ora 09:00 – 23 aprilie, ora 22:00") == "23/4 9h-22h"


def test_compact_interval_multi_day():
    assert _compact_interval("22 aprilie, ora 10:00 – 24 aprilie, ora 10:00") == "22/4 10h-24/4 10h"


def test_compact_interval_bare_hours():
    assert _compact_interval("09 mai, ora 22 – 10 mai, ora 10") == "9/5 22h-10/5 10h"


def test_compact_interval_bare_hours_same_day():
    assert _compact_interval("09 mai, ora 10 – 09 mai, ora 22") == "9/5 10h-22h"


def test_compact_interval_fallback():
    assert _compact_interval("conform textelor") == "conform textelor"


def test_extract_phenomena_wind():
    label = _extract_phenomena_label("intensificări ale vântului", "rafale de 50 km/h")
    assert "Strong wind" in label


def test_extract_phenomena_heavy_rain():
    label = _extract_phenomena_label("cantități de apă însemnate", "averse ce vor acumula")
    assert "Heavy rain" in label


def test_extract_phenomena_snow():
    label = _extract_phenomena_label("ninsori abundente", "se va depune zăpadă")
    assert "Snow" in label


def test_extract_phenomena_cold():
    label = _extract_phenomena_label("vreme rece, brumă", "temperaturi scăzute")
    assert "Cold" in label or "Frost" in label


def test_warning_relevant_direct_county():
    assert _warning_relevant("Vânt în județul Brașov", "Brașov") is True


def test_warning_relevant_region():
    assert _warning_relevant("precipitații în Transilvania", "Brașov") is True


def test_warning_relevant_nationwide():
    assert _warning_relevant("în toate regiunile", "Constanța") is True


def test_warning_relevant_conform_textului():
    # Broad "see the text and map" warnings carry no explicit county list and
    # are relevant for every county.
    assert _warning_relevant("Zone afectate: conform textului și hărții", "Brașov") is True


def test_warning_not_relevant():
    assert _warning_relevant("în județele Botoșani, Iași", "Brașov") is False


def test_local_alerts_brasov():
    alerts = _build_local_alerts(MOCK_DATA_MULTI, "Brașov")
    # Warnings 1 & 2 match (Transilvania), warning 3 does not (Botoșani/Iași only)
    assert len(alerts) == 2
    assert alerts[0]["color"] == "GALBEN"
    assert alerts[0]["icon"] == "alert_yellow"
    assert "r" in alerts[0] and "g" in alerts[0] and "b" in alerts[0]


def test_local_alerts_botosani():
    alerts = _build_local_alerts(MOCK_DATA_MULTI, "Botoșani")
    # All 3 match, most severe first (PORTOCALIU before GALBEN)
    assert len(alerts) == 3
    assert alerts[0]["color"] == "PORTOCALIU"
    assert alerts[0]["icon"] == "alert_orange"


def test_local_alerts_no_match():
    alerts = _build_local_alerts(MOCK_DATA_MULTI, "Constanța")
    # Warning 1 (toate regiunile) matches, warning 2 and 3 don't mention Dobrogea/Constanța
    assert len(alerts) == 1


def test_local_alerts_no_alerts():
    data = {"has_alerts": False, "alert_count": 0}
    alerts = _build_local_alerts(data, "Brașov")
    assert alerts == []


# ---------------------------------------------------------------------------
# ANM per-county codes are authoritative: they override the prose keyword heuristic
# ---------------------------------------------------------------------------

# Alert-level per-county codes (from the feed's <judet> elements). Prose would
# pull warning 1 ("Transilvania") into Brașov, but ANM's codes say Brașov is
# cod0 (nothing), so nothing is shown.
MOCK_DATA_MAP_CODES = {
    "has_alerts": True,
    "alert_count": 1,
    "alert 1": {
        "type": "Avertizare",
        "color_code": "PORTOCALIU",
        "county_codes": {"BV": 0, "GL": 2, "TL": 3},
        "warning 1": {
            "color_code": "GALBEN",
            "interval": "22 aprilie, ora 10:00 – 24 aprilie, ora 10:00",
            "title": "intensificări ale vântului",
            "phenomena": "Zone afectate: Transilvania, vânt puternic.",
        },
        "warning 2": {
            "color_code": "PORTOCALIU",
            "interval": "23 aprilie, ora 12:00 – 23 aprilie, ora 20:00",
            "title": "intensificări puternice ale vântului",
            "phenomena": "în județele Galați, rafale de 70...90 km/h.",
        },
    },
}


def test_map_codes_override_prose_brasov_not_affected():
    """Prose would match 'Transilvania', but the codes say Brașov = cod0 → none."""
    alerts = _build_local_alerts(MOCK_DATA_MAP_CODES, "Brașov")
    assert alerts == []


def test_map_codes_pick_matching_color_text():
    """Galați is cod2 (orange); the orange warning's text/colour are shown."""
    alerts = _build_local_alerts(MOCK_DATA_MAP_CODES, "Galați")
    assert len(alerts) == 1
    assert alerts[0]["color"] == "PORTOCALIU"
    assert alerts[0]["icon"] == "alert_orange"
    assert "Strong wind" in alerts[0]["text"]


def test_map_codes_severity_from_codes_not_warning_color():
    """Tulcea is cod3 (red) even though the alert's warnings are yellow/orange."""
    alerts = _build_local_alerts(MOCK_DATA_MAP_CODES, "Tulcea")
    assert len(alerts) == 1
    assert alerts[0]["color"] == "ROSU"
    assert alerts[0]["icon"] == "alert_red"


def test_map_codes_out_of_range_do_not_fail_the_state():
    """A feed code outside 1-3 is shown as unknown instead of raising KeyError."""
    data = {**MOCK_DATA_MAP_CODES, "alert 1": {**MOCK_DATA_MAP_CODES["alert 1"], "county_codes": {"BV": 7}}}
    alerts = _build_local_alerts(data, "Brașov")
    assert len(alerts) == 1
    assert alerts[0]["color"] == "NECUNOSCUT"


def test_map_codes_absent_falls_back_to_prose():
    """With no county_codes anywhere, the prose keyword heuristic is used."""
    alerts = _build_local_alerts(MOCK_DATA_MULTI, "Brașov")
    # Same as the legacy prose behaviour: warnings 1 & 2 (Transilvania) match.
    assert len(alerts) == 2
    assert alerts[0]["color"] == "GALBEN"


def _informare(phenomena, **extra):
    """A standalone informare: no colour, no county codes, no warnings."""
    return {
        "has_alerts": True,
        "alert_count": 1,
        "alert 1": {
            "type": "INFORMARE METEOROLOGICĂ",
            "color_code": "NECUNOSCUT",
            "interval": "10 ianuarie, ora 10 \u2013 12 ianuarie, ora 20",
            "phenomena": phenomena,
            **extra,
        },
    }


# Each sentence covers its own regions; "cm.În" lacks the space, as ANM publishes it.
INFORMARE_TEXT = (
    "În Muntenia, în Dobrogea, precum și în jumătatea de sud a Moldovei va ploua în general "
    "moderat și se vor acumula cantități de apă de 15...35 l/mp. În Carpații de Curbură și în "
    "estul Carpaților Meridionali vor predomina ninsorile și se va depune strat nou de zăpadă "
    "de 10...20 cm.În nordul Moldovei și în estul Transilvaniei vor fi precipitații slabe mixte "
    "și depuneri de polei. Local vântul se va intensifica în Moldova, în Dobrogea și în estul "
    "Munteniei, unde vor fi viteze de 40...50 km/h."
)


def _informare_texts(phenomena, county, **extra):
    return [a["text"] for a in _build_local_alerts(_informare(phenomena, **extra), county)]


def test_informare_lowland_county_gets_only_its_own_sentences():
    alerts = _build_local_alerts(_informare(INFORMARE_TEXT), "București")
    assert [a["text"] for a in alerts] == ["Strong wind, Heavy rain 40-50km/h 10/1 10h-12/1 20h"]
    assert alerts[0]["color"] == "NECUNOSCUT"


def test_informare_other_regions_get_their_own_phenomena():
    assert _informare_texts(INFORMARE_TEXT, "Cluj") == ["Mixed precip., Rain 10/1 10h-12/1 20h"]
    # Only reachable through the genitive "Carpaților Meridionali".
    assert _informare_texts(INFORMARE_TEXT, "Sibiu")[0].startswith("Snow, ")


def test_informare_skips_counties_it_does_not_name():
    assert _informare_texts(INFORMARE_TEXT, "Timiș") == []
    assert _informare_texts(INFORMARE_TEXT, "Arad") == []


def test_informare_without_regions_reaches_every_county():
    # "dezvolta" contains "olt": it must not count as naming a region.
    text = "Se vor dezvolta condiții de ceață."
    assert _informare_texts(text, "Timiș") == ["Fog 10/1 10h-12/1 20h"]


def test_informare_unknown_phenomenon_gets_a_generic_label():
    assert _informare_texts("Vreme schimbătoare.", "Timiș") == ["Weather notice 10/1 10h-12/1 20h"]


def test_informare_cedilla_spelling_matches():
    assert _informare_texts("În Bucureşti va fi ceaţă.", "București") == ["Fog 10/1 10h-12/1 20h"]


def test_informare_with_map_codes_follows_the_codes():
    data = _informare("Va ninge în Moldova.", county_codes={"BV": 1, "IS": 0})
    assert [a["color"] for a in _build_local_alerts(data, "Brașov")] == ["GALBEN"]
    assert _build_local_alerts(data, "Iași") == []


def test_format_local_summary_from_alerts():
    alerts = _build_local_alerts(MOCK_DATA_MULTI, "Brașov")
    summary = _format_local_summary(alerts)
    lines = summary.strip().split("\n")
    assert len(lines) == 2
    assert "🟡" in lines[0]


def test_format_local_summary_empty():
    assert _format_local_summary([]) == "No alerts for your area"


def test_strip_diacritics():
    assert strip_diacritics("ăâîșț") == "aaist"
    assert strip_diacritics("ĂÂÎȘȚ") == "AAIST"
    # Legacy cedilla variants (ş ţ)
    assert strip_diacritics("şţ") == "st"
    assert strip_diacritics("Brașov") == "Brasov"
    assert strip_diacritics("Hello world") == "Hello world"
    assert strip_diacritics("") == ""


async def test_local_alerts_in_attributes(hass):
    """When county is configured, both local_alerts and local_summary appear."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"county": "Brașov"})
    entry.add_to_hass(hass)

    with (
        patch(
            "custom_components.meteoromania.coordinator.async_get_clientsession",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.meteoromania.api.MeteoRomaniaApiClient.fetch_alerts",
            new_callable=AsyncMock,
            return_value=MOCK_DATA_MULTI,
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert "local_alerts" in state.attributes
    assert "local_summary" in state.attributes
    assert isinstance(state.attributes["local_alerts"], list)

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_internal_code_dicts_are_not_published(hass):
    """The county/relief codes drive filtering and the map, but are not broadcast."""
    entry = await _setup(hass, MOCK_ALERTS_LOCAL, {CONF_COUNTY: "Brașov"})
    attrs = hass.states.get(ENTITY_ID).attributes

    assert "county_codes" not in attrs["alert 1"]
    assert "zone_codes" not in attrs["alert 1"]
    # The Brașov filter still fired - which is the whole point of the codes.
    assert [a["color"] for a in attrs["local_alerts"]] == ["PORTOCALIU"]
    # And the coordinator still holds them, so the map endpoint can recolour.
    coordinator = entry.runtime_data
    assert coordinator.data["alert 1"]["county_codes"] == {"BV": 2, "TL": 0}
    assert coordinator.data["alert 1"]["zone_codes"] == {"BV_munte_1": 2}
