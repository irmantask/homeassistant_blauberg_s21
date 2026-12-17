"""Filter replacement interval (HR 58)."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from pybls21 import S21Client as BaseS21Client

from custom_components.blauberg_s21.client import HR_SET_FILTER_TIMER, S21Client
from custom_components.blauberg_s21.number import S21FilterInterval


async def test_poll_reads_interval(snapshot):
    client = S21Client("s21.local", 502)
    with (
        patch.object(BaseS21Client, "_poll", AsyncMock(return_value=snapshot)),
        patch.object(
            S21Client, "_read_holding_registers", AsyncMock(return_value=[120])
        ) as read,
    ):
        assert await client._poll() is snapshot
    read.assert_awaited_once_with(HR_SET_FILTER_TIMER, count=1)
    assert client.filter_interval_days == 120


@pytest.mark.parametrize("days", [0, 70, 365])
async def test_set_interval_writes_register(days):
    client = S21Client("s21.local", 502)
    client._client.connect = AsyncMock(return_value=True)
    with patch.object(S21Client, "_write_register", AsyncMock()) as write:
        await client.set_filter_interval_days(days)
    write.assert_awaited_once_with(HR_SET_FILTER_TIMER, days)


@pytest.mark.parametrize("days", [-1, 1, 69, 366, 90.0, True])
async def test_set_interval_rejects_invalid(days):
    client = S21Client("s21.local", 502)
    with pytest.raises(ValueError):
        await client.set_filter_interval_days(days)


async def test_number_entity(hass, entry, client):
    await hass.config_entries.async_setup(entry.entry_id)
    number = S21FilterInterval(entry)
    assert number.native_value == 90
    await number.async_set_native_value(180)
    client.set_filter_interval_days.assert_awaited_once_with(180)
    for value in (float("nan"), 90.5, True):
        with pytest.raises(ServiceValidationError):
            await number.async_set_native_value(value)
    client.set_filter_interval_days.side_effect = ValueError("bad")
    with pytest.raises(ServiceValidationError):
        await number.async_set_native_value(50)
