import logging

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    LIGHT_COUNTDOWN,
    MIC_SENSITIVITY,
    PLUG_COUNTDOWN,
    SCENE_SPEED,
    WORK_MODE,
)
from .coordinator import CozyLifeCoordinator
from .light_profiles import LightProfile

_LOGGER = logging.getLogger(__name__)

MAX_COUNTDOWN_SECONDS = 24 * 60 * 60


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities,
):
    """Set up CozyLife number platform."""
    coordinator: CozyLifeCoordinator = hass.data[DOMAIN][config_entry.entry_id]
    dpids = set(coordinator.device.dpid or [])

    if (
        PLUG_COUNTDOWN in dpids
        and coordinator.classification.supports_plug_metering
    ):
        async_add_entities([CozyLifePlugCountdownNumber(coordinator)])
        return

    entities = []
    if coordinator.classification.is_light:
        if LIGHT_COUNTDOWN in dpids:
            entities.append(CozyLifeLightCountdownNumber(coordinator))
        profile = LightProfile(coordinator.device)
        if profile.speed:
            entities.append(CozyLifeSceneSpeedNumber(coordinator))
        if profile.mic:
            entities.append(CozyLifeMicSensitivityNumber(coordinator))
    if entities:
        async_add_entities(entities)
        return

    _LOGGER.debug(
        "Device has no supported number DPIDs, skipping number setup.",
    )


class CozyLifeCountdownNumberBase(
    CoordinatorEntity[CozyLifeCoordinator],
    NumberEntity,
):
    """Countdown/timer control for CozyLife devices."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:timer-outline"
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = MAX_COUNTDOWN_SECONDS
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    _countdown_dpid: str
    _device_kind: str

    def __init__(
        self,
        coordinator: CozyLifeCoordinator,
        *,
        dpid: str,
        unique_suffix: str,
        device_kind: str,
    ) -> None:
        super().__init__(coordinator)
        self._countdown_dpid = dpid
        self._device_kind = device_kind
        self._attr_name = "Countdown"
        self._attr_unique_id = f"{coordinator.device.device_id}_{unique_suffix}"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.device.device_id)},
            name=self.coordinator.device.device_model_name,
            manufacturer="CozyLife",
            model=self.coordinator.device.pid,
        )

    @property
    def native_value(self) -> int | None:
        raw = self.coordinator.data.get(self._countdown_dpid)
        if raw is None or isinstance(raw, bool):
            return None

        try:
            value = int(raw)
        except (TypeError, ValueError, OverflowError):
            return None

        if isinstance(raw, float) and raw != value:
            return None
        return value if 0 <= value <= MAX_COUNTDOWN_SECONDS else None

    async def async_set_native_value(self, value: float) -> None:
        countdown = max(0, min(MAX_COUNTDOWN_SECONDS, int(value)))
        payload = {self._countdown_dpid: countdown}

        if await self.coordinator.device.async_set_state(payload):
            self.coordinator.data[self._countdown_dpid] = countdown
            await self._async_after_countdown_set(countdown)
            self.async_write_ha_state()
        else:
            _LOGGER.warning(
                "Failed to set CozyLife %s countdown",
                self._device_kind,
            )

    async def _async_after_countdown_set(self, countdown: int) -> None:
        """Handle additional behavior after countdown writes."""

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


class CozyLifePlugCountdownNumber(CozyLifeCountdownNumberBase):
    """Countdown/timer control for CozyLife metered smart plugs."""

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=PLUG_COUNTDOWN,
            unique_suffix="countdown",
            device_kind="plug",
        )


class CozyLifeLightCountdownNumber(CozyLifeCountdownNumberBase):
    """Countdown/timer control for CozyLife lights."""

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=LIGHT_COUNTDOWN,
            unique_suffix="countdown",
            device_kind="light",
        )


class CozyLifeLightNumberBase(
    CoordinatorEntity[CozyLifeCoordinator],
    NumberEntity,
):
    """Bounded numeric DPID control for CozyLife lights."""

    _attr_has_entity_name = True
    _attr_mode = NumberMode.SLIDER
    _attr_native_step = 1

    _dpid: str
    _minimum: int
    _maximum: int

    def __init__(
        self,
        coordinator: CozyLifeCoordinator,
        *,
        dpid: str,
        name: str,
        unique_suffix: str,
        icon: str,
        minimum: int,
        maximum: int,
    ) -> None:
        super().__init__(coordinator)
        self._dpid = dpid
        self._minimum = minimum
        self._maximum = maximum
        self._attr_name = name
        self._attr_icon = icon
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_unique_id = f"{coordinator.device.device_id}_{unique_suffix}"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.device.device_id)},
            name=self.coordinator.device.device_model_name,
            manufacturer="CozyLife",
            model=self.coordinator.device.pid,
        )

    @property
    def native_value(self) -> int | None:
        raw = self.coordinator.data.get(self._dpid)
        if raw is None or isinstance(raw, bool):
            return None
        try:
            value = int(raw)
        except (TypeError, ValueError, OverflowError):
            return None
        if isinstance(raw, float) and raw != value:
            return None
        if self._dpid == SCENE_SPEED:
            return round(value / 10) if 10 <= value <= 1000 else None
        return value if self._minimum <= value <= self._maximum else None

    async def async_set_native_value(self, value: float) -> None:
        clamped = max(self._minimum, min(self._maximum, int(value)))
        payload = {self._dpid: clamped}
        if self._dpid == SCENE_SPEED:
            payload[self._dpid] *= 10
        elif not LightProfile(self.coordinator.device).indexes:
            payload[WORK_MODE] = 2
        if await self.coordinator.device.async_set_state(payload):
            self.coordinator.data.update(payload)
            self.coordinator.async_update_listeners()
        else:
            _LOGGER.warning("Failed to set CozyLife DPID %s", self._dpid)

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


class CozyLifeSceneSpeedNumber(CozyLifeLightNumberBase):
    """Scene speed displayed as a percentage."""

    _attr_native_unit_of_measurement = "%"

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=SCENE_SPEED,
            name="Effect speed",
            unique_suffix="effect_speed",
            icon="mdi:speedometer",
            minimum=1,
            maximum=100,
        )


class CozyLifeMicSensitivityNumber(CozyLifeLightNumberBase):
    """Microphone sensitivity for music modes (1-10)."""

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=MIC_SENSITIVITY,
            name="Microphone sensitivity",
            unique_suffix="mic_sensitivity",
            icon="mdi:microphone",
            minimum=1,
            maximum=10,
        )
