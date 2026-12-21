import logging

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    LIGHT_POWER_ON_STATE,
    MUSIC_EFFECT,
    PLUG_LED_STATUS,
    PLUG_POWER_ON_STATE,
    RGB_ORDER,
    SWITCH,
    WORK_MODE,
)
from .coordinator import CozyLifeCoordinator
from .light_profiles import LightProfile
from .switch_options import supported_dpids

_LOGGER = logging.getLogger(__name__)

POWER_ON_STATE_OPTIONS = {
    "Off": 0,
    "On": 1,
    "Previous state": 2,
}
POWER_ON_STATE_VALUES = {
    value: option for option, value in POWER_ON_STATE_OPTIONS.items()
}
LED_STATUS_OPTIONS = {
    "Off": 0,
    "State": 1,
    "Locator": 2,
}
LED_STATUS_VALUES = {
    value: option for option, value in LED_STATUS_OPTIONS.items()
}
AI_EXPRESSION_OPTIONS = {
    "Happy": 1,
    "Sad": 2,
    "Disappointed": 3,
    "Angry": 4,
    "Surprised": 5,
}
AI_EXPRESSION_VALUES = {
    value: option for option, value in AI_EXPRESSION_OPTIONS.items()
}
# Floor panels remap the middle two music indices.
MUSIC_EFFECT_OPTIONS = {"Classic": 0, "Soft": 1, "Dynamic": 2, "Disco": 3}
FLOOR_MUSIC_OPTIONS = {"Classic": 0, "Soft": 4, "Dynamic": 5, "Disco": 3}
# Light DPID 44 semantics differ from the plug DPID 18 mapping above:
# 0 = always on, 1 = keep last state, 2 = always off.
LIGHT_POWER_ON_OPTIONS = {
    "Always on": 0,
    "Previous state": 1,
    "Always off": 2,
}
LIGHT_POWER_ON_VALUES = {
    value: option for option, value in LIGHT_POWER_ON_OPTIONS.items()
}
RGB_ORDER_OPTIONS = {
    "GRB": 0,
    "RGB": 1,
    "GBR": 2,
    "RBG": 3,
    "BRG": 4,
    "BGR": 5,
}
RGB_ORDER_VALUES = {value: option for option, value in RGB_ORDER_OPTIONS.items()}


def _option_from_report(raw: object, options: dict[int, str]) -> str | None:
    """Decode an exact numeric option from a device report."""
    if isinstance(raw, str):
        try:
            raw = int(raw)
        except ValueError:
            return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return options.get(raw)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities,
):
    """Set up CozyLife select platform."""
    coordinator: CozyLifeCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    if not coordinator.device.dpid:
        _LOGGER.debug(
            "Device has no supported select DPIDs, skipping select setup.",
        )
        return

    entities = []
    if coordinator.classification.supports_switch_entities:
        dpids = supported_dpids(coordinator)
        if PLUG_POWER_ON_STATE in dpids:
            entities.append(CozyLifePowerOnStateSelect(coordinator))
        if PLUG_LED_STATUS in dpids:
            entities.append(CozyLifeLedStatusSelect(coordinator))
    if (
        coordinator.classification.is_ai_expression_device
        and "211" in (coordinator.device.dpid or [])
    ):
        entities.append(CozyLifeAiExpressionSelect(coordinator))
    if coordinator.classification.is_light:
        dpids = set(coordinator.device.dpid or [])
        profile = LightProfile(coordinator.device)
        if profile.modes:
            entities.append(CozyLifeWorkModeSelect(coordinator))
        if profile.music:
            entities.append(CozyLifeMusicEffectSelect(coordinator))
        if LIGHT_POWER_ON_STATE in dpids:
            entities.append(CozyLifeLightPowerOnStateSelect(coordinator))
        if profile.rgb:
            entities.append(CozyLifeRgbOrderSelect(coordinator))
    if entities:
        async_add_entities(entities)
        return

    _LOGGER.debug(
        "Device has no supported select DPIDs, skipping select setup.",
    )


class CozyLifePowerOnStateSelect(
    CoordinatorEntity[CozyLifeCoordinator],
    SelectEntity,
):
    """Power-on restore behavior for the metering socket."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "Power-on state"
        self._attr_unique_id = f"{coordinator.device.device_id}_power_on_state"
        self._attr_options = list(POWER_ON_STATE_OPTIONS)

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info for the parent device."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.device.device_id)},
            name=self.coordinator.device.device_model_name,
            manufacturer="CozyLife",
            model=self.coordinator.device.pid,
        )

    @property
    def current_option(self) -> str | None:
        """Return the selected power-on state."""
        raw = self.coordinator.data.get(PLUG_POWER_ON_STATE)
        return _option_from_report(raw, POWER_ON_STATE_VALUES)

    async def async_select_option(self, option: str) -> None:
        """Set the power-on restore behavior."""
        value = POWER_ON_STATE_OPTIONS[option]
        if await self.coordinator.device.async_set_state({PLUG_POWER_ON_STATE: value}):
            self.coordinator.data[PLUG_POWER_ON_STATE] = value
            self.async_write_ha_state()
        else:
            _LOGGER.warning(
                "Failed to set CozyLife power-on state",
            )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()

class CozyLifeLedStatusSelect(
    CoordinatorEntity[CozyLifeCoordinator],
    SelectEntity,
):
    """Indicator LED behavior for the metering socket."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "LED status"
        self._attr_unique_id = f"{coordinator.device.device_id}_led_status"
        self._attr_options = list(LED_STATUS_OPTIONS)

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device info for the parent device."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.device.device_id)},
            name=self.coordinator.device.device_model_name,
            manufacturer="CozyLife",
            model=self.coordinator.device.pid,
        )

    @property
    def current_option(self) -> str | None:
        """Return the selected LED behavior."""
        raw = self.coordinator.data.get(PLUG_LED_STATUS)
        return _option_from_report(raw, LED_STATUS_VALUES)

    async def async_select_option(self, option: str) -> None:
        """Set the indicator LED behavior."""
        value = LED_STATUS_OPTIONS[option]
        if await self.coordinator.device.async_set_state({PLUG_LED_STATUS: value}):
            self.coordinator.data[PLUG_LED_STATUS] = value
            self.async_write_ha_state()
        else:
            _LOGGER.warning(
                "Failed to set CozyLife LED status",
            )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()


