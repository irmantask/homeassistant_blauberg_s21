"""S21 client extended with documented settings that pybls21 does not expose.

Register numbers follow the S21 Modbus table (B55-8-1). All values come from
the blocks pybls21 already polls, so no extra Modbus requests are made.
"""

from pybls21 import S21Client as BaseS21Client

CL_FPLC_MODE = 4  # Fireplace mode active (read only)

HR_BOOST_SU_SPEED = 19
HR_BOOST_EX_SPEED = 20
HR_FPLC_SU_SPEED = 21
HR_FPLC_EX_SPEED = 22
HR_SET_RH = 45
HR_SET_TEMP_WINTER_SUMMER = 52
HR_SET_FILTER_TIMER = 58  # 0 turns the timer off, otherwise 70-365 days

# Read-only configuration, shown as diagnostics (value -> state key).
HR_SEL_TEMP_SENSOR = 53
HR_MAIN_HEATER_TYPE = 54
HR_COOLER_TYPE = 55
HR_DEF_MODE = 56
CONFIG_STATES = {
    HR_SEL_TEMP_SENSOR: {0: "extract", 1: "panel", 2: "supply"},
    HR_MAIN_HEATER_TYPE: {0: "none", 1: "electric", 2: "water"},
    HR_COOLER_TYPE: {0: "none", 1: "relay", 2: "analog"},
    HR_DEF_MODE: {0: "off", 1: "preheater", 2: "bypass_rotor", 3: "fan_imbalance"},
}

FILTER_INTERVAL_MIN = 70
FILTER_INTERVAL_MAX = 365

# Writable settings and their documented ranges.
SETTING_RANGES = {
    HR_BOOST_SU_SPEED: (0, 100),
    HR_BOOST_EX_SPEED: (0, 100),
    HR_FPLC_SU_SPEED: (0, 100),
    HR_FPLC_EX_SPEED: (0, 100),
    HR_SET_RH: (40, 80),
    HR_SET_TEMP_WINTER_SUMMER: (5, 15),
    HR_SET_FILTER_TIMER: (0, FILTER_INTERVAL_MAX),
}


def validate_setting(address: int, value: int) -> None:
    """Raise ValueError unless the value is allowed for the register."""
    low, high = SETTING_RANGES[address]
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Value must be between {low} and {high}")
    if address == HR_SET_FILTER_TIMER and 0 < value < FILTER_INTERVAL_MIN:
        raise ValueError("Filter interval must be 0 (off) or 70-365 days")


# Optional sensor input registers; 0 or -32768 means the sensor is missing.
IR_CUR_TEMP_EXT = 5  # Wired control panel temperature, 0.1 °C
IR_CUR_TEMP_AFTER_PREHEATER = 6
IR_CUR_TEMP_BEFORE_MAIN_HEATER = 7
IR_CUR_TEMP_WATER = 8  # Return water temperature
IR_CUR_VBAT = 9  # Clock battery, mV
IR_CUR_RH_EXT = 11
IR_CUR_CO2_INT = 12
IR_CUR_CO2_EXT = 13
IR_CUR_PM25_INT = 14
IR_CUR_PM25_EXT = 15
IR_CUR_VOC_INT = 16
IR_CUR_VOC_EXT = 17

_TEMP_MISSING = -32768
_TEMP_SHORTED = 32767


def _signed(value: int) -> int:
    return value - 0x10000 if value >= 0x8000 else value


class S21Client(BaseS21Client):
    """pybls21 client that keeps the polled settings and fireplace state."""

    holding_registers: list[int] | None = None
    input_registers: list[int] | None = None
    is_fireplace: bool | None = None

    def _input(self, address: int) -> int | None:
        registers = self.input_registers
        return registers[address] if registers and address < len(registers) else None

    def temperature(self, address: int) -> float | None:
        """Optional temperature in °C; None when missing or shorted."""
        raw = self._input(address)
        if raw is None:
            return None
        value = _signed(raw)
        if value in (_TEMP_MISSING, _TEMP_SHORTED):
            return None
        return value / 10

    def reading(self, address: int) -> int | None:
        """Optional sensor value; None when the sensor is missing (0)."""
        value = self._input(address)
        return value or None

    def battery_voltage(self) -> float | None:
        raw = self._input(IR_CUR_VBAT)
        return raw / 1000 if raw else None

    async def _read_input_registers(self, address: int, count: int) -> list[int]:
        registers = await super()._read_input_registers(address, count)
        if address == 0:
            self.input_registers = registers
        return registers

    def config_state(self, address: int) -> str | None:
        """Documented state name of a configuration register, if known."""
        value = self.setting(address)
        return None if value is None else CONFIG_STATES[address].get(value)

    def setting(self, address: int) -> int | None:
        """Last polled value of a holding register."""
        registers = self.holding_registers
        return registers[address] if registers and address < len(registers) else None

    async def _read_holding_registers(self, address: int, count: int) -> list[int]:
        registers = await super()._read_holding_registers(address, count)
        if address == 0:
            self.holding_registers = registers
        return registers

    async def _read_coils(self, address: int, count: int) -> list[bool]:
        if address == 0 and count == CL_FPLC_MODE:
            # Extend the existing coil read by one bit for fireplace mode.
            bits = await super()._read_coils(0, count=CL_FPLC_MODE + 1)
            self.is_fireplace = bits[CL_FPLC_MODE]
            return bits[:CL_FPLC_MODE]
        return await super()._read_coils(address, count)

    async def set_setting(self, address: int, value: int) -> None:
        """Write one documented setting after validating its range."""
        validate_setting(address, value)
        async with self._connection():
            await self._write_register(address, value)
