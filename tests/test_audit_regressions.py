"""APK channel conventions, independent reports and native HA entity contracts."""

import ast
import asyncio
import enum
import logging
from math import isfinite
from types import SimpleNamespace
from typing import Optional
from unittest.mock import AsyncMock, Mock

import pytest

from test_dreamcolor import _entity, _light_module
from test_sensor_transport import COMPONENT_DIR, _load_coordinator


class CoordinatorEntityDouble:
    @classmethod
    def __class_getitem__(cls, _item):
        return cls

    def __init__(self, coordinator):
        self.coordinator = coordinator

    async def async_added_to_hass(self):
        pass

    def async_write_ha_state(self):
        pass


def sensor_classes():
    """Execute the actual restore and environmental entity implementations."""
    class SensorEntity:
        pass

    class RestoreSensor(SensorEntity):
        pass

    scope = dict(
        CoordinatorEntity=CoordinatorEntityDouble,
        SensorEntity=SensorEntity, RestoreSensor=RestoreSensor,
        CozyLifeCoordinator=object, ConfigEntry=object, Optional=Optional, DeviceInfo=dict,
        callback=lambda method: method, isfinite=isfinite, PERCENTAGE="%",
        SensorDeviceClass=SimpleNamespace(TEMPERATURE="temperature", HUMIDITY="humidity", BATTERY="battery"),
        SensorStateClass=SimpleNamespace(MEASUREMENT="measurement"),
        UnitOfTemperature=SimpleNamespace(CELSIUS="°C", FAHRENHEIT="°F", KELVIN="K"),
        EntityCategory=SimpleNamespace(DIAGNOSTIC="diagnostic"),
        STATE_UNAVAILABLE="unavailable", STATE_UNKNOWN="unknown",
        SENSOR_TEMPERATURE="8", SENSOR_HUMIDITY="4", SENSOR_BATTERY="9",
    )
    names = {
        "CozyLifeSensorBase", "CozyLifeTemperatureSensor",
        "CozyLifeHumiditySensor", "CozyLifeBatterySensor",
    }
    nodes = [node for node in ast.parse((COMPONENT_DIR / "sensor.py").read_text()).body
             if isinstance(node, ast.ClassDef) and node.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "sensor.py", "exec"), scope)
    return SimpleNamespace(**scope)


def fan_class():
    scope = dict(
        CoordinatorEntity=CoordinatorEntityDouble,
        FanEntity=type("FanEntity", (), {}), CozyLifeCoordinator=object,
        HomeAssistant=object, ConfigEntry=object, DeviceInfo=dict, DOMAIN="cozylife_local",
        callback=lambda method: method,
        FanEntityFeature=enum.IntFlag(
            "FanEntityFeature",
            {"SET_SPEED": 1, "PRESET_MODE": 2, "TURN_ON": 4, "TURN_OFF": 8},
        ),
    )
    tree = ast.parse((COMPONENT_DIR / "fan.py").read_text())
    nodes = [node for node in tree.body if not isinstance(node, (ast.Import, ast.ImportFrom))]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "fan.py", "exec"), scope)
    return SimpleNamespace(**scope)


@pytest.mark.parametrize("pid", ["P6CiQT", "0nd7WQ"])
def test_conventional_colour_white_commands_follow_apk_sentinels(pid):
    module = _light_module()
    light = _entity(module, {"1": 1, "2": 0, "3": 65535, "5": 120, "6": 1000}, pid=pid)
    assert light._profile.static_sentinels
    asyncio.run(light.async_turn_on(color_temp_kelvin=4250))
    light.coordinator.device.async_set_state.assert_awaited_once_with(
        {"1": 1, "2": 0, "3": 500, "5": 65535, "6": 65535}
    )
    assert light.color_mode == module.ColorMode.COLOR_TEMP
    assert light.hs_color is None
    light.coordinator.device.async_set_state.reset_mock()
    asyncio.run(light.async_turn_on(hs_color=(120, 100)))
    light.coordinator.device.async_set_state.assert_awaited_once_with(
        {"1": 1, "2": 0, "3": 65535, "5": 120, "6": 1000}
    )
    assert light.color_mode == module.ColorMode.HS