class CozyLifeAiExpressionSelect(
    CoordinatorEntity[CozyLifeCoordinator],
    SelectEntity,
):
    """Expression selector for the panel-verified CozyLife S3 profile."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "Expression"
        self._attr_unique_id = f"{coordinator.device.device_id}_expression"
        self._attr_options = list(AI_EXPRESSION_OPTIONS)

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
    def current_option(self) -> str | None:
        """Return the current expression from the coordinator's DPID state."""
        raw = self.coordinator.data.get("211")
        return _option_from_report(raw, AI_EXPRESSION_VALUES)

    async def async_select_option(self, option: str) -> None:
        """Set the local expression through the verified panel DPID."""
        value = AI_EXPRESSION_OPTIONS[option]
        if await self.coordinator.device.async_set_state({"211": value}):
            self.coordinator.data["211"] = value
            self.async_write_ha_state()
        else:
            _LOGGER.warning("Failed to set CozyLife expression")

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()


class CozyLifeLightSelectBase(
    CoordinatorEntity[CozyLifeCoordinator],
    SelectEntity,
):
    """Enum DPID selector for CozyLife lights."""

    _attr_has_entity_name = True

    _dpid: str
    _options_map: dict[str, int]
    _values_map: dict[int, str]
    _also_turn_on: bool = False

    def __init__(
        self,
        coordinator: CozyLifeCoordinator,
        *,
        dpid: str,
        name: str,
        unique_suffix: str,
        options: dict[str, int],
        icon: str,
        config: bool = False,
    ) -> None:
        super().__init__(coordinator)
        self._dpid = dpid
        self._options_map = options
        self._values_map = {value: option for option, value in options.items()}
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{coordinator.device.device_id}_{unique_suffix}"
        self._attr_options = list(options)
        if config:
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.device.device_id)},
            name=self.coordinator.device.device_model_name,
            manufacturer="CozyLife",
            model=self.coordinator.device.pid,
        )

    @property
    def current_option(self) -> str | None:
        return _option_from_report(
            self.coordinator.data.get(self._dpid), self._values_map
        )

    async def async_select_option(self, option: str) -> None:
        value = self._options_map[option]
        payload = {self._dpid: value}
        if self._dpid == MUSIC_EFFECT:
            payload[WORK_MODE] = 2
            if LightProfile(self.coordinator.device).indexes:
                payload[SWITCH] = 1
        elif self._dpid == RGB_ORDER and not LightProfile(self.coordinator.device).indexes:
            payload.update({WORK_MODE: 0, SWITCH: 1})
        if self._also_turn_on:
            payload[SWITCH] = 1
        if await self.coordinator.device.async_set_state(payload):
            self.coordinator.data.update(payload)
            self.coordinator.async_update_listeners()
        else:
            _LOGGER.warning("Failed to set CozyLife DPID %s", self._dpid)

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


class CozyLifeWorkModeSelect(CozyLifeLightSelectBase):
    """DPID 2 work mode: static, scene, music or DIY."""

    _also_turn_on = True

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=WORK_MODE,
            name="Work mode",
            unique_suffix="work_mode",
            options=LightProfile(coordinator.device).modes,
            icon="mdi:palette",
        )


class CozyLifeMusicEffectSelect(CozyLifeLightSelectBase):
    """DPID 15 music effect index."""

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=MUSIC_EFFECT,
            name="Music effect",
            unique_suffix="music_effect",
            options=FLOOR_MUSIC_OPTIONS if LightProfile(coordinator.device).floor else MUSIC_EFFECT_OPTIONS,
            icon="mdi:music",
        )


class CozyLifeLightPowerOnStateSelect(CozyLifeLightSelectBase):
    """DPID 44 behaviour when mains power returns."""

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=LIGHT_POWER_ON_STATE,
            name="Power-on state",
            unique_suffix="light_power_on_state",
            options=LIGHT_POWER_ON_OPTIONS,
            icon="mdi:power-plug",
            config=True,
        )


class CozyLifeRgbOrderSelect(CozyLifeLightSelectBase):
    """DPID 11 RGB pin order; only change if colours come out swapped."""

    def __init__(self, coordinator: CozyLifeCoordinator) -> None:
        super().__init__(
            coordinator,
            dpid=RGB_ORDER,
            name="RGB order",
            unique_suffix="rgb_order",
            options=RGB_ORDER_OPTIONS,
            icon="mdi:swap-horizontal",
            config=True,
        )
