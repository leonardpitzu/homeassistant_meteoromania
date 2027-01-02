"""Tests for the nowcasting feed: ANM's short-term messages, published separately."""

from datetime import timedelta
from html import escape
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.meteoromania.api import (
    URL_NOWCASTING_XML,
    MeteoRomaniaApiClient,
    MeteoRomaniaApiError,
    _counties_named,
)
from custom_components.meteoromania.binary_sensor import _build_local_alerts
from custom_components.meteoromania.const import CONF_COUNTY, DOMAIN

ENTITY_ID = "binary_sensor.meteoromania"
API = "custom_components.meteoromania.api.MeteoRomaniaApiClient"

WIND = "Intensificări puternice ale vântului cu viteze la rafală de 70-90 km/h."
WIND_AREA = (
    "Zona de munte a județului Arad , respectiv zona de munte a localităților: "
    "Târnova, Vărădia de Mureș;<br>"
)

GENERAL = {
    "has_alerts": True,
    "alert_count": 1,
    "alert 1": {
        "type": "ATENȚIONARE METEOROLOGICĂ",
        "color_code": "GALBEN",
        "county_codes": {"BV": 1},
        "warning 1": {"color_code": "GALBEN", "interval": "", "title": "ninsori"},
    },
}
NO_GENERAL = {"has_alerts": False, "alert_count": 0}


def _message(text=WIND, area=WIND_AREA, color="1", kind="Avertizare nowcasting", start="2030-02-05T10:50"):
    return (
        f'<avertizare numeTipMesaj="{kind}" dataInceput="{start}" dataSfarsit="2030-02-05T13:00"'
        f' zona="{escape(area)}" semnalare="{escape(text)}" culoare="{color}"/>'
    )


def _parse(*messages):
    xml = f'<?xml version="1.0"?><avertizariNowcasting>{"".join(messages)}</avertizariNowcasting>'
    return MeteoRomaniaApiClient(None).parse_nowcasting(xml.encode())


def _local(alerts, county):
    return _build_local_alerts({f"alert {i}": a for i, a in enumerate(alerts, 1)}, county)


def test_message_becomes_an_alert_with_one_warning():
    assert _parse(_message()) == [{
        "type": "AVERTIZARE NOWCASTING",
        "color_code": "PORTOCALIU",
        "county_codes": {"AR": 2},
        "warning 1": {
            "color_code": "PORTOCALIU",
            "interval": "5 februarie, ora 10:50 \u2013 5 februarie, ora 13:00",
            "title": WIND,
            "phenomena": "Zona de munte a județului Arad, respectiv zona de munte a localităților: "
                         "Târnova, Vărădia de Mureș",
        },
    }]


def test_several_messages_keep_their_order_and_colour():
    alerts = _parse(_message(), _message(color="0", kind="Atentionare nowcasting"), _message(color="2"))
    assert [(a["type"], a["color_code"]) for a in alerts] == [
        ("AVERTIZARE NOWCASTING", "PORTOCALIU"),
        ("ATENȚIONARE NOWCASTING", "GALBEN"),
        ("AVERTIZARE NOWCASTING", "ROSU"),
    ]


def test_empty_feed_and_broken_feed():
    assert _parse() == []
    with pytest.raises(MeteoRomaniaApiError):
        MeteoRomaniaApiClient(None).parse_nowcasting(b"<broken")


def test_unreadable_date_is_shown_as_published():
    assert _parse(_message(start="acum"))[0]["warning 1"]["interval"].startswith("acum \u2013 ")


@pytest.mark.parametrize(("area", "expected"), [
    ("Județul Boto\u015fani: Dorohoi, Darabani;", {"BT"}),
    ("Zona de munte a județului Arad, respectiv localitățile: Vărădia de Mureș", {"AR"}),
    ("Județul Olt: Slatina; Județul Dolj: Craiova", {"OT", "DJ"}),
    ("județele Satu Mare, Bihor și Caraș Severin", {"SM", "BH", "CS"}),
    ("Județul Alba, Bihor", {"AB"}),
    ("Municipiul București; Județul Ilfov: Buftea", {"B", "IF"}),
    ("Zona litoralului", set()),
])
def test_counties_named(area, expected):
    assert _counties_named(area) == expected


