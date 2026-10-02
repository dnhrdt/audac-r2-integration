"""Audac R2 TCP Protocol Client with AsyncIO."""
import asyncio
import logging
from typing import Callable

from .const import (
    ACK_LOAD,
    ACK_NACK,
    ACK_SUCCESS,
    CMD_DEFAULT,
    CMD_GET_MUTE,
    CMD_GET_ROUTING,
    CMD_GET_VERSION,
    CMD_GET_VOLUME,
    CMD_PAGE,
    CMD_PAGE_REQUEST,
    CMD_SAVE,
    CMD_SET_MUTE,
    CMD_SET_ROUTING,
    CMD_SET_VOLUME,
    CMD_VOLUME_DOWN,
    CMD_VOLUME_UP,
    CMD_WHO_ONLINE,
    COMMAND_CHECKSUM_UNDEFINED,
    COMMAND_DELIMITER,
    COMMAND_END,
    COMMAND_START,
    DEFAULT_SOURCE_ADDRESS,
    IDLE_TIMEOUT,
    MAX_RECONNECT_ATTEMPTS,
    MAX_RECONNECT_DELAY,
    PROBE_TIMEOUT,
    RECONNECT_DELAY,
    UPDATE_MUTE,
    UPDATE_ROUTING,
    UPDATE_VOLUME,
    UPDATE_VU,
)

_LOGGER = logging.getLogger(__name__)


