"""Media Player platform for Audac R2 integration."""
import logging

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .audac_client import AudacR2Client
from .const import DOMAIN, INPUT_NAMES, NUM_ZONES, VOLUME_MAX, VOLUME_MIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Audac R2 media player entities."""
    client: AudacR2Client = hass.data[DOMAIN][entry.entry_id]

    # Create one entity per zone
    entities = [
        AudacR2Zone(client, zone, f"Audac R2 Zone {zone}")
        for zone in range(1, NUM_ZONES + 1)
    ]

    async_add_entities(entities)
    _LOGGER.info("Added %s Audac R2 zone entities", NUM_ZONES)


class AudacR2Zone(MediaPlayerEntity):
    """Representation of an Audac R2 zone as a media player."""

    _attr_should_poll = False
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.SELECT_SOURCE
    )

    def __init__(self, client: AudacR2Client, zone: int, name: str) -> None:
        """Initialize the Audac R2 zone.

        Args:
            client: AudacR2Client instance
            zone: Zone number (1-8)
            name: Entity name
        """
        self._client = client
        self._zone = zone
        self._attr_name = name
        self._attr_unique_id = f"audac_r2_zone_{zone}"

        # State attributes
        self._attr_volume_level = 0.5  # Default mid-level
        self._attr_is_volume_muted = False
        self._attr_source = None
        self._attr_source_list = [INPUT_NAMES.get(i, f"Input {i}") for i in INPUT_NAMES]

        self._attr_available = True
        self._removed = False

        # Register callbacks with client
        client.register_callback("volume_changed", self._handle_volume_update)
        client.register_callback("routing_changed", self._handle_routing_update)
        client.register_callback("mute_changed", self._handle_mute_update)
        client.register_callback("connected", self._handle_connected)
        client.register_callback("disconnected", self._handle_disconnected)

    async def async_added_to_hass(self) -> None:
        """Query initial state when entity is added to HA."""
        await self._async_query_state()

    async def async_will_remove_from_hass(self) -> None:
        """Stop reacting to client callbacks once the entity is removed."""
        self._removed = True

    def _handle_connected(self) -> None:
        """Mark available again and refresh state after a reconnect."""
        if self._removed or self.hass is None:
            return
        self._attr_available = True
        self.async_write_ha_state()
        # Settings may have changed while the device was unreachable.
        self.hass.async_create_task(self._async_query_state())

    def _handle_disconnected(self) -> None:
        """Mark unavailable while the device is unreachable."""
        if self._removed or self.hass is None:
            return
        self._attr_available = False
        self.async_write_ha_state()

    async def _async_query_state(self) -> None:
        """Ask the device for this zone's volume, routing, and mute state."""
        try:
            # Query initial volume
            await self._client.get_volume(self._zone)

            # Query initial routing
            await self._client.get_routing(self._zone)

            # Query initial mute state
            await self._client.get_mute(self._zone)

            _LOGGER.debug("Queried initial state for zone %s", self._zone)
        except Exception as e:
            _LOGGER.error("Failed to query initial state for zone %s: %s", self._zone, e)

    @property
    def state(self) -> MediaPlayerState:
        """Return the state of the player."""
        if self._attr_is_volume_muted:
            return MediaPlayerState.PAUSED
        if self._attr_volume_level > 0:
            return MediaPlayerState.PLAYING
        return MediaPlayerState.IDLE

    def _handle_volume_update(self, zone: int, volume: int) -> None:
        """Handle volume update from R2.

        Args:
            zone: Zone number that changed
            volume: New volume level (0-150)
        """
        if zone != self._zone:
            return

        # Convert R2 volume (0-150, inverted) to HA volume (0.0-1.0)
        # R2: 0 = max, 150 = -150dB (min)
        # HA: 0.0 = min, 1.0 = max
        self._attr_volume_level = 1.0 - (volume / VOLUME_MAX)

        _LOGGER.debug(
            "Zone %s volume update: R2=%s, HA=%.2f",
            zone,
            volume,
            self._attr_volume_level,
        )

        self.async_write_ha_state()

    def _handle_routing_update(self, zone: int, input_num: int) -> None:
        """Handle routing (input selection) update from R2.

        Args:
            zone: Zone number that changed
            input_num: New input number (1-18)
        """
        if zone != self._zone:
            return

        # Map input number to friendly name
        self._attr_source = INPUT_NAMES.get(input_num, f"Input {input_num}")

        _LOGGER.debug("Zone %s routing update: Input %s", zone, input_num)

        self.async_write_ha_state()

    def _handle_mute_update(self, zone: int, muted: bool) -> None:
        """Handle mute state update from R2.

        Args:
            zone: Zone number that changed
            muted: New mute state
        """
        if zone != self._zone:
            return

        self._attr_is_volume_muted = muted

        _LOGGER.debug("Zone %s mute update: %s", zone, muted)

        self.async_write_ha_state()

    async def async_set_volume_level(self, volume: float) -> None:
        """Set volume level (0.0 to 1.0).

        Args:
            volume: Volume level (0.0 = silent, 1.0 = max)
        """
        # Convert HA volume (0.0-1.0) to R2 volume (0-150, inverted)
        r2_volume = int((1.0 - volume) * VOLUME_MAX)

        # Clamp to valid range
        r2_volume = max(VOLUME_MIN, min(VOLUME_MAX, r2_volume))

        _LOGGER.debug(
            "Zone %s set volume: HA=%.2f -> R2=%s",
            self._zone,
            volume,
            r2_volume,
        )

        await self._client.set_volume(self._zone, r2_volume)

    async def async_volume_up(self) -> None:
        """Increase volume by 3dB."""
        await self._client.volume_up(self._zone)

    async def async_volume_down(self) -> None:
        """Decrease volume by 3dB."""
        await self._client.volume_down(self._zone)

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute the zone.

        Args:
            mute: True to mute, False to unmute
        """
        _LOGGER.debug("Zone %s set mute: %s", self._zone, mute)
        await self._client.set_mute(self._zone, mute)

    async def async_select_source(self, source: str) -> None:
        """Select input source.

        Args:
            source: Source name from source_list
        """
        # Find input number by name
        input_num = None
        for num, name in INPUT_NAMES.items():
            if name == source:
                input_num = num
                break

        if input_num is None:
            _LOGGER.error("Unknown source: %s", source)
            return

        _LOGGER.debug("Zone %s select source: %s (Input %s)", self._zone, source, input_num)
        await self._client.set_routing(self._zone, input_num)
