"""NeerMithran universal node board: one list of parts and connections.

make_schematic.py and make_board.py both read this file, so the schematic and
the board always agree. Pins match firmware/node/config.h.
"""

REV = "0.1"
DATE = "2026-12-20"
BOARD_W, BOARD_H = 92.0, 75.0  # mm

XH = "Connector_JST:JST_XH_B{0}B-XH-A_1x{0:02d}_P2.50mm_Vertical"
R = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal"
CD = "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm"

# ref: (symbol, value, footprint, {pin: net}, (x, y, rotation) on the board)
PARTS = {
    "U1": ("MCU_Module:Arduino_Nano_v2.x", "Arduino Nano", "Module:Arduino_Nano", {
        "4": "GND", "5": "LORA_AUX", "6": "DHT_DATA", "7": "LORA_TXD", "8": "D5_TX", "9": "D6_M0",
        "10": "D7_M1", "11": "PUMP", "12": "TRIG", "13": "ECHO", "14": "VALVE1", "15": "VALVE2",
        "22": "SOIL", "23": "SDA", "24": "SCL", "25": "VBAT_SENSE", "27": "+5V", "29": "GND",
    }, (48, 32.3, 0)),
    "U2": ("neermithran:E220-900T22D", "E220-900T22D", "neermithran:E220-900T22D", {
        "1": "LORA_M0", "2": "LORA_M1", "3": "LORA_RXD", "4": "LORA_TXD", "5": "LORA_AUX", "6": "+5V", "7": "GND",
    }, (12, 35.8, 180)),
    "R1": ("Device:R", "1k", R, {"1": "D5_TX", "2": "LORA_RXD"}, (36.6, 48.5, 180)),
    "R2": ("Device:R", "2k", R, {"1": "LORA_RXD", "2": "GND"}, (25.4, 48.5, 180)),
    "R3": ("Device:R", "1k", R, {"1": "D6_M0", "2": "LORA_M0"}, (36.6, 44.5, 180)),
    "R4": ("Device:R", "2k", R, {"1": "LORA_M0", "2": "GND"}, (25.4, 44.5, 180)),
    "R5": ("Device:R", "1k", R, {"1": "D7_M1", "2": "LORA_M1"}, (36.6, 40.5, 180)),
    "R6": ("Device:R", "2k", R, {"1": "LORA_M1", "2": "GND"}, (25.4, 40.5, 180)),
    "R7": ("Device:R", "10k", R, {"1": "+5V", "2": "DHT_DATA"}, (70, 40, 0)),
    "R8": ("Device:R", "100k", R, {"1": "VBAT", "2": "VBAT_SENSE"}, (70, 53, 0)),
    "R9": ("Device:R", "100k", R, {"1": "VBAT_SENSE", "2": "GND"}, (70, 57, 0)),
    "R10": ("Device:R", "10k", R, {"1": "PUMP", "2": "RELAY_IDLE"}, (36.6, 52.5, 180)),
    "R11": ("Device:R", "10k", R, {"1": "VALVE1", "2": "RELAY_IDLE"}, (36.6, 56, 180)),
    "R12": ("Device:R", "10k", R, {"1": "VALVE2", "2": "RELAY_IDLE"}, (36.6, 59.5, 180)),
    "C1": ("Device:C_Polarized", "470uF 16V", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
           {"1": "+5V", "2": "GND"}, (36, 27, 90)),
    "C2": ("Device:C", "100nF", CD, {"1": "+5V", "2": "GND"}, (36, 36, 90)),
    "C3": ("Device:C", "100nF", CD, {"1": "SOIL", "2": "GND"}, (70, 28, 0)),
    "D1": ("Device:D_Schottky", "1N5819", "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
           {"1": "+5V", "2": "VIN_5V"}, (54, 18, 0)),
    "J1": ("Connector:Screw_Terminal_01x02", "5V IN", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
           {"1": "VIN_5V", "2": "GND"}, (66, 6.2, 180)),
    "J2": ("Connector_Generic:Conn_01x03", "SOIL", XH.format(3), {"1": "+5V", "2": "GND", "3": "SOIL"}, (86, 18, 270)),
    "J3": ("Connector_Generic:Conn_01x03", "DHT11", XH.format(3), {"1": "+5V", "2": "DHT_DATA", "3": "GND"}, (86, 31, 270)),
    "J6": ("Connector_Generic:Conn_01x04", "I2C", XH.format(4), {"1": "+5V", "2": "GND", "3": "SDA", "4": "SCL"}, (86, 43.5, 270)),
    "J7": ("Connector_Generic:Conn_01x02", "BATTERY SENSE", XH.format(2), {"1": "VBAT", "2": "GND"}, (86, 59, 270)),
    "J4": ("Connector_Generic:Conn_01x04", "TANK", XH.format(4), {"1": "+5V", "2": "TRIG", "3": "ECHO", "4": "GND"}, (28, 70, 0)),
    "J5": ("Connector_Generic:Conn_01x05", "RELAYS", XH.format(5),
           {"1": "+5V", "2": "GND", "3": "PUMP", "4": "VALVE1", "5": "VALVE2"}, (11, 70, 0)),
    "JP1": ("Connector_Generic:Conn_01x03", "RELAY IDLE", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
            {"1": "+5V", "2": "RELAY_IDLE", "3": "GND"}, (9, 51, 0)),
}
HOLES = {"H1": (4, 4), "H2": (88, 4), "H3": (4, 71), "H4": (88, 71)}
WIDE = {"+5V": 1.0, "VIN_5V": 1.2, "GND": 0.8}  # mm; everything else is 0.4
