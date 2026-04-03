"""Config flow for Audac R2 integration."""
import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.data_entry_flow import FlowResult

from .audac_client import AudacR2Client
from .const import (
    CONF_AUTO_SAVE,
    CONF_DEVICE_ADDRESS,
    CONF_SAVE_INTERVAL,
    DEFAULT_AUTO_SAVE,
    DEFAULT_DEVICE_ADDRESS,
    DEFAULT_PORT,
    DEFAULT_SAVE_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class AudacR2ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Audac R2."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors = {}

        if user_input is not None:
            # Validate connection by attempting to connect
            try:
                client = AudacR2Client(
                    host=user_input[CONF_HOST],
                    port=user_input[CONF_PORT],
                    device_address=user_input[CONF_DEVICE_ADDRESS],
                )
                await client.connect()

                # Query version to verify communication
                await client.get_version()

                # Disconnect test connection
                await client.disconnect()

                # Success - create entry
                return self.async_create_entry(
                    title=f"Audac R2 ({user_input[CONF_HOST]})",
                    data=user_input,
                )
            except ConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception during setup")
                errors["base"] = "unknown"

        # Show form
        data_schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                vol.Required(
                    CONF_DEVICE_ADDRESS, default=DEFAULT_DEVICE_ADDRESS
                ): str,
                vol.Optional(CONF_AUTO_SAVE, default=DEFAULT_AUTO_SAVE): bool,
                vol.Optional(
                    CONF_SAVE_INTERVAL, default=DEFAULT_SAVE_INTERVAL
                ): int,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
        )
