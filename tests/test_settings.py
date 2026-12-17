"""Settings and fireplace state read from the polled blocks."""

from dataclasses import replace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from pybls21 import S21Client as BaseS21Client

from custom_components.blauberg_s21.binary_sensor import S21FireplaceSensor
from custom_components.blauberg_s21.client import (
    HR_SET_FILTER_TIMER,
    HR_SET_RH,
    S21Client,
)
from custom_components.blauberg_s21.number import SETTINGS, S21Setting
from custom_components.blauberg_s21.sensor import (
    OPTIONAL_SENSORS,
    S21ConfigSensor,
    S21OptionalSensor,
)


async def test_holding_registers_are_kept():
    client = S21Client("s21.local", 502)
    assert client.setting(HR_SET_FILTER_TIMER) is None
    registers = list(range(76))
    with patch.object(
        BaseS21Client, "_read_holding_registers", AsyncMock(return_value=registers)
    ):
        assert await client._read_holding_registers(0, 76) == registers
        await client._read_holding_registers(80, 2)
    assert client.setting(HR_SET_FILTER_TIMER) == 58
    assert client.setting(200) is None


async def test_coil_read_includes_fireplace():
    client = S21Client("s21.local", 502)
    with patch.object(
        BaseS21Client,
        "_read_coils",
        AsyncMock(return_value=[True, False, True, False, True, False, False, False]),
    ) as read:
        assert await client._read_coils(0, 4) == [True, False, True, False]
        read.assert_awaited_once_with(0, count=5)
        await client._read_coils(10, 2)
        read.assert_awaited_with(10, 2)
    assert client.is_fireplace is True


@pytest.mark.parametrize(("address", "value"), [(58, 0), (58, 70), (58, 365), (45, 40)])
async def test_set_setting_writes(address, value):
    client = S21Client("s21.local", 502)
    client._client.connect = AsyncMock(return_value=True)
    with patch.object(S21Client, "_write_register", AsyncMock()) as write:
        await client.set_setting(address, value)
    write.assert_awaited_once_with(address, value)


@pytest.mark.parametrize(
    ("address", "value"),
    [
        (58, 1),
        (58, 69),
        (58, 366),
        (58, -1),
        (45, 39),
        (45, 81),
        (19, 101),
        (52, 4),
        (19, 50.0),
        (19, True),
    ],
)
async def test_set_setting_rejects_invalid(address, value):
    client = S21Client("s21.local", 502)
    with pytest.raises(ValueError):
        await client.set_setting(address, value)


async def test_setting_entities(hass, entry, client):
    await hass.config_entries.async_setup(entry.entry_id)
    filter_interval = S21Setting(entry, SETTINGS[0])
    assert filter_interval.native_value == 90
    assert filter_interval.native_max_value == 365
    await filter_interval.async_set_native_value(180)
    client.set_setting.assert_awaited_once_with(HR_SET_FILTER_TIMER, 180)
    for value in (float("nan"), 90.5, True):
        with pytest.raises(ServiceValidationError):
            await filter_interval.async_set_native_value(value)
    client.set_setting.side_effect = ValueError("bad")
    with pytest.raises(ServiceValidationError):
        await filter_interval.async_set_native_value(50)
    assert S21FireplaceSensor(entry).is_on is False


async def test_humidity_setpoint_needs_sensor(hass, entry, client, snapshot):
    humidity = next(d for d in SETTINGS if d.address == HR_SET_RH)
    assert not humidity.available_fn(snapshot)
    assert humidity.available_fn(replace(snapshot, current_humidity=45))
    await hass.config_entries.async_setup(entry.entry_id)
    assert hass.states.get("number.blauberg_s21_humidity_setpoint") is None
    assert hass.states.get("number.blauberg_s21_filter_replacement_interval")


async def test_optional_sensor_values():
    client = S21Client("s21.local", 502)
    assert client.temperature(5) is None
    assert client.battery_voltage() is None
    registers = [0] * 39
    registers[5] = 206  # 20.6 °C
    registers[6] = 0x10000 - 32768  # missing
    registers[7] = 32767  # shorted
    registers[8] = 0x10000 - 25  # -2.5 °C
    registers[9] = 3012
    registers[12] = 640
    with patch.object(
        BaseS21Client, "_read_input_registers", AsyncMock(return_value=registers)
    ):
        await client._read_input_registers(0, 39)
        await client._read_input_registers(52, 2)
    assert client.temperature(5) == 20.6
    assert client.temperature(6) is None
    assert client.temperature(7) is None
    assert client.temperature(8) == -2.5
    assert client.battery_voltage() == 3.012
    assert client.reading(12) == 640
    assert client.reading(13) is None


async def test_optional_sensor_entity(hass, entry, client):
    await hass.config_entries.async_setup(entry.entry_id)
    client.temperature.return_value = 21.5
    panel = S21OptionalSensor(entry, OPTIONAL_SENSORS[0])
    assert panel.native_value == 21.5
    assert not OPTIONAL_SENSORS[0].entity_registry_enabled_default


async def test_config_states():
    client = S21Client("s21.local", 502)
    assert client.config_state(54) is None
    registers = [0] * 76
    registers[53], registers[54], registers[55], registers[56] = 2, 1, 0, 9
    client.holding_registers = registers
    assert client.config_state(53) == "supply"
    assert client.config_state(54) == "electric"
    assert client.config_state(55) == "none"
    assert client.config_state(56) is None  # undocumented value


async def test_config_sensor_entity(hass, entry, client):

    await hass.config_entries.async_setup(entry.entry_id)
    client.config_state.return_value = "electric"
    sensor = S21ConfigSensor(entry, "main_heater_type", 54)
    assert sensor.native_value == "electric"
    assert sensor.options == ["none", "electric", "water"]
