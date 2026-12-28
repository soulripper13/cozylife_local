"""The CozyLife (New) integration."""
import logging
import time

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .background_discovery import (
    DATA_DISCOVERY_LOCK,
    DATA_DISCOVERY_SERVICE,
    async_get_background_discovery,
)
from .const import (
    DISCOVERY_CONTROLLER_ENTRY_TYPE,
    DATA_SETUP_FAILURES,
    DOMAIN,
    PLATFORMS,
    SLEEPING_SENSOR_ID_PREFIX,
)
from .coordinator import CozyLifeCoordinator
from .cozylife_api import CozyLifeDevice
from .discovery import async_load_model_catalog

_LOGGER = logging.getLogger(__name__)
_DEBUG_ENTRY_IDS = "debug_entry_ids"
_OBSOLETE_SCHEDULE_UNIQUE_ID_SUFFIXES = frozenset(
    {
        "schedule_enabled",
        "light_schedule_enabled",
        "schedule_action",
        "light_schedule_action",
        "schedule_repeat",
        "light_schedule_repeat",
        "schedule_time",
        "light_schedule_time",
    }
)


def _remove_debug_entry(hass: HomeAssistant, entry_id: str) -> None:
    """Forget legacy debug bookkeeping without changing HA logger levels."""
    debug_entry_ids = hass.data.get(DOMAIN, {}).get(_DEBUG_ENTRY_IDS)
    if isinstance(debug_entry_ids, set):
        debug_entry_ids.discard(entry_id)