class AudacR2Client:
    """Client for Audac R2 Multi-Zone Audio Matrix.

    Handles TCP communication with proper VU-Broadcast parsing
    and event-based callbacks for state updates.
    """

    def __init__(
        self,
        host: str,
        port: int,
        device_address: str,
        source_address: str = DEFAULT_SOURCE_ADDRESS,
        auto_save: bool = False,
        save_interval: int = 300,
    ):
        """Initialize Audac R2 client.

        Args:
            host: IP address of R2 device
            port: TCP port (typically 5001)
            device_address: R2 device address (e.g., R001)
            source_address: Source identifier (default: F001)
            auto_save: Enable automatic SAVE command
            save_interval: Seconds to wait after changes before auto-save
        """
        self.host = host
        self.port = port
        self.device_address = device_address
        self.source_address = source_address
        self.auto_save = auto_save
        self.save_interval = save_interval

        # Connection state
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._running = False
        self._listen_task: asyncio.Task | None = None

        # State tracking
        self._last_data: str | None = None  # For deduplication (Stefan's pattern)
        self._pending_changes = False
        self._save_timer: asyncio.Task | None = None

        # Callbacks for state updates
        self._callbacks: dict[str, list[Callable]] = {
            "volume_changed": [],
            "routing_changed": [],
            "mute_changed": [],
            "paging_active": [],
            "connected": [],
            "disconnected": [],
        }

    def register_callback(self, event_type: str, callback: Callable) -> None:
        """Register callback for event type.

        Args:
            event_type: Event name (volume_changed, routing_changed, etc.)
            callback: Function to call when event occurs
        """
        if event_type not in self._callbacks:
            self._callbacks[event_type] = []
        self._callbacks[event_type].append(callback)

    def _trigger_callbacks(self, event_type: str, *args) -> None:
        """Trigger all registered callbacks for event."""
        for callback in self._callbacks.get(event_type, []):
            try:
                callback(*args)
            except Exception as e:
                _LOGGER.error("Error in callback for %s: %s", event_type, e)

    async def connect(self) -> None:
        """Establish TCP connection to R2 device."""
        try:
            self._reader, self._writer = await asyncio.open_connection(
                self.host, self.port
            )
            self._running = True
            _LOGGER.info("Connected to Audac R2 at %s:%s", self.host, self.port)

            # Start background listener
            self._listen_task = asyncio.create_task(self._listen())

            # Trigger connected callbacks
            self._trigger_callbacks("connected")

        except Exception as e:
            # Debug only: the caller decides how loudly to report (setup
            # retries would otherwise log an error on every attempt).
            _LOGGER.debug("Failed to connect to %s:%s - %s", self.host, self.port, e)
            raise ConnectionError(f"Cannot connect to Audac R2: {e}")

    async def disconnect(self) -> None:
        """Close TCP connection cleanly."""
        self._running = False

        # Cancel listen task
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass

        # Close writer
        if self._writer:
            self._writer.close()
            await self._writer.wait_closed()

        _LOGGER.info("Disconnected from Audac R2")
        self._trigger_callbacks("disconnected")

    async def _listen(self) -> None:
        """Background task to receive and parse data from R2.

        Implements VU-Broadcast handling pattern from Stefan's code:
        - Split by newlines
        - Filter lines containing '#'
        - Deduplicate consecutive identical lines
        - Parse fields
        """
        buffer = ""

        while self._running:
            try:
                try:
                    data = await asyncio.wait_for(
                        self._reader.read(1024), timeout=IDLE_TIMEOUT
                    )
                except asyncio.TimeoutError:
                    # A powered-off R2 never closes the TCP connection, so
                    # silence is the only sign. Probe it: a live device answers
                    # GSV and resumes its VU broadcast.
                    _LOGGER.debug("No data for %ss, probing the device", IDLE_TIMEOUT)
                    await self._send_command(CMD_GET_VERSION)
                    try:
                        data = await asyncio.wait_for(
                            self._reader.read(1024), timeout=PROBE_TIMEOUT
                        )
                    except asyncio.TimeoutError:
                        _LOGGER.warning("Audac R2 stopped responding, reconnecting")
                        self._drop_transport()
                        await self._reconnect()
                        break
                if not data:
                    _LOGGER.warning("Connection closed by device")
                    self._drop_transport()
                    await self._reconnect()
                    break

                # Decode and add to buffer
                buffer += data.decode("ascii", errors="ignore")

                # Process complete lines (Stefan's pattern: split by \n)
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)

                    # Filter: Only process lines containing start symbol
                    if COMMAND_START in line:
                        line = line.strip()

                        # Deduplicate (Stefan's pattern: avoid processing same line twice)
                        if line and line != self._last_data:
                            self._last_data = line
                            self._parse_response(line)

            except asyncio.CancelledError:
                _LOGGER.debug("Listen task cancelled")
                break
            except Exception as e:
                _LOGGER.error("Error in listen loop: %s", e)
                self._drop_transport()
                await self._reconnect()
                break

    def _drop_transport(self) -> None:
        """Close the current socket without waiting; the peer may be gone."""
        if self._writer:
            self._writer.close()
        self._reader = None
        self._writer = None

    def _parse_response(self, line: str) -> None:
        """Parse single response line and trigger callbacks.

        Args:
            line: Complete response line (e.g., "#|ALL|R001|V02|040|chksm|")
        """
        try:
            # Split by delimiter
            fields = line.split(COMMAND_DELIMITER)

            if len(fields) < 5:
                return

            # Extract fields
            # Format: #|destination|source|command|argument|checksum|
            destination = fields[1]
            source = fields[2]
            command = fields[3]
            argument = fields[4] if len(fields) > 4 else ""

            # Process based on command type
            self._handle_update(command, argument)

        except Exception as e:
            _LOGGER.debug("Failed to parse response '%s': %s", line, e)

    def _handle_update(self, command: str, argument: str) -> None:
        """Handle parsed update and trigger appropriate callbacks.

        Args:
            command: Command code (e.g., V02, R03, SV1)
            argument: Command argument
        """
        # Volume update (Stefan's pattern: filter VU, check startswith V)
        if command.startswith(UPDATE_VOLUME) and command != UPDATE_VU:
            try:
                zone = int(command[1:])  # Extract zone number (V02 -> 2)
                volume = int(argument)  # Volume value
                _LOGGER.debug("Volume update: Zone %s = %s", zone, volume)
                self._trigger_callbacks("volume_changed", zone, volume)
            except (ValueError, IndexError) as e:
                _LOGGER.debug("Invalid volume update: %s|%s - %s", command, argument, e)

        # Routing update (Stefan's pattern: substr(4) for "000^002" format)
        elif command.startswith(UPDATE_ROUTING):
            try:
                zone = int(command[1:])  # Extract zone number (R02 -> 2)

                # Handle routing format: "000^002" -> take second value or substr(4)
                if "^" in argument:
                    input_num = int(argument.split("^")[1])
                else:
                    # Fallback: Stefan's substr(4) approach
                    input_num = int(argument[4:] if len(argument) > 4 else argument)

                _LOGGER.debug("Routing update: Zone %s = Input %s", zone, input_num)
                self._trigger_callbacks("routing_changed", zone, input_num)
            except (ValueError, IndexError) as e:
                _LOGGER.debug("Invalid routing update: %s|%s - %s", command, argument, e)

        # Mute update
        elif command.startswith(UPDATE_MUTE):
            try:
                zone = int(command[1:])  # Extract zone number (M02 -> 2)
                muted = bool(int(argument))  # 1 = muted, 0 = unmuted
                _LOGGER.debug("Mute update: Zone %s = %s", zone, muted)
                self._trigger_callbacks("mute_changed", zone, muted)
            except (ValueError, IndexError) as e:
                _LOGGER.debug("Invalid mute update: %s|%s - %s", command, argument, e)

        # Acknowledgment responses
        elif argument in (ACK_SUCCESS, ACK_NACK, ACK_LOAD):
            _LOGGER.debug("Command acknowledgment: %s -> %s", command, argument)

    async def _reconnect(self) -> None:
        """Reconnect until the device is back or the client is disconnected.

        The R2 may be powered off for hours (e.g. overnight), so the client
        keeps retrying with exponential backoff (5, 10, 20, ... seconds,
        capped at MAX_RECONNECT_DELAY) instead of giving up. Entities are
        told immediately so they can show as unavailable.
        """
        self._trigger_callbacks("disconnected")
        attempt = 0
        while self._running:
            delay = min(RECONNECT_DELAY * (2**attempt), MAX_RECONNECT_DELAY)
            log = _LOGGER.warning if attempt < MAX_RECONNECT_ATTEMPTS else _LOGGER.debug
            log("Connection lost, reconnecting in %ss (attempt %s)", delay, attempt + 1)

            await asyncio.sleep(delay)
            if not self._running:
                return

            try:
                await self.connect()
                _LOGGER.info("Reconnected successfully")
                return
            except Exception as e:
                log("Reconnect attempt %s failed: %s", attempt + 1, e)
            attempt += 1

    def _format_command(self, command: str, argument: str = "0") -> str:
        """Format command string according to R2 protocol.

        Args:
            command: Command code (e.g., SV1, GV2, GSV)
            argument: Command argument (default: "0")

        Returns:
            Formatted command string (e.g., "#|R001|F001|SV1|30|U|\r\n")
        """
        return (
            f"{COMMAND_START}{COMMAND_DELIMITER}"
            f"{self.device_address}{COMMAND_DELIMITER}"
            f"{self.source_address}{COMMAND_DELIMITER}"
            f"{command}{COMMAND_DELIMITER}"
            f"{argument}{COMMAND_DELIMITER}"
            f"{COMMAND_CHECKSUM_UNDEFINED}{COMMAND_DELIMITER}"
            f"{COMMAND_END}"
        )

    async def _send_command(
        self, command: str, argument: str = "0", *, persist: bool = False
    ) -> None:
        """Send command to R2 device.

        Args:
            command: Command code
            argument: Command argument
            persist: True for commands that change zone settings; only these
                schedule an auto-save. Queries, probes, paging, and SAVE
                itself must not, or every query would end in a flash write.
        """
        if not self._writer:
            raise ConnectionError("Not connected to device")

        cmd_string = self._format_command(command, argument)
        _LOGGER.debug("Sending command: %s", cmd_string.strip())

        self._writer.write(cmd_string.encode("ascii"))
        await self._writer.drain()

        if persist and self.auto_save:
            self._mark_changed()

    def _mark_changed(self) -> None:
        """Mark that changes need saving (auto-save pattern)."""
        self._pending_changes = True

        # Reset timer
        if self._save_timer:
            self._save_timer.cancel()

        # Schedule save
        self._save_timer = asyncio.create_task(self._auto_save_task())

    async def _auto_save_task(self) -> None:
        """Wait and save if no more changes (debounced save)."""
        try:
            await asyncio.sleep(self.save_interval)

            if self._pending_changes:
                await self.save_settings()
                self._pending_changes = False
                _LOGGER.info("Auto-saved settings after %ss", self.save_interval)
        except asyncio.CancelledError:
            pass

    # Volume Control Methods

    async def set_volume(self, zone: int, volume: int) -> None:
        """Set volume for zone (0 = max, 150 = -150dB).

        Args:
            zone: Zone number (1-8)
            volume: Volume level (0-150)
        """
        await self._send_command(f"{CMD_SET_VOLUME}{zone}", str(volume), persist=True)

    async def get_volume(self, zone: int) -> None:
        """Query current volume for zone.

        Args:
            zone: Zone number (1-8)
        """
        await self._send_command(f"{CMD_GET_VOLUME}{zone}")

    async def volume_up(self, zone: int) -> None:
        """Increase volume by 3dB.

        Args:
            zone: Zone number (1-8)
        """
        await self._send_command(f"{CMD_VOLUME_UP}{zone}", persist=True)

    async def volume_down(self, zone: int) -> None:
        """Decrease volume by 3dB.

        Args:
            zone: Zone number (1-8)
        """
        await self._send_command(f"{CMD_VOLUME_DOWN}{zone}", persist=True)

    # Routing (Input Selection) Methods

    async def set_routing(self, zone: int, input_num: int) -> None:
        """Set input source for zone.

        Args:
            zone: Zone number (1-8)
            input_num: Input number (1-18)
        """
        await self._send_command(f"{CMD_SET_ROUTING}{zone}", str(input_num), persist=True)

    async def get_routing(self, zone: int) -> None:
        """Query current input for zone.

        Args:
            zone: Zone number (1-8)
        """
        await self._send_command(f"{CMD_GET_ROUTING}{zone}")

    # Mute Control Methods

    async def set_mute(self, zone: int, muted: bool) -> None:
        """Set mute state for zone.

        Args:
            zone: Zone number (1-8)
            muted: True to mute, False to unmute
        """
        await self._send_command(f"{CMD_SET_MUTE}{zone}", "1" if muted else "0", persist=True)

    async def get_mute(self, zone: int) -> None:
        """Query current mute state for zone.

        Args:
            zone: Zone number (1-8)
        """
        await self._send_command(f"{CMD_GET_MUTE}{zone}")

    # Paging Methods

    async def page_request(
        self,
        zones: list[int],
        priority: int = 1,
        pi_port: int = 1,
        global_flag: bool = False,
    ) -> None:
        """Request paging session.

        Args:
            zones: List of zone numbers (1-8)
            priority: Priority level (1 = highest, 999 = lowest)
            pi_port: Priority input port (1-8)
            global_flag: Global paging (fiber cascading)
        """
        # Convert zones list to bitmask (e.g., [2,3,5,7] -> 00000066)
        bitmask = 0
        for zone in zones:
            bitmask |= 1 << (zone - 1)
        bitmask_str = f"{bitmask:08x}".upper()

        # Format: PGRQ|001^1^00000066^0
        arg = f"{priority:03d}^{pi_port}^{bitmask_str}^{1 if global_flag else 0}"
        await self._send_command(CMD_PAGE_REQUEST, arg)

    async def page_start(self) -> None:
        """Start paging session."""
        await self._send_command(CMD_PAGE, "1")

    async def page_stop(self) -> None:
        """Stop paging session."""
        await self._send_command(CMD_PAGE, "0")

    # System Methods

    async def get_version(self) -> None:
        """Query firmware version (returns DSP version, not Webserver)."""
        await self._send_command(CMD_GET_VERSION)

    async def who_online(self) -> None:
        """Query who is online."""
        await self._send_command(CMD_WHO_ONLINE)

    async def save_settings(self) -> None:
        """Save settings to device memory (persists across power cycles)."""
        _LOGGER.info("Saving settings to device memory")
        await self._send_command(CMD_SAVE)

    async def reset_defaults(self) -> None:
        """Reset device to factory defaults."""
        _LOGGER.warning("Resetting device to factory defaults")
        await self._send_command(CMD_DEFAULT)
