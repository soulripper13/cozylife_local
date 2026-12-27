"""Device discovery and classification helpers for CozyLife Local."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

from .const import (
    BRIGHT,
    HUE,
    IR_REMOTE_PID,
    KNOWN_SENSOR_PIDS,
    LIGHT_TYPE_CODE,
    PLUG_ADDED_ENERGY,
    PLUG_CURRENT,
    PLUG_ENERGY,
    PLUG_POWER,
    PLUG_VOLTAGE,
    RGB_LIGHT_TYPE_CODE,
    SAT,
    SENSOR_BATTERY,
    SENSOR_HUMIDITY,
    SENSOR_TEMPERATURE,
    SENSOR_TYPE_CODE,
    SWITCH,
    SWITCH_TYPE_CODE,
    TEMP,
)

_LOGGER = logging.getLogger(__name__)

_MODEL_PATH = Path(__file__).with_name("model.json")
_METERING_DPIDS = {
    PLUG_ADDED_ENERGY,
    PLUG_ENERGY,
    PLUG_CURRENT,
    PLUG_POWER,
    PLUG_VOLTAGE,
}
# These two Wi-Fi AI-lamp PIDs use the recovered CozyLife panel
# ``2026090516290000``. The catalog's generic AI DPID list is not the panel's
# local control schema; the panel explicitly queries DPID 1 (power) and DPID
# 4 (brightness) and sends those same IDs over the local bridge.
_PANEL_LIGHT_DPIDS = {
    "HFyhNc": frozenset({SWITCH, BRIGHT}),
    "fBhCXl": frozenset({SWITCH, BRIGHT}),
}
# The downloaded S3 panel maps its five app-visible expressions to DPID 211.
# The generic category-22 catalog lists only its shared AI service DPIDs, so
# retain this panel-specific local control separately from those services.
_PANEL_AI_EXPRESSION_DPIDS = {"Eklp7l": frozenset({"211"})}
# Verified Wi-Fi fan models. Motor category alone also includes curtains.
LOCAL_FAN_PIDS = frozenset({"Sbvq82", "tG3wzK", "blEGaW", "tJzvPV"})
_SWITCH_GANG_DPIDS = ("2", "4", "6", "8", "10", "12", "14", "16")
_NAMED_GANG_COUNTS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
}

# APK catalogue PIDs whose entities are implemented by binary_sensor.py.
# Keep this with the catalogue classification rather than making config flow
# depend on a platform module.
LOCAL_BINARY_SENSOR_PIDS = frozenset(
    {
        # ``o64g7o`` is named "ZigBee gate magnet", but its APK catalogue
        # transport flag is Wi-Fi (``02``) and it shares the local DPID-7/9
        # contact profile with these door magnets.
        "kOTYxo", "o64g7o", "0iDvw9", "mBRflp", "GnOqhr", "t7x7Uz",
        # contact
        "y9DaDw",  # water leak
    }
)


@dataclass(frozen=True)
class ModelInfo:
    """Known model metadata from the bundled CozyLife catalog."""

    product_id: str
    type_code: str
    network_type: str
    type_name: str
    model_name: str | None
    dpids: frozenset[str]
    panels: frozenset[str] = frozenset()


@dataclass(frozen=True)
class DeviceClassification:
    """Normalized device classification used by all platforms."""

    pid: str | None
    device_type_code: str | None
    effective_type_code: str | None
    source: str
    is_local_transport: bool
    is_environment_sensor: bool
    is_sensor_category: bool
    is_light: bool
    is_switch: bool
    is_outlet: bool
    is_generic_power_device: bool
    is_known_motor: bool
    is_fan: bool
    is_energy_storage: bool
    is_multi_sensor: bool
    is_gateway: bool
    is_video_intercom: bool
    is_speaker: bool
    is_ai_expression_device: bool
    supports_switch_entities: bool
    supports_plug_metering: bool
    switch_entity_count: int
    model_name: str | None = None


@lru_cache(maxsize=1)
def _load_model_catalog() -> dict[str, ModelInfo]:
    """Load bundled CozyLife model metadata keyed by product id."""
    try:
        with _MODEL_PATH.open(encoding="utf-8") as model_file:
            data: dict[str, Any] = json.load(model_file)
    except (OSError, json.JSONDecodeError) as err:
        _LOGGER.warning("Failed to load CozyLife model catalog: %s", err)
        return {}

    catalog: dict[str, ModelInfo] = {}
    for category in data.get("info", {}).get("list", []):
        type_code = str(category.get("device_type_code") or category.get("c") or "")
        type_name = str(
            category.get("device_type_name_en")
            or category.get("device_type_name")
            or category.get("n")
            or ""
        )
        for model in category.get("device_model") or category.get("m") or []:
            product_id = model.get("device_product_id") or model.get("pid")
            if not product_id:
                continue

            catalog_dpids = frozenset(str(dpid) for dpid in model.get("dpid", []))
            catalog[str(product_id)] = ModelInfo(
                product_id=str(product_id),
                type_code=type_code,
                network_type=str(model.get("net") or ""),
                type_name=type_name,
                model_name=(
                    model.get("device_model_name_en")
                    or model.get("device_model_name")
                    or model.get("n")
                ),
                panels=frozenset(
                    item["url"] for item in model.get("mp") or []
                    if isinstance(item, dict) and item.get("url")
                ),
                dpids=(
                    catalog_dpids
                    | _PANEL_LIGHT_DPIDS.get(str(product_id), frozenset())
                    | _PANEL_AI_EXPRESSION_DPIDS.get(str(product_id), frozenset())
                ),
            )

    return catalog


async def async_load_model_catalog(hass: HomeAssistant) -> None:
    """Load bundled model metadata outside the event loop."""
    await hass.async_add_executor_job(_load_model_catalog)


def get_model_info(pid: str | None) -> ModelInfo | None:
    """Return bundled model metadata for a product id if known."""
    if not pid:
        return None
    return _load_model_catalog().get(pid)


def get_wifi_environment_sensor_models() -> tuple[ModelInfo, ...]:
    """Return APK-catalogued Wi-Fi temperature/humidity sensor profiles."""
    required = {SENSOR_HUMIDITY, SENSOR_TEMPERATURE, SENSOR_BATTERY}
    return tuple(
        sorted(
            (
                model
                for model in _load_model_catalog().values()
                if model.network_type == "02" and required <= model.dpids
            ),
            key=lambda model: (model.model_name or "", model.product_id),
        )
    )


def _count_from_model_name(name: str | None) -> int | None:
    if not name:
        return None

    lower_name = name.lower()
    numeric_match = re.search(r"\b([1-8])[- ]?(?:gang|way)\b", lower_name)
    if numeric_match:
        return int(numeric_match.group(1))

    for word, count in _NAMED_GANG_COUNTS.items():
        if re.search(rf"\b{word}[- ]?(?:gang|way)\b", lower_name):
            return count
        if f"{word}路" in name:
            return count

    return None


def detect_switch_entity_count(
    dpids: list[str] | tuple[str, ...] | set[str] | frozenset[str] | None,
    model_name: str | None = None,
) -> int:
    """Return the number of controllable switch bits exposed by DPID 1."""
    dpid_set = {str(dpid) for dpid in (dpids or [])}
    if SWITCH not in dpid_set:
        return 0

    count = 0
    for dpid in _SWITCH_GANG_DPIDS:
        if dpid not in dpid_set:
            break
        count += 1

    if count:
        return count

    return _count_from_model_name(model_name) or 1


def classify_device(
    pid: str | None,
    device_type_code: str | None,
    dpids: list[str] | tuple[str, ...] | set[str] | None,
) -> DeviceClassification:
    """Classify a CozyLife device once so platforms do not disagree."""
    dpid_set = {str(dpid) for dpid in (dpids or [])}
    # Generic category-22 catalog DPID lists omit the controls recovered from
    # the corresponding downloadable panel.  Keep those narrow, panel-backed
    # overrides available even when the caller only has an announcement list.
    dpid_set |= _PANEL_LIGHT_DPIDS.get(pid or "", frozenset())
    dpid_set |= _PANEL_AI_EXPRESSION_DPIDS.get(pid or "", frozenset())
    model_info = get_model_info(pid)
    model_name = model_info.model_name if model_info else None

    # The bundled APK catalog explicitly identifies ``01`` sensor products as
    # Bluetooth and ``04`` products as Zigbee.  Neither can use this local
    # TCP/UDP transport.  Keep unknown catalog values eligible so a catalog
    # metadata gap cannot make an already-working local device disappear.
    is_local_transport = (
        model_info is None or model_info.network_type not in {"01", "04"}
    )

    # Sensor category ``03`` contains Wi-Fi, Bluetooth, and Zigbee products.
    # The APK catalog identifies the Wi-Fi family as network type ``02``.
    # Require that sensor category as well as its complete
    # temperature/humidity/battery profile: electrical products can reuse
    # these DPIDs and must remain relay devices. Retain the known PID as an
    # offline-catalog fallback.
    is_environment_sensor = (
        is_local_transport
        and (
            pid in KNOWN_SENSOR_PIDS
            or (
                model_info is not None
                and model_info.type_code == SENSOR_TYPE_CODE
                and model_info.network_type == "02"
                and {SENSOR_HUMIDITY, SENSOR_TEMPERATURE, SENSOR_BATTERY}
                <= dpid_set
            )
        )
    )

    if model_info:
        effective_type_code = model_info.type_code
        source = "catalog"
    else:
        effective_type_code = device_type_code
        source = "device"

    is_known_motor = bool(model_info and model_info.type_name.lower() == "motor")
    is_sensor_category = bool(model_info and model_info.type_name.lower() == "sensor")
    # Every APK-catalogued Wi-Fi home appliance exposes DPID 1 as the vendor
    # ``switch_power`` control.  Keep this distinct from electrical outlets:
    # Home Assistant should show a generic switch rather than falsely calling
    # a heater, humidifier, kettle, disposer, or doorbell an outlet.
    is_generic_power_device = bool(
        model_info
        and model_info.network_type == "02"
        and model_info.type_code == "05"
        and SWITCH in dpid_set
    )
    has_light_capability = (
        TEMP in dpid_set
        or BRIGHT in dpid_set
        or (HUE in dpid_set and SAT in dpid_set)
    )

    # Legacy compatibility: some existing RGB lights report type 02. Only use
    # that fallback when the device also exposes light capability DPIDs.
    is_light = (
        is_local_transport
        and pid != IR_REMOTE_PID
        and not is_environment_sensor
        and SWITCH in dpid_set
        and (
            effective_type_code == LIGHT_TYPE_CODE
            or pid in _PANEL_LIGHT_DPIDS
            or (
                not model_info
                and device_type_code == RGB_LIGHT_TYPE_CODE
                and has_light_capability
            )
        )
    )

    is_switch = (
        is_local_transport
        and not is_environment_sensor
        and effective_type_code == SWITCH_TYPE_CODE
    )

    supports_switch_entities = (
        not is_environment_sensor
        and SWITCH in dpid_set
        and not is_known_motor
        and not (is_light and has_light_capability)
        and (is_switch or is_generic_power_device)
    )
    # The APK catalogue identifies these as Wi-Fi motors and the vendor DPID
    # table defines their relay, speed, and wind-mode controls.  They need the
    # native fan platform rather than being mistaken for a multi-gang relay.
    is_fan = (
        is_local_transport
        and is_known_motor
        and pid in LOCAL_FAN_PIDS
        and SWITCH in dpid_set
    )
    is_energy_storage = bool(
        model_info
        and model_info.network_type == "02"
        and model_info.type_code == "06"
        and bool({"3", "4"} & dpid_set)
    )
    is_multi_sensor = bool(
        model_info
        and model_info.network_type == "02"
        and model_info.type_code == SENSOR_TYPE_CODE
        and {"4", "6", "7", "8"} <= dpid_set
    )
    is_gateway = bool(
        model_info
        and model_info.network_type == "02"
        and model_info.type_code == "08"
        and "2" in dpid_set
    )
    normalized_name = (model_name or "").lower()
    # Metering alone does not distinguish a wall switch from a socket.
    is_outlet = bool(
        supports_switch_entities
        and is_switch
        and model_info
        and model_info.network_type == "02"
        and normalized_name in {
            "smart socket", "metering socket", "measuring the socket",
            "smart plug", "六路插板",
        }
    )
    has_video_state_profile = {"101", "102", "110", "112"} <= dpid_set
    is_video_intercom = bool(
        model_info
        and model_info.network_type == "02"
        and model_info.type_code == "11"
        and "101" in dpid_set
        and (
            "intercom" in normalized_name
            or "doorbell" in normalized_name
            or "门铃" in (model_name or "")
            or has_video_state_profile
        )
    )
    # The APK catalog contains two Wi-Fi X7 smart-speaker profiles. Their
    # downloaded CozyLife panel verifies the local power, playback, volume,
    # and source controls, so use the media-player platform rather than
    # treating them as generic switches or voice assistants.
    is_speaker = bool(
        model_info
        and model_info.network_type == "02"
        and model_info.type_code == "23"
        and SWITCH in dpid_set
    )
    is_ai_expression_device = bool(
        model_info
        and model_info.network_type == "02"
        and pid in _PANEL_AI_EXPRESSION_DPIDS
        and "211" in dpid_set
    )
    switch_entity_count = (
        detect_switch_entity_count(dpid_set, model_name)
        if supports_switch_entities
        else 0
    )
    supports_plug_metering = (
        is_switch
        and SWITCH in dpid_set
        and bool(_METERING_DPIDS & dpid_set)
    )

    return DeviceClassification(
        pid=pid,
        device_type_code=device_type_code,
        effective_type_code=effective_type_code,
        source=source,
        is_local_transport=is_local_transport,
        is_environment_sensor=is_environment_sensor,
        is_sensor_category=is_sensor_category,
        is_light=is_light,
        is_switch=is_switch,
        is_outlet=is_outlet,
        is_generic_power_device=is_generic_power_device,
        is_known_motor=is_known_motor,
        is_fan=is_fan,
        is_energy_storage=is_energy_storage,
        is_multi_sensor=is_multi_sensor,
        is_gateway=is_gateway,
        is_video_intercom=is_video_intercom,
        is_speaker=is_speaker,
        is_ai_expression_device=is_ai_expression_device,
        supports_switch_entities=supports_switch_entities,
        supports_plug_metering=supports_plug_metering,
        switch_entity_count=switch_entity_count,
        model_name=model_name,
    )


def supports_local_entities(
    pid: str | None, classification: DeviceClassification
) -> bool:
    """Return whether this APK-catalogued local model has implemented entities."""
    return bool(
        classification.is_environment_sensor
        or classification.is_light
        or classification.is_fan
        or classification.is_energy_storage
        or classification.is_multi_sensor
        or classification.is_gateway
        or classification.is_video_intercom
        or classification.is_speaker
        or classification.is_ai_expression_device
        or classification.supports_switch_entities
        or pid in LOCAL_BINARY_SENSOR_PIDS
    )
