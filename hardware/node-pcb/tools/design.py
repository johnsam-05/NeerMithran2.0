"""NeerMithran universal node board: one list of parts and connections.

make_schematic.py and make_board.py both read this file, so the schematic and
the board always agree. Pins match firmware/node/config.h.
"""

REV = "0.2"
DATE = "2026-12-20"
BOARD_W, BOARD_H = 100.0, 100.0  # mm

XH = "Connector_JST:JST_XH_B{0}B-XH-A_1x{0:02d}_P2.50mm_Vertical"
R = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal"
CD = "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm"

# ref: (symbol, value, footprint, {pin: net}, (x, y, rotation) on the board)
PARTS = {
    "U1": ("MCU_Module:Arduino_Nano_v2.x", "Arduino Nano", "Module:Arduino_Nano", {
        "4": "GND", "5": "LORA_AUX", "6": "DHT_DATA", "7": "LORA_TXD", "8": "D5_TX", "9": "D6_M0",
        "10": "D7_M1", "11": "PUMP", "12": "TRIG", "13": "ECHO", "14": "VALVE1", "15": "VALVE2",
        "22": "SOIL", "23": "SDA", "24": "SCL", "25": "VBAT_SENSE", "27": "+5V", "29": "GND",
    }, (48, 57.3, 0)),
    "U2": ("neermithran:E220-900T22D", "E220-900T22D", "neermithran:E220-900T22D", {
        "1": "LORA_M0", "2": "LORA_M1", "3": "LORA_RXD", "4": "LORA_TXD", "5": "LORA_AUX", "6": "+5V", "7": "GND",
    }, (12, 35.8, 180)),
    "R1": ("Device:R", "1k", R, {"1": "D5_TX", "2": "LORA_RXD"}, (36.6, 58, 180)),
    "R2": ("Device:R", "2k", R, {"1": "LORA_RXD", "2": "GND"}, (25.4, 58, 180)),
    "R3": ("Device:R", "1k", R, {"1": "D6_M0", "2": "LORA_M0"}, (36.6, 54, 180)),
    "R4": ("Device:R", "2k", R, {"1": "LORA_M0", "2": "GND"}, (25.4, 54, 180)),
    "R5": ("Device:R", "1k", R, {"1": "D7_M1", "2": "LORA_M1"}, (36.6, 50, 180)),
    "R6": ("Device:R", "2k", R, {"1": "LORA_M1", "2": "GND"}, (25.4, 50, 180)),
    "R7": ("Device:R", "10k", R, {"1": "+5V", "2": "DHT_DATA"}, (67.3, 56, 0)),
    "R8": ("Device:R", "100k", R, {"1": "VBAT", "2": "VBAT_SENSE"}, (67.3, 60, 0)),
    "R9": ("Device:R", "100k", R, {"1": "VBAT_SENSE", "2": "GND"}, (67.3, 64, 0)),
    "R10": ("Device:R", "10k", R, {"1": "PUMP", "2": "RELAY_IDLE"}, (36.6, 72, 180)),
    "R11": ("Device:R", "10k", R, {"1": "VALVE1", "2": "RELAY_IDLE"}, (36.6, 75.5, 180)),
    "R12": ("Device:R", "10k", R, {"1": "VALVE2", "2": "RELAY_IDLE"}, (36.6, 79, 180)),
    "C1": ("Device:C_Polarized", "470uF 16V", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
           {"1": "+5V", "2": "GND"}, (35.5, 36.5, 90)),
    "C2": ("Device:C", "100nF", CD, {"1": "+5V", "2": "GND"}, (42, 39, 90)),
    "C3": ("Device:C", "100nF", CD, {"1": "SOIL", "2": "GND"}, (68.6, 71.4, 0)),
    "C4": ("Device:C", "100nF", CD, {"1": "VBAT_SENSE", "2": "GND"}, (68.6, 67.7, 0)),
    "D1": ("Device:D_Schottky", "1N5819", "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
           {"1": "+5V", "2": "VIN_5V"}, (56.6, 28, 90)),
    "J1": ("Connector:Screw_Terminal_01x02", "5V IN", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
           {"1": "VIN_5V", "2": "GND"}, (73.6, 6.2, 180)),
    "J2": ("Connector_Generic:Conn_01x03", "SOIL", XH.format(3), {"1": "+5V", "2": "GND", "3": "SOIL"}, (69, 95, 0)),
    "J3": ("Connector_Generic:Conn_01x03", "DHT11", XH.format(3), {"1": "+5V", "2": "DHT_DATA", "3": "GND"}, (80.5, 95, 0)),
    "J6": ("Connector_Generic:Conn_01x04", "I2C", XH.format(4), {"1": "+5V", "2": "GND", "3": "SDA", "4": "SCL"}, (5, 63, 90)),
    "J4": ("Connector_Generic:Conn_01x04", "TANK", XH.format(4), {"1": "+5V", "2": "TRIG", "3": "ECHO", "4": "GND"}, (28, 95, 0)),
    "J5": ("Connector_Generic:Conn_01x05", "RELAYS", XH.format(5),
           {"1": "+5V", "2": "GND", "3": "PUMP", "4": "VALVE1", "5": "VALVE2"}, (11, 95, 0)),
    "JP1": ("Connector_Generic:Conn_01x03", "RELAY IDLE", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
            {"1": "+5V", "2": "RELAY_IDLE", "3": "GND"}, (10, 71.5, 0)),
    # solar charging and battery (soil nodes)
    "J8": ("Connector:Screw_Terminal_01x02", "SOLAR", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
           {"1": "SOLAR", "2": "GND"}, (61.5, 6.2, 180)),
    "D3": ("Device:D_Schottky", "1N5819", "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
           {"1": "CHARGE_IN", "2": "SOLAR"}, (53, 28, 90)),
    "U3": ("neermithran:TP4056_Module", "TP4056 charger", "neermithran:TP4056_Module_17x28mm", {
        "1": "CHARGE_IN", "2": "GND", "3": "CELL+", "4": "CELL-", "5": "VBAT", "6": "GND"}, (42, 15.2, 0)),
    "BT1": ("Device:Battery_Cell", "18650", "Battery:BatteryHolder_MPD_BH-18650-PC", {"1": "CELL+", "2": "CELL-"}, (88.2, 12, 270)),
    "SW1": ("Connector_Generic:Conn_01x02", "POWER", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
            {"1": "VBAT", "2": "BOOST_IN"}, (48.5, 34, 0)),
    "U4": ("neermithran:MT3608_Module", "MT3608 booster", "neermithran:MT3608_Module_17x36mm", {
        "1": "BOOST_IN", "2": "GND", "3": "BOOST_5V", "4": "GND"}, (68, 33.5, 0)),
    "D2": ("Device:D_Schottky", "1N5819", "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
           {"1": "+5V", "2": "BOOST_5V"}, (54.8, 47, 90)),
}
HOLES = {"H1": (4, 4), "H2": (96, 4), "H3": (4, 96), "H4": (96, 96)}
WIDE = {"+5V": 1.0, "VIN_5V": 1.2, "GND": 0.8, "SOLAR": 1.2, "CHARGE_IN": 1.2, "CELL+": 1.2, "CELL-": 1.2, "VBAT": 1.2,
        "BOOST_IN": 1.2, "BOOST_5V": 1.2}  # mm; everything else is 0.4
