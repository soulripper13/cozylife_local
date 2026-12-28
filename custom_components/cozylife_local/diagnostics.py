"""Diagnostics for CozyLife Local."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .background_discovery import DATA_DISCOVERY_SERVICE
from .const import DATA_SETUP_FAILURES, DISCOVERY_CONTROLLER_ENTRY_TYPE, DOMAIN

_TO_REDACT = {"ip_address", "device_id"}


def _redact_entry(data: dict[str, Any]) -> dict[str, Any]:
    """Keep diagnostics useful without exposing local identity data."""
    return {
        key: "**REDACTED**" if key in _TO_REDACT else value
        for key, value in data.items()
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return redacted configuration plus the current local transport state."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    device = getattr(coordinator, "device", None)
    discovery = hass.data.get(DOMAIN, {}).get(DATA_DISCOVERY_SERVICE)
    failure = hass.data.get(DOMAIN, {}).get(DATA_SETUP_FAILURES, {}).get(entry.entry_id)
    is_controller = entry.data.get("entry_type") == DISCOVERY_CONTROLLER_ENTRY_TYPE
    if is_controller:
        transport = None
        source = "discovery_controller"
    elif device is not None:
        transport = device.get_transport_diagnostics()
        source = "active_device"
    elif failure and failure.get("transport") is not None:
        transport = dict(failure["transport"])
        source = "last_failed_setup"
    else:
        transport = {
            "connected": False,
            "last_frame_received_at": None,
            "last_error": None,
        }
        source = "not_loaded"
    state = getattr(entry, "state", None)
    return {
        "entry": _redact_entry(dict(entry.data)),
        "setup_state": getattr(state, "value", state),
        "coordinator_available": coordinator is not None,
        "device_transport_expected": not is_controller,
        "transport_source": source,
        "setup_failure": (
            {key: value for key, value in failure.items() if key != "transport"}
            if failure else None
        ),
        "discovery": (
            discovery.get_diagnostic_data(
                getattr(device, "ip_address", None) or entry.data.get("ip_address"),
                device_id=getattr(device, "device_id", None) or entry.data.get("device_id"),
            )
            if discovery is not None else None
        ),
        "transport": transport,
    }
