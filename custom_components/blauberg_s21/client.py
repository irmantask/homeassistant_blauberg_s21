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


class S21Client(BaseS21Client):
    """pybls21 client that keeps the polled settings and fireplace state."""

    holding_registers: list[int] | None = None
    is_fireplace: bool | None = None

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