def test_local_alerts_follow_the_county_setting():
    alerts = _parse(_message())
    assert _local(alerts, "Arad") == [{
        "icon": "alert_orange",
        "text": "Strong wind 70-90km/h 5/2 10:50-13h",
        "color": "PORTOCALIU",
        "r": 255, "g": 120, "b": 0,
    }]
    # Mureș only appears inside a locality name.
    assert _local(alerts, "Mureș") == []


def test_locality_names_are_not_phenomena():
    alerts = _parse(_message("Ceață cu vizibilitate redusă.", "Județul Prahova: Ploiești;", "0"))
    assert [a["text"] for a in _local(alerts, "Prahova")] == ["Fog 5/2 10:50-13h"]


def test_area_without_a_county_falls_back_to_the_prose():
    alerts = _parse(_message(area="Zona litoralului"))
    assert "county_codes" not in alerts[0]
    assert len(_local(alerts, "Constanța")) == 1
    assert _local(alerts, "Arad") == []


async def test_fetch_uses_the_nowcasting_url():
    client = MeteoRomaniaApiClient(None)
    with patch.object(client, "_fetch", AsyncMock(return_value=b"<x/>")) as fetch:
        assert await client.fetch_nowcasting() == []
    assert fetch.await_args.args[0] == URL_NOWCASTING_XML


@pytest.fixture
async def feeds(hass):
    """Patch both feeds and return (general mock, nowcasting mock, setup function)."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={CONF_COUNTY: "Brașov"})
    entry.add_to_hass(hass)

    async def setup():
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    with (
        patch("custom_components.meteoromania.coordinator.async_get_clientsession", return_value=MagicMock()),
        patch("custom_components.meteoromania.map.async_sign_path", side_effect=lambda h, path, exp: path),
        patch(f"{API}.fetch_alerts", AsyncMock(return_value=GENERAL)) as general,
        patch(f"{API}.fetch_nowcasting", AsyncMock(return_value=_parse(_message()))) as nowcasting,
    ):
        yield general, nowcasting, setup
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)


async def test_every_alert_is_shown_but_only_the_county_is_local(hass, feeds):
    await feeds[2]()
    attrs = hass.states.get(ENTITY_ID).attributes
    assert attrs["alert_count"] == 2
    assert attrs["alert 1"]["url"]
    assert attrs["alert 2"]["color_code"] == "PORTOCALIU"
    assert "url" not in attrs["alert 2"]
    assert "county_codes" not in attrs["alert 2"]
    assert [a["color"] for a in attrs["local_alerts"]] == ["GALBEN"]


async def test_nowcasting_failure_keeps_the_general_alerts(hass, feeds, caplog):
    feeds[1].side_effect = MeteoRomaniaApiError("down")
    await feeds[2]()
    assert hass.states.get(ENTITY_ID).attributes["alert_count"] == 1
    assert "Nowcasting alerts unavailable: down" in caplog.text


async def test_general_failure_keeps_the_nowcasting_alerts(hass, feeds):
    feeds[0].side_effect = MeteoRomaniaApiError("down")
    await feeds[2]()
    attrs = hass.states.get(ENTITY_ID).attributes
    assert attrs["alert_count"] == 1
    assert attrs["alert 1"]["type"] == "AVERTIZARE NOWCASTING"


async def test_general_failure_without_nowcasting_is_not_all_clear(feeds):
    feeds[0].side_effect = MeteoRomaniaApiError("down")
    feeds[1].return_value = []
    assert (await feeds[2]()).state is ConfigEntryState.SETUP_RETRY


async def test_nowcasting_is_polled_more_often_than_the_general_feed(hass, feeds, freezer):
    general, nowcasting, setup = feeds
    general.return_value = NO_GENERAL
    await setup()
    nowcasting.return_value = []

    async def advance(minutes):
        for _ in range(minutes // 10):
            freezer.tick(timedelta(minutes=10, seconds=1))
            async_fire_time_changed(hass, utcnow())
            await hass.async_block_till_done(wait_background_tasks=True)

    await advance(10)
    assert (general.await_count, nowcasting.await_count) == (1, 2)
    assert hass.states.get(ENTITY_ID).state == "off"
    await advance(50)
    assert (general.await_count, nowcasting.await_count) == (2, 7)
