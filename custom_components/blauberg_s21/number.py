"""Configured manual percentages, independent of actual fan readings."""

import math
from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from pybls21 import BypassType, ClimateDevice

from .client import (
    HR_BOOST_EX_SPEED,
    HR_BOOST_SU_SPEED,
    HR_FPLC_EX_SPEED,
    HR_FPLC_SU_SPEED,
    HR_SET_FILTER_TIMER,
    HR_SET_RH,
    HR_SET_TEMP_WINTER_SUMMER,
    SETTING_RANGES,
)
from .climate import schedule_active_error
from .coordinator import S21ConfigEntry
from .entity import S21Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: S21ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [S21Percentage(entry, "manual_fan_speed_percent")]
    if entry.runtime_data.data.bypass_type in (
        BypassType.BYPASS_ANALOGUE,
        BypassType.ROTOR_ANALOGUE,
    ):
        entities.append(S21Percentage(entry, "manual_bypass_position"))
    entities.extend(
        S21Setting(entry, description)
        for description in SETTINGS
        if description.available_fn(entry.runtime_data.data)
    )
    async_add_entities(entities)


class S21Percentage(S21Entity, NumberEntity):
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: S21ConfigEntry, key: str) -> None:
        super().__init__(entry, key)
        self._key = key
        self._attr_translation_key = key
        self._rotor = key == "manual_bypass_position" and (
            entry.runtime_data.data.bypass_type == BypassType.ROTOR_ANALOGUE
        )
        if self._rotor:
            self._attr_translation_key = "manual_rotor_speed"

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        value = (
            data.manual_fan_speed_percent
            if self._key == "manual_fan_speed_percent"
            else data.manual_bypass_position
        )
        return 100 - value if self._rotor and value is not None else value

    async def async_set_native_value(self, value: float) -> None:
        if (
            isinstance(value, bool)
            or not math.isfinite(value)
            or not value.is_integer()
            or not 0 <= value <= 100
        ):
            raise ServiceValidationError("Percentage must be an integer from 0 to 100")
        percentage = int(value)
        if (
            self._key == "manual_fan_speed_percent"
            and self.coordinator.data.is_schedule_mode
        ):
            raise schedule_active_error()

        async def command() -> None:
            client = self.coordinator.client
            if self._key == "manual_fan_speed_percent":
                # Configure the requested value before activating manual mode.
                await client.set_manual_fan_speed_percent(percentage)
                await client.set_fan_mode(255)
            else:
                # Setting a position does not implicitly change bypass/rotor mode.
                await client.set_bypass_position(
                    100 - percentage if self._rotor else percentage
                )

        await self.coordinator.async_execute(command)


@dataclass(frozen=True, kw_only=True)
class S21SettingDescription(NumberEntityDescription):
    address: int
    available_fn: Callable[[ClimateDevice], bool] = lambda d: True


SETTINGS = (
    S21SettingDescription(
        key="filter_interval",
        translation_key="filter_interval",
        address=HR_SET_FILTER_TIMER,
        native_unit_of_measurement=UnitOfTime.DAYS,
    ),
    *(
        S21SettingDescription(
            key=key,
            translation_key=key,
            address=address,
            native_unit_of_measurement=PERCENTAGE,
        )
        for key, address in (
            ("boost_supply_speed", HR_BOOST_SU_SPEED),
            ("boost_extract_speed", HR_BOOST_EX_SPEED),
            ("fireplace_supply_speed", HR_FPLC_SU_SPEED),
            ("fireplace_extract_speed", HR_FPLC_EX_SPEED),
        )
    ),
    S21SettingDescription(
        key="humidity_setpoint",
        translation_key="humidity_setpoint",
        address=HR_SET_RH,
        native_unit_of_measurement=PERCENTAGE,
        # Only useful with a humidity sensor fitted.
        available_fn=lambda d: d.current_humidity is not None,
    ),
    S21SettingDescription(
        key="winter_summer_temperature",
        translation_key="winter_summer_temperature",
        address=HR_SET_TEMP_WINTER_SUMMER,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    ),
)


class S21Setting(S21Entity, NumberEntity):
    """A documented device setting stored in a holding register."""

    entity_description: S21SettingDescription
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(
        self, entry: S21ConfigEntry, description: S21SettingDescription
    ) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description
        low, high = SETTING_RANGES[description.address]
        self._attr_native_min_value = low
        self._attr_native_max_value = high

    @property
    def native_value(self) -> float | None:
        return self.coordinator.client.setting(self.entity_description.address)

    async def async_set_native_value(self, value: float) -> None:
        if (
            isinstance(value, bool)
            or not math.isfinite(value)
            or not value.is_integer()
        ):
            raise ServiceValidationError("Value must be a whole number")
        address, number = self.entity_description.address, int(value)
        await self.coordinator.async_execute(
            lambda: self.coordinator.client.set_setting(address, number)
        )
