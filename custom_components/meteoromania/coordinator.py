import logging
from datetime import timedelta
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

SCAN_INTERVAL = timedelta(hours=1)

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

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=config_entry,
            update_interval=SCAN_INTERVAL,
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self.api.fetch_alerts()
        except Exception as err:
            raise UpdateFailed(f"Error fetching MeteoRomania data: {err}") from err
        apply_map_urls(self.hass, data)
        self.last_updated = utcnow().isoformat()
        return data
