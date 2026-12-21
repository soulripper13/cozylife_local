"""Custom services for CozyLife Local.

``cozylife_local.set_scene`` plays a free-form native scene (DPID 7) on a
light entity: a rhythm plus 1-7 hex colours. Palettes of 4-6 colours are
padded to 7, the only counts the device accepts besides 1, 2 and 3
(verified on pid d50v0i).
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .effects import RHYTHMS, build_scene
from .light_profiles import LightProfile

SERVICE_SET_SCENE = "set_scene"

_RHYTHM_BY_NAME = {name.lower(): index for index, name in enumerate(RHYTHMS)}

SET_SCENE_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): vol.Any(str, [str]),
        vol.Required("rhythm"): vol.In(
            [name.lower() for name in RHYTHMS] + list(range(4))
        ),
        vol.Required("colors"): vol.All(
            [vol.Match(r"^#?[0-9a-fA-F]{6}$")], vol.Length(min=1, max=7)
        ),
        vol.Optional("speed"): vol.All(vol.Coerce(int), vol.Range(min=10, max=1000)),
    }
)


def _coordinators_for_entities(hass: HomeAssistant, entity_ids: list[str], speed):
    registry = er.async_get(hass)
    coordinators = []
    if not entity_ids:
        raise HomeAssistantError("Select at least one light")
    for entity_id in dict.fromkeys(entity_ids):
        entry = registry.async_get(entity_id)
        if (
            not entity_id.startswith("light.")
            or entry is None
            or entry.platform != DOMAIN
        ):
            raise HomeAssistantError(f"{entity_id} is not a CozyLife Local entity")
        coordinator = hass.data.get(DOMAIN, {}).get(entry.config_entry_id)
        if coordinator is None or not hasattr(coordinator, "device"):
            raise HomeAssistantError(f"{entity_id} is not loaded")
        if (
            not coordinator.classification.is_light
            or entry.disabled_by is not None
            or coordinator.data is None
        ):
            raise HomeAssistantError(f"{entity_id} is not an enabled light")
        profile = LightProfile(coordinator.device)
        if not profile.palette or (speed is not None and not profile.speed):
            raise HomeAssistantError(f"{entity_id} does not support this scene request")
        coordinators.append((coordinator, profile))
    return coordinators


async def _async_set_scene(hass: HomeAssistant, call: ServiceCall) -> None:
    entity_ids = call.data["entity_id"]
    if isinstance(entity_ids, str):
        entity_ids = [entity_ids]
    rhythm = call.data["rhythm"]
    if isinstance(rhythm, str):
        rhythm = _RHYTHM_BY_NAME[rhythm.lower()]
    try:
        scene = build_scene(rhythm, call.data["colors"])
    except ValueError as err:
        raise HomeAssistantError(str(err)) from err

    speed = call.data.get("speed")
    for coordinator, profile in _coordinators_for_entities(hass, entity_ids, speed):
        payload = profile.scene(scene, coordinator.data or {}, speed)
        if not await coordinator.device.async_set_state(payload):
            raise HomeAssistantError("Failed to send CozyLife scene")
        coordinator.data.update(payload)
        coordinator.async_update_listeners()


def async_register_services(hass: HomeAssistant) -> None:
    """Register integration services once."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_SCENE):
        return

    async def _handle(call: ServiceCall) -> None:
        await _async_set_scene(hass, call)

    hass.services.async_register(
        DOMAIN, SERVICE_SET_SCENE, _handle, schema=SET_SCENE_SCHEMA
    )
