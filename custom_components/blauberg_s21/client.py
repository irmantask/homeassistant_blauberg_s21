"""S21 client extended with the filter replacement interval."""

from pybls21 import ClimateDevice
from pybls21 import S21Client as BaseS21Client

# HR_SetFILTER_TIMER (S21 Modbus table B55-8-1): 0 turns the timer off,
# otherwise 70-365 days.
HR_SET_FILTER_TIMER = 58
FILTER_INTERVAL_MIN = 70
FILTER_INTERVAL_MAX = 365


class S21Client(BaseS21Client):
    """pybls21 client that also reads and writes the filter interval."""

    filter_interval_days: int | None = None

    async def _poll(self) -> ClimateDevice:
        device = await super()._poll()
        (self.filter_interval_days,) = await self._read_holding_registers(
            HR_SET_FILTER_TIMER, count=1
        )
        return device

    async def set_filter_interval_days(self, days: int) -> None:
        """Set the filter replacement interval; 0 turns the timer off."""
        if type(days) is not int or not (
            days == 0 or FILTER_INTERVAL_MIN <= days <= FILTER_INTERVAL_MAX
        ):
            raise ValueError("Filter interval must be 0 (off) or 70-365 days")
        async with self._connection():
            await self._write_register(HR_SET_FILTER_TIMER, days)