def test_partial_static_reports_supersede_cached_inactive_channels():
    module = _light_module()
    light = _entity(module, {"1": 1, "2": 0, "3": 65535, "5": 120, "6": 1000}, pid="P6CiQT")
    Coordinator = _load_coordinator()

    async def exercise():
        coordinator = object.__new__(Coordinator)
        coordinator._uses_sensor_polling = False
        coordinator._closed = False
        coordinator._powered_report_count = 0
        coordinator._powered_followup_sent = True
        coordinator.device = light.coordinator.device
        coordinator.data = light.coordinator.data
        from cozylife_local.discovery import classify_device
        coordinator.classification = classify_device("P6CiQT", "02", coordinator.device.dpid)
        light.coordinator = coordinator
        await coordinator._async_handle_device_message({"cmd": 10, "msg": {"data": {"3": 500}}})
        assert light.color_mode == module.ColorMode.COLOR_TEMP
        assert light.hs_color is None
        await coordinator._async_handle_device_message({"cmd": 10, "msg": {"data": {"5": 120}}})
        assert light.color_mode == module.ColorMode.COLOR_TEMP
        assert light.color_temp_kelvin == 4250
        await coordinator._async_handle_device_message({"cmd": 10, "msg": {"data": {"6": 1000}}})
        assert coordinator.data["3"] == 65535
        assert light.color_mode == module.ColorMode.HS
        # Brightness-only events do not change colour representation or scene.
        coordinator.data["2"] = 1
        await coordinator._async_handle_device_message({"cmd": 10, "msg": {"data": {"4": 500}}})
        assert coordinator.data["2"] == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("enabled", [False, True])
def test_battery_only_reports_do_not_publish_temperature_samples(enabled):
    Coordinator = _load_coordinator()
    entities = sensor_classes()

    async def exercise():
        c = object.__new__(Coordinator)
        c._uses_sensor_polling = True
        c._closed = False
        c.device = SimpleNamespace(pid="Z4tRml", device_id="test")
        c.data = {"8": 220, "4": 50, "9": 100}
        c.classification = SimpleNamespace(is_environment_sensor=True)
        c._entry = SimpleNamespace(data={}, options={"filter_outliers": enabled})
        temperature = entities.CozyLifeTemperatureSensor(c, c._entry)
        humidity = entities.CozyLifeHumiditySensor(c, c._entry)
        battery = entities.CozyLifeBatterySensor(c, c._entry)
        for entity in (temperature, humidity, battery):
            entity.async_write_ha_state = Mock()
        original = c.async_set_updated_data

        def publish(data):
            original(data)
            for entity in (temperature, humidity, battery):
                entity._handle_coordinator_update()

        c.async_set_updated_data = publish
        # Unsequenced or replayed measurements cannot advance the filter,
        # but independent valid battery telemetry must still be retained.
        for sequence, value in [(None, 900), ("repeat", 850), ("repeat", 800)]:
            await c._async_handle_device_message(
                {"cmd": 10, "sn": sequence, "msg": {"data": {"9": value}}}
            )
        assert battery.native_value == 80
        assert c.data["8"] == 220 and c.data["4"] == 50
        temperature.async_write_ha_state.assert_not_called()
        humidity.async_write_ha_state.assert_not_called()
        assert battery.async_write_ha_state.call_count == 3
        for bad in (True, "offline", -1, 1001, float("nan"), float("inf")):
            await c._async_handle_device_message({"cmd": 10, "msg": {"data": {"9": bad}}})
        assert c.data["9"] == 800
        # An actual temperature frame publishes temperature only.
        await c._async_handle_device_message(
            {"cmd": 10, "sn": "repeat", "msg": {"data": {"8": 221}}}
        )
        assert temperature.async_write_ha_state.call_count == 1
        humidity.async_write_ha_state.assert_not_called()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "native,legacy,unit,expected",
    [
        (None, "70", "°F", (70 - 32) * 5 / 9),
        (None, "-40", "°F", -40),
        (None, "0", "°C", 0),
        (None, "273.15", "K", 0),
        (None, "70", None, None),
        (None, "70", "invalid", None),
        (None, "unavailable", "°C", None),
        (None, "nan", "°C", None),
        (None, "inf", "°C", None),
        (None, "81", "°C", None),
        ((22.5, "°C"), "70", "°F", 22.5),
        ((70, "°F"), None, None, (70 - 32) * 5 / 9),
    ],
)
def test_restore_temperature_preserves_native_units(native, legacy, unit, expected):
    entities = sensor_classes()

    async def exercise():
        c = SimpleNamespace(data={}, device=SimpleNamespace(device_id="test"))
        entity = entities.CozyLifeTemperatureSensor(c, None)
        entity.async_get_last_sensor_data = AsyncMock(return_value=(
            SimpleNamespace(native_value=native[0], native_unit_of_measurement=native[1])
            if native is not None else None
        ))
        entity.async_get_last_state = AsyncMock(return_value=(
            SimpleNamespace(state=legacy, attributes={"unit_of_measurement": unit})
            if legacy is not None else None
        ))
        await entity.async_added_to_hass()
        assert entity.native_value == (pytest.approx(expected) if expected is not None else None)
        if native is not None:
            entity.async_get_last_state.assert_not_awaited()

    asyncio.run(exercise())


