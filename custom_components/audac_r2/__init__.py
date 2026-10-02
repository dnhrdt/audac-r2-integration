"""The Audac R2 integration."""
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady
import homeassistant.helpers.config_validation as cv

from .audac_client import AudacR2Client
from .const import (
    CONF_AUTO_SAVE,
    CONF_DEVICE_ADDRESS,
    CONF_SAVE_INTERVAL,
    DEFAULT_AUTO_SAVE,
    DEFAULT_DEVICE_ADDRESS,
    DEFAULT_SAVE_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.MEDIA_PLAYER]

# Service names
SERVICE_START_PAGING = "start_paging"
SERVICE_STOP_PAGING = "stop_paging"
SERVICE_SAVE_SETTINGS = "save_settings"

# Service schemas
SERVICE_START_PAGING_SCHEMA = vol.Schema(
    {
        vol.Required("zones"): vol.All(cv.ensure_list, [vol.All(int, vol.Range(min=1, max=8))]),
        vol.Optional("priority", default=1): vol.All(int, vol.Range(min=1, max=999)),
        vol.Optional("pi_port", default=1): vol.All(int, vol.Range(min=1, max=8)),
        vol.Optional("global_flag", default=False): cv.boolean,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Audac R2 from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # Extract configuration
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]
    device_address = entry.data.get(CONF_DEVICE_ADDRESS, DEFAULT_DEVICE_ADDRESS)
    auto_save = entry.data.get(CONF_AUTO_SAVE, DEFAULT_AUTO_SAVE)
    save_interval = entry.data.get(CONF_SAVE_INTERVAL, DEFAULT_SAVE_INTERVAL)

    _LOGGER.info(
        "Setting up Audac R2 integration for %s:%s (device: %s)",
        host,
        port,
        device_address,
    )

    # Initialize client
    client = AudacR2Client(
        host=host,
        port=port,
        device_address=device_address,
        auto_save=auto_save,
        save_interval=save_interval,
    )

    # Connect to device; if it is unreachable (e.g. powered off at startup),
    # let Home Assistant retry setup in the background instead of failing
    # permanently.
    try:
        await client.connect()
    except ConnectionError as e:
        raise ConfigEntryNotReady(
            f"Audac R2 at {host}:{port} is not reachable: {e}"
        ) from e

    # Store client for platforms
    hass.data[DOMAIN][entry.entry_id] = client

    # Forward setup to platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register services
    async def async_handle_start_paging(call: ServiceCall) -> None:
        """Handle start_paging service call."""
        zones = call.data["zones"]
        priority = call.data.get("priority", 1)
        pi_port = call.data.get("pi_port", 1)
        global_flag = call.data.get("global_flag", False)

        _LOGGER.info(
            "Starting paging: zones=%s, priority=%s, pi_port=%s, global=%s",
            zones,
            priority,
            pi_port,
            global_flag,
        )

        try:
            # Request paging session
            await client.page_request(zones, priority, pi_port, global_flag)
            # Start paging
            await client.page_start()
            _LOGGER.info("Paging started successfully")
        except Exception as e:
            _LOGGER.error("Failed to start paging: %s", e)

    async def async_handle_stop_paging(call: ServiceCall) -> None:
        """Handle stop_paging service call."""
        _LOGGER.info("Stopping paging")

        try:
            await client.page_stop()
            _LOGGER.info("Paging stopped successfully")
        except Exception as e:
            _LOGGER.error("Failed to stop paging: %s", e)

    async def async_handle_save_settings(call: ServiceCall) -> None:
        """Handle save_settings service call."""
        _LOGGER.info("Saving settings to device")

        try:
            await client.save_settings()
            _LOGGER.info("Settings saved successfully")
        except Exception as e:
            _LOGGER.error("Failed to save settings: %s", e)

    # Register services only if not already registered
    if not hass.services.has_service(DOMAIN, SERVICE_START_PAGING):
        hass.services.async_register(
            DOMAIN,
            SERVICE_START_PAGING,
            async_handle_start_paging,
            schema=SERVICE_START_PAGING_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_STOP_PAGING):
        hass.services.async_register(
            DOMAIN,
            SERVICE_STOP_PAGING,
            async_handle_stop_paging,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_SAVE_SETTINGS):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SAVE_SETTINGS,
            async_handle_save_settings,
        )

    _LOGGER.info("Registered Audac R2 services")

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.info("Unloading Audac R2 integration")

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        # Disconnect and remove client
        client = hass.data[DOMAIN].pop(entry.entry_id)
        await client.disconnect()

        # Remove services if this is the last entry
        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, SERVICE_START_PAGING)
            hass.services.async_remove(DOMAIN, SERVICE_STOP_PAGING)
            hass.services.async_remove(DOMAIN, SERVICE_SAVE_SETTINGS)
            _LOGGER.info("Removed Audac R2 services")

    return unload_ok
