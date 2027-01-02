import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.dt import utcnow

from .api import MeteoRomaniaApiClient
from .const import DOMAIN
from .map import apply_map_urls

_LOGGER = logging.getLogger(__name__)

# Nowcasting messages last about two hours and can be issued minutes before they
# start, so that feed sets the pace; the general one is fetched once an hour.
SCAN_INTERVAL = timedelta(minutes=10)
GENERAL_INTERVAL = timedelta(hours=1)

type MeteoRomaniaConfigEntry = ConfigEntry[MeteoRomaniaDataUpdateCoordinator]


class MeteoRomaniaDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: MeteoRomaniaConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: MeteoRomaniaConfigEntry
    ) -> None:
        session = async_get_clientsession(hass)
        self.api = MeteoRomaniaApiClient(session, hass.async_add_executor_job)
        self.last_updated: str | None = None
        self.county: str = ""
        self._general: dict[str, Any] | None = None
        self._general_fetched_at: datetime | None = None
        self._nowcasting_failed = False

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=config_entry,
            update_interval=SCAN_INTERVAL,
        )

    async def _async_update_data(self) -> dict[str, Any]:
        nowcasting = await self._async_fetch_nowcasting()
        try:
            general = await self._async_fetch_general()
        except Exception as err:
            # Without the general feed "no alerts" would be a guess, but an active
            # nowcasting message still has to get through.
            if not nowcasting:
                raise UpdateFailed(f"Error fetching MeteoRomania data: {err}") from err
            _LOGGER.warning("Only nowcasting alerts available: %s", err)
            general = {"alert_count": 0}
        # Before the merge: the nowcasting feed has no map data.
        apply_map_urls(self.hass, general)
        self.last_updated = utcnow().isoformat()
        return _merge(general, nowcasting)

    async def _async_fetch_general(self) -> dict[str, Any]:
        """Return the general alerts, fetched again once they are an hour old."""
        now = utcnow()
        if (
            self._general is None
            or self._general_fetched_at is None
            or now - self._general_fetched_at >= GENERAL_INTERVAL
        ):
            self._general = None  # a failed fetch is retried on the next poll
            self._general = await self.api.fetch_alerts()
            self._general_fetched_at = now
        return self._general

    async def _async_fetch_nowcasting(self) -> list[dict[str, Any]]:
        """Return the nowcasting alerts; a failure must not hide the general ones."""
        try:
            alerts = await self.api.fetch_nowcasting()
        except Exception as err:  # noqa: BLE001 - whatever failed, the other feed goes on
            if not self._nowcasting_failed:
                _LOGGER.warning("Nowcasting alerts unavailable: %s", err)
            self._nowcasting_failed = True
            return []
        self._nowcasting_failed = False
        return alerts


def _merge(general: dict[str, Any], nowcasting: list[dict[str, Any]]) -> dict[str, Any]:
    """Number the nowcasting alerts after the general ones, as on ANM's page."""
    first = general["alert_count"] + 1
    count = general["alert_count"] + len(nowcasting)
    return {
        **general,
        "has_alerts": count > 0,
        "alert_count": count,
        **{f"alert {i}": alert for i, alert in enumerate(nowcasting, start=first)},
    }