def test_legacy_battery_and_humidity_restore_keep_entity_ids():
    entities = sensor_classes()

    async def exercise(cls, raw, expected):
        c = SimpleNamespace(data={}, device=SimpleNamespace(device_id="old-device"))
        entity = cls(c, None)
        old_id = entity._attr_unique_id
        entity.async_get_last_sensor_data = AsyncMock(return_value=None)
        entity.async_get_last_state = AsyncMock(
            return_value=SimpleNamespace(state=raw, attributes={"unit_of_measurement": "%"})
        )
        await entity.async_added_to_hass()
        assert entity.native_value == expected
        assert entity._attr_unique_id == old_id

    asyncio.run(exercise(entities.CozyLifeHumiditySensor, "55", 55))
    asyncio.run(exercise(entities.CozyLifeBatterySensor, "80", 80))


@pytest.mark.parametrize("speed_dpid", ["4", "9"])
def test_fan_turn_on_applies_power_speed_and_preset(speed_dpid):
    module = fan_class()
    c = SimpleNamespace(data={"1": 0}, device=SimpleNamespace(
        device_id="fan", dpid=["1", speed_dpid, "11"],
        async_set_state=AsyncMock(return_value=True),
    ))
    fan = module.CozyLifeFan(c)
    features = module.FanEntityFeature
    assert fan._attr_supported_features & features.TURN_ON
    assert fan._attr_supported_features & features.TURN_OFF
    assert fan._attr_speed_count == (3 if speed_dpid == "9" else 100)
    asyncio.run(fan.async_turn_on(percentage=75, preset_mode="Sleep"))
    c.device.async_set_state.assert_awaited_once_with(
        {"1": 1, speed_dpid: 2 if speed_dpid == "9" else 75, "11": 2}
    )
    assert fan.is_on is True
    assert fan.preset_mode == "Sleep"
    c.device.async_set_state.reset_mock()
    asyncio.run(fan.async_set_percentage(25))
    c.device.async_set_state.assert_awaited_once_with(
        {"1": 1, speed_dpid: 0 if speed_dpid == "9" else 25, "11": 0}
    )
    assert fan.preset_mode is None
    asyncio.run(fan.async_turn_off())
    assert fan.is_on is False and fan.percentage == 0
    c.device.async_set_state.reset_mock()
    asyncio.run(fan.async_set_percentage(0))
    c.device.async_set_state.assert_awaited_once_with({"1": 0})


@pytest.mark.parametrize("raw", [True, {}, "offline", -1, 3, float("inf"), float("nan"), 1.5])
def test_three_speed_fan_rejects_invalid_speed_reports(raw):
    module = fan_class()
    c = SimpleNamespace(data={"1": 1, "9": raw}, device=SimpleNamespace(
        device_id="fan", dpid=["1", "9"], async_set_state=AsyncMock(return_value=True)))
    fan = module.CozyLifeFan(c)
    assert fan.percentage is None


def test_failed_fan_commands_do_not_invent_power_or_speed():
    module = fan_class()
    c = SimpleNamespace(data={"1": 0, "4": 10}, device=SimpleNamespace(
        device_id="fan", dpid=["1", "4"], async_set_state=AsyncMock(return_value=False)))
    fan = module.CozyLifeFan(c)
    asyncio.run(fan.async_set_percentage(75))
    assert c.data == {"1": 0, "4": 10}
    c.device.async_set_state.return_value = True
    asyncio.run(fan.async_set_percentage(75))
    assert c.data == {"1": 1, "4": 75}
    c.device.async_set_state.assert_awaited_with({"1": 1, "4": 75})


def test_only_verified_fan_profiles_are_offered_and_curtain_entry_is_retained():
    _load_coordinator()
    from cozylife_local.discovery import (
        LOCAL_FAN_PIDS, _load_model_catalog, classify_device,
        get_model_info, supports_local_entities,
    )
    fans = set()
    for pid, model in _load_model_catalog().items():
        profile = classify_device(pid, model.type_code, model.dpids)
        if profile.is_fan:
            assert model.network_type == "02"
            fans.add(pid)
    assert fans == LOCAL_FAN_PIDS
    model = get_model_info("t2mpd2")
    profile = classify_device(model.product_id, model.type_code, model.dpids)
    assert profile.is_known_motor and not profile.is_fan
    assert not supports_local_entities(model.product_id, profile)
    c = SimpleNamespace(classification=profile)
    module = fan_class()
    entry = SimpleNamespace(entry_id="old-curtain", data={"pid": model.product_id})
    hass = SimpleNamespace(data={"cozylife_local": {entry.entry_id: c}})
    add = Mock()
    asyncio.run(module.async_setup_entry(hass, entry, add))
    add.assert_not_called()
    assert hass.data["cozylife_local"][entry.entry_id] is c
    assert entry.data == {"pid": "t2mpd2"}


