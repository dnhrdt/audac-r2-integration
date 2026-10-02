"""Constants for the Audac R2 integration."""

DOMAIN = "audac_r2"

# Configuration keys
CONF_DEVICE_ADDRESS = "device_address"
CONF_AUTO_SAVE = "auto_save"
CONF_SAVE_INTERVAL = "save_interval"

# Defaults
DEFAULT_PORT = 5001
DEFAULT_DEVICE_ADDRESS = "R001"
DEFAULT_SOURCE_ADDRESS = "F001"
DEFAULT_AUTO_SAVE = False
DEFAULT_SAVE_INTERVAL = 300  # seconds

# Device specifications
NUM_ZONES = 8
NUM_INPUTS = 18

# Input mapping
INPUT_NAMES = {
    1: "Input 1 (Analog)",
    2: "Input 2 (Analog)",
    3: "Input 3 (Analog)",
    4: "Input 4 (Analog)",
    5: "Input 5 (Analog)",
    6: "Input 6 (Analog)",
    7: "Input 7 (Analog)",
    8: "Input 8 (Analog)",
    11: "Input 11 (Digital/Optical)",
    12: "Input 12 (Priority 1)",
    13: "Input 13 (Priority 2)",
    14: "Test: Sine Wave",
    15: "Test: White Noise",
    16: "Test: Pink Noise",
    17: "Wall Panel 1 (RS485)",
    18: "Wall Panel 2 (RS485)",
}

# Volume range (R2 uses 0 to 150, where 0 = max, 150 = -150dB)
VOLUME_MIN = 0
VOLUME_MAX = 150

# Protocol
COMMAND_START = "#"
COMMAND_DELIMITER = "|"
COMMAND_CHECKSUM_UNDEFINED = "U"
COMMAND_END = "\r\n"

# Response acknowledgments
ACK_SUCCESS = "+"
ACK_NACK = "-"
ACK_LOAD = "L"

# Commands
CMD_SET_VOLUME = "SV"
CMD_GET_VOLUME = "GV"
CMD_VOLUME_UP = "SVU"
CMD_VOLUME_DOWN = "SVD"
CMD_SET_ROUTING = "SR"
CMD_GET_ROUTING = "GR"
CMD_SET_MUTE = "SM"
CMD_GET_MUTE = "GM"
CMD_PAGE_REQUEST = "PGRQ"
CMD_PAGE = "PG"
CMD_GET_VERSION = "GSV"
CMD_WHO_ONLINE = "WOR"
CMD_SAVE = "SAVE"
CMD_DEFAULT = "DEF"

# Broadcast updates
UPDATE_VOLUME = "V"
UPDATE_ROUTING = "R"
UPDATE_MUTE = "M"
UPDATE_VU = "VU"

# Connection
RECONNECT_DELAY = 5  # seconds, first retry after a connection loss
MAX_RECONNECT_DELAY = 300  # seconds, cap for the exponential backoff
MAX_RECONNECT_ATTEMPTS = 5  # failed attempts logged as warnings, later ones at debug
IDLE_TIMEOUT = 30  # seconds without data before the client probes the device
PROBE_TIMEOUT = 10  # seconds to wait for any answer to the probe
