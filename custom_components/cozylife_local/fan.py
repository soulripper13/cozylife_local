"""Fan entities for APK-catalogued CozyLife Wi-Fi motor products."""

from __future__ import annotations

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CozyLifeCoordinator

_POWER_DPID = "1"
_PERCENTAGE_SPEED_DPID = "4"
_THREE_SPEED_DPID = "9"
_WIND_MODE_DPID = "11"
_WIND_MODE_OPTIONS = {
    0: "Normal",
    1: "Natural",
    2: "Sleep",
    3: "Forest",
    4: "Maternal and infant",
    5: "AI smart",
}
_WIND_MODE_VALUES = {value: key for key, value in _WIND_MODE_OPTIONS.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities,
) -> None:
    """Set up catalogued Wi-Fi fan entities."""
    coordinator: CozyLifeCoordinator = hass.data[DOMAIN][config_entry.entry_id]
    if coordinator.classification.is_fan:
        async_add_entities([CozyLifeFan(coordinator)])


class CozyLifeFan(CoordinatorEntity[CozyLifeCoordinator], FanEntity):
    """A CozyLife Wi-Fi fan using the vendor motor DPID definitions."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        """Initialize a native Home Assistant fan entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device.device_id}_fan"
        self._dpids = set(coordinator.device.dpid or [])
        features = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
        self._attr_speed_count = 3 if self._speed_dpid == _THREE_SPEED_DPID else 100
        if self._speed_dpid is not None:
            features |= FanEntityFeature.SET_SPEED
        if _WIND_MODE_DPID in self._dpids:
            features |= FanEntityFeature.PRESET_MODE
            self._attr_preset_modes = list(_WIND_MODE_VALUES)
        self._attr_supported_features = features

    @property
    def _speed_dpid(self) -> str | None:
        """Return the highest-fidelity speed control the model exposes."""
        # DPID 16 is a gear index with no verified model-specific scale.
        for dpid in (_PERCENTAGE_SPEED_DPID, _THREE_SPEED_DPID):
            if dpid in self._dpids:
                return dpid
        return None

    @property
    def device_info(self) -> DeviceInfo:
        """Return the parent device metadata."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.device.device_id)},
            name=self.coordinator.device.device_model_name,
            manufacturer="CozyLife",
            model=self.coordinator.device.pid,
        )

    @property
    def is_on(self) -> bool | None:
        """Return the vendor motor relay state."""
        raw = (self.coordinator.data or {}).get(_POWER_DPID)
        if isinstance(raw, bool):
            return raw
        value = _integer_report(raw)
        return bool(value) if value in (0, 1) else None

    @property
    def percentage(self) -> int | None:
        """Translate the documented fan speed DPIDs to a percentage."""
        if self.is_on is False:
            return 0
        dpid = self._speed_dpid
        raw = (self.coordinator.data or {}).get(dpid) if dpid else None
        value = _integer_report(raw)
        if value is None:
            return None
        if dpid == _THREE_SPEED_DPID:
            return (value + 1) * 100 // 3 if 0 <= value <= 2 else None
        return value if 0 <= value <= 100 else None

    @property
    def preset_mode(self) -> str | None:
        """Normal is manual speed control, while other wind modes are presets."""
        value = _integer_report((self.coordinator.data or {}).get(_WIND_MODE_DPID))
        return _WIND_MODE_OPTIONS.get(value) if value != 0 else None

    async def _async_apply(self, payload: dict[str, int]) -> None:
        """Publish optimistic state only for the fields actually written."""
        if await self.coordinator.device.async_set_state(payload):
            self.coordinator.data.update(payload)
            self.async_write_ha_state()

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs,
    ) -> None:
        """Apply the requested power, speed and wind mode in one local command."""
        payload = {_POWER_DPID: 1}
        if percentage is not None:
            if type(percentage) is not int or not 0 <= percentage <= 100:
                raise ValueError("Fan percentage must be an integer from 0 to 100")
            if percentage == 0:
                await self.async_turn_off()
                return
            dpid = self._speed_dpid
            if dpid is None:
                raise ValueError("This fan has no verified speed control")
            payload[dpid] = (
                min(2, (percentage * 3 - 1) // 100)
                if dpid == _THREE_SPEED_DPID
                else percentage
            )
            if _WIND_MODE_DPID in self._dpids and preset_mode is None:
                payload[_WIND_MODE_DPID] = 0
        if preset_mode is not None:
            if _WIND_MODE_DPID not in self._dpids:
                raise ValueError("This fan has no verified preset control")
            payload[_WIND_MODE_DPID] = _WIND_MODE_VALUES[preset_mode]
        await self._async_apply(payload)

    async def async_turn_off(self, **kwargs) -> None:
        """Stop the fan without discarding its remembered speed."""
        await self._async_apply({_POWER_DPID: 0})

    async def async_set_percentage(self, percentage: int) -> None:
        """Write both power and speed instead of assuming speed powers on."""
        await self.async_turn_on(percentage=percentage)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Apply a documented wind mode with an explicit power-on command."""
        await self.async_turn_on(preset_mode=preset_mode)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write a new Home Assistant state when a full property frame arrives."""
        self.async_write_ha_state()


def _integer_report(raw: object) -> int | None:
    """Accept exact numeric reports without coercing invalid enums or infinities."""
    if isinstance(raw, bool):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if isinstance(raw, float) and raw != value:
        return None
    return value