@callback
def _async_remove_obsolete_schedule_entities(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Remove the retired integration-owned scheduler entities on upgrade.

    These entities represented Home Assistant-side schedules and must disappear
    without writing DPID 3 or otherwise changing timers configured in the
    CozyLife app.
    """
    # Keep this import local so lightweight setup tests do not need to load the
    # full entity-registry implementation.
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    for entity_id, registry_entry in list(registry.entities.items()):
        if (
            registry_entry.config_entry_id == entry.entry_id
            and registry_entry.platform == DOMAIN
            and any(
                registry_entry.unique_id.endswith(f"_{suffix}")
                for suffix in _OBSOLETE_SCHEDULE_UNIQUE_ID_SUFFIXES
            )
        ):
            registry.async_remove(entity_id)


async def _async_ensure_discovery_controller(hass: HomeAssistant) -> None:
    """Add the shared discovery controller when upgrading device-only setups.

    Older releases stored one config entry per device. A user who already has
    one of those entries has already elected to use CozyLife Local, so a
    version upgrade must not make them manually add a second, empty entry just
    to enable the new integration-wide discovery service.
    """
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries or any(
        entry.data.get("entry_type") == DISCOVERY_CONTROLLER_ENTRY_TYPE
        for entry in entries
    ):
        return

    try:
        await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_IMPORT},
            data={"entry_type": DISCOVERY_CONTROLLER_ENTRY_TYPE},
        )
    except Exception:  # pragma: no cover - Home Assistant owns flow errors.
        _LOGGER.exception("Unable to create the CozyLife discovery controller")



@callback
def _async_schedule_discovery_controller(hass: HomeAssistant) -> None:
    """Create the upgrade controller only after Core startup completes."""
    if hass.state is CoreState.running:
        hass.async_create_task(_async_ensure_discovery_controller(hass))
        return


    @callback
    def _async_start_controller_migration(_event) -> None:
        hass.async_create_task(_async_ensure_discovery_controller(hass))

    hass.bus.async_listen_once(
        EVENT_HOMEASSISTANT_STARTED, _async_start_controller_migration
    )


async def async_setup(hass: HomeAssistant, _config: dict) -> bool:
    """Set up the integration-wide UDP listener lifecycle."""

    hass.data.setdefault(DOMAIN, {})
    # Local import keeps lightweight setup tests from loading service deps.
    from .services import async_register_services

    async_register_services(hass)
    _async_schedule_discovery_controller(hass)
    return True


async def _async_release_discovery(hass: HomeAssistant, entry_id: str) -> None:
    """Release the last owner's listener under the same lock as startup."""
    data = hass.data[DOMAIN]
    owners = data["discovery_owners"]
    owners.discard(entry_id)
    if owners or DATA_DISCOVERY_LOCK not in data:
        return
    async with data[DATA_DISCOVERY_LOCK]:
        if not owners:
            service = data.pop(DATA_DISCOVERY_SERVICE, None)
            if service is not None:
                await service.async_stop()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Count entries still setting up as owners, including the controller."""
    owners = hass.data.setdefault(DOMAIN, {}).setdefault("discovery_owners", set())
    owners.add(entry.entry_id)
    loaded = False
    try:
        loaded = await _async_load_entry(hass, entry)
        return loaded
    finally:
        if not loaded:
            await _async_release_discovery(hass, entry.entry_id)


async def _async_load_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # Home Assistant calls async_setup before config entries, but retain this
    # harmless guard for direct setup/reload paths and isolated test harnesses.
    hass.data.setdefault(DOMAIN, {})
    discovery = hass.data[DOMAIN].get(DATA_DISCOVERY_SERVICE)
    if discovery is None or not discovery.is_running:
        try:
            discovery = await async_get_background_discovery(hass)
        except OSError as err:
            _LOGGER.warning("Unable to start shared CozyLife UDP discovery: %s", err)
            discovery = None

    # This controller entry is created by the no-fields config flow. It keeps
    # the integration loaded (and therefore its shared discovery listener)
    # across restarts, but owns no device platforms itself.
    if entry.data.get("entry_type") == DISCOVERY_CONTROLLER_ENTRY_TYPE:
        _register_legacy_options_listener(entry)
        return True

    device = None
    try:
        await async_load_model_catalog(hass)
        device = CozyLifeDevice(entry.data["ip_address"])
        loaded = await _async_setup_device_entry(hass, entry, device, discovery)
        if loaded:
            hass.data[DOMAIN].get(DATA_SETUP_FAILURES, {}).pop(entry.entry_id, None)
            _register_legacy_options_listener(entry)
        return loaded
    except BaseException as err:
        if isinstance(err, Exception):
            snapshot = device.get_transport_diagnostics() if device is not None else None
            if snapshot is not None:
                snapshot["connected"] = False
            hass.data[DOMAIN].setdefault(DATA_SETUP_FAILURES, {})[entry.entry_id] = {
                "failed_at": time.time(),
                "error_type": type(err).__name__,
                "transport": snapshot,
            }
        coordinator = hass.data[DOMAIN].pop(entry.entry_id, None)
        if discovery is not None and device is not None:
            if device.device_id:
                discovery.unregister_device(device.device_id, entry.entry_id)
            discovery.unregister_address(entry.data.get("ip_address", ""))
        if coordinator is not None:
            await coordinator.async_close()
        elif device is not None:
            await device.async_close()
        _remove_debug_entry(hass, entry.entry_id)
        raise


def _register_legacy_options_listener(entry: ConfigEntry) -> None:
    """Reload on option edits on Home Assistant versions before native reload."""
    if hasattr(config_entries, "OptionsFlowWithReload"):
        return

    previous_options = dict(entry.options)

    async def reload_if_options_changed(hass: HomeAssistant, updated: ConfigEntry) -> None:
        nonlocal previous_options
        if updated.options != previous_options:
            previous_options = dict(updated.options)
            await hass.config_entries.async_reload(updated.entry_id)

    entry.async_on_unload(entry.add_update_listener(reload_if_options_changed))


async def _async_setup_device_entry(hass, entry, device, discovery) -> bool:
    """Set up device resources under the caller's failure-cleanup boundary."""
    ip_address = entry.data["ip_address"]

    # Restore only facts previously obtained for this config entry. This lets a
    # sleeping device start without a synchronous reply, without turning the
    # catalog's possible DPID set into claimed device state.
    cached_did = entry.data.get("device_id")
    cached_pid = entry.data.get("pid")
    cached_dtp = entry.data.get("device_type_code")
    cached_dpids = entry.data.get("dpids")

    if cached_did and cached_pid and cached_dtp and cached_dpids:
        device.restore_from_cache(
            cached_did,
            cached_pid,
            cached_dtp,
            [str(dpid) for dpid in cached_dpids],
        )
        _LOGGER.debug("Restored device info from cache.")
    else:
        # No cache — must contact device (first-time setup)
        if not await device.async_update_device_info():
            # Returning False is a terminal setup failure: no coordinator or
            # discovery callback exists to recover when the network returns.
            # The outer setup boundary releases resources before HA retries.
            raise ConfigEntryNotReady("Unable to read CozyLife device information")
        # Save discovered info into config entry for future restarts
        hass.config_entries.async_update_entry(entry, data={
            **entry.data,
            "device_id": device.device_id,
            "pid": device.pid,
            "device_type_code": device.device_type_code,
            "dpids": device.dpid,
        })

    # Create a coordinator for this device
    coordinator = CozyLifeCoordinator(hass, device, entry)
    if (
        getattr(getattr(coordinator, "classification", None), "is_known_motor", False)
        and not coordinator.classification.is_fan
    ):
        # Keep saved entries and registry IDs available for a future verified
        # motor implementation, without continuing the incorrect fan controls.
        _LOGGER.warning(
            "CozyLife motor PID %s has no verified fan controls; "
            "the saved entry is retained without a fan entity",
            device.pid,
        )
    hass.data[DOMAIN][entry.entry_id] = coordinator
    if discovery is not None or coordinator.is_sensor:
        # Initialize before registration can route a cached announcement.
        # Publishing an empty update would mark the device healthy.
        coordinator.data = {}
        coordinator.last_update_success = False
    if discovery is not None and not coordinator.is_sensor:
        # Establish ownership before cached UDP callbacks can run eagerly.
        await coordinator.async_start_discovery()
    if discovery is not None and device.device_id:
        discovery.register_device(
            device.device_id,
            entry.entry_id,
            coordinator.async_handle_discovered_address,
        )
        if coordinator.is_sensor and device.device_id.startswith(SLEEPING_SENSOR_ID_PREFIX):
            # Manual sleeping-sensor setup begins with an entry-local ID. A
            # UDP reply can still prove this configured address is reachable;
            # use it to request status, while TCP remains responsible for
            # promoting the real device ID.
            discovery.register_address(
                ip_address,
                coordinator.async_handle_discovered_address,
            )
    if discovery is None and not coordinator.is_sensor:
        # Preserve a usable manual path if Home Assistant could not create the
        # UDP listener at all.
        await coordinator.async_config_entry_first_refresh()
    elif coordinator.is_sensor:
        # This only starts an owned background task; no TCP wait blocks setup.
        await coordinator.async_start_discovery()

    hass.data[DOMAIN][entry.entry_id] = coordinator
    _async_remove_obsolete_schedule_entities(hass, entry)

    # Set up platforms (light, switch, sensor, etc.)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if entry.data.get("entry_type") == DISCOVERY_CONTROLLER_ENTRY_TYPE:
        _remove_debug_entry(hass, entry.entry_id)
        await _async_release_discovery(hass, entry.entry_id)
        return True

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        service = hass.data[DOMAIN].get(DATA_DISCOVERY_SERVICE)
        if service is not None and coordinator.device.device_id:
            service.unregister_device(coordinator.device.device_id, entry.entry_id)
            service.unregister_address(entry.data.get("ip_address", ""))
        await coordinator.async_close()
        _remove_debug_entry(hass, entry.entry_id)
        await _async_release_discovery(hass, entry.entry_id)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Discard safe setup evidence when its config entry is removed."""
    hass.data.get(DOMAIN, {}).get(DATA_SETUP_FAILURES, {}).pop(entry.entry_id, None)