@pytest.mark.parametrize("cycles", [1, 2])
def test_light_split_replies_are_bounded_without_losing_fields(cycles):
    """Fragments and brightness events cannot reopen a completed read budget."""
    Coordinator = _load_coordinator()
    from cozylife_local.discovery import classify_device, get_model_info

    async def exercise():
        m = get_model_info("d50v0i")
        c = object.__new__(Coordinator)
        c._uses_sensor_polling = False
        c._closed = False
        c._powered_report_count = 0
        c.data = {}
        c.last_update_success = True
        c.classification = classify_device("d50v0i", m.type_code, m.dpids)
        tasks = []
        queries = []
        pending_fragments = []
        c.device = SimpleNamespace(pid="d50v0i", dpid=list(m.dpids), is_connected=True,
                                   async_request_properties=AsyncMock(return_value=True))

        def schedule(coro, name):
            task = asyncio.create_task(coro)
            tasks.append(task)
            return task

        c.hass = SimpleNamespace(async_create_background_task=schedule)

        async def query(dpids):
            queries.append(dpids)
            # The first item releases the read waiter; other items arrive later.
            values = {"2": 0, "7": "00007803e8ffff", "8": 500,
                      "10": 5, "11": 0, "13": 500, "15": 0, "44": 1}
            pending_fragments.extend({key: values[key]} for key in dpids[1:])
            first = {dpids[0]: values[dpids[0]]}
            await c._async_handle_device_message({"cmd": 2, "msg": {"data": first}})
            return first

        c.device.async_get_state = query
        try:
            for cycle in range(cycles):
                await c._async_get_local_state()
                await c._async_handle_device_message({"cmd": 2, "msg": {"data": {"1": 1}}})
                await tasks[-1]
                assert len(tasks) == cycle + 1
                # Only deliver the rest after the follow-up task has exited.
                for frame in pending_fragments:
                    await c._async_handle_device_message({"cmd": 2, "msg": {"data": frame}})
                pending_fragments.clear()
                await c._async_handle_device_message({"cmd": 10, "msg": {"data": {"4": 800}}})
                assert len(tasks) == cycle + 1
                assert c.data["4"] == 800
            assert queries[0] == ["13"]
            assert len(queries) <= 3 + 2 * (cycles - 1)
            from cozylife_local.light_profiles import LightProfile
            assert LightProfile(c.device).fields <= c.data.keys()
            assert c.data["44"] == 1
        finally:
            c._closed = True
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(exercise())


def test_light_setting_rotation_stays_fair_when_reports_alternate_fields():
    """A shrinking missing-field list must not repeatedly skip the same setting."""
    Coordinator = _load_coordinator()
    from test_light_profiles import make_light
    c = object.__new__(Coordinator)
    c._closed = False
    c._split_light_reads = True
    c.device = make_light("d50v0i").coordinator.device
    c.device.async_get_state = AsyncMock(return_value=None)
    async def exercise():
        await c._async_read_missing_powered_state([], ["7", "8"])
        await c._async_read_missing_powered_state([], ["8"])
    c._light_read_index = 0
    asyncio.run(exercise())
    assert [args.args[0] for args in c.device.async_get_state.await_args_list] == [["7"], ["8"]]


def test_verified_dreamcolor_white_envelope_preserves_packed_colour_commands():
    module = _light_module()
    light = _entity(module, {"2": 0, "16": "007803e8ffff", "5": 120, "6": 1000}, pid="v3sjfa")
    asyncio.run(light.async_turn_on(color_temp_kelvin=4250))
    light.coordinator.device.async_set_state.assert_awaited_once_with(
        {"1": 1, "2": 0, "3": 500, "5": 65535, "6": 65535}
    )
    assert light.color_mode == module.ColorMode.COLOR_TEMP
    assert light.hs_color is None
    light.coordinator.device.async_set_state.reset_mock()
    asyncio.run(light.async_turn_on(hs_color=(120, 100)))
    light.coordinator.device.async_set_state.assert_awaited_once_with(
        {"1": 1, "2": 0, "16": "007803e8ffff"}
    )
    assert light.color_mode == module.ColorMode.HS
