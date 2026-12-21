"""Exercise the same light profiles through entities, actions and refreshes."""

import ast
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from test_dreamcolor import _entity, _light_module
from test_sensor_transport import COMPONENT_DIR, _load_coordinator


def make_light(pid, data=None):
    module = _light_module()
    from cozylife_local.discovery import get_model_info

    device = get_model_info(pid)
    light = _entity(module, data or {}, device.dpids, pid=pid)
    light.coordinator.classification = SimpleNamespace(is_light=True)
    light.coordinator.async_update_listeners = Mock()
    return light


def test_apk_padded_and_compact_presets_and_white_reports():
    m = _light_module()
    for name in m.EFFECT_LIST[:-1]:
        raw = m.effect_payload(name)["7"]
        assert m.identify_effect(raw) == name
        assert m.identify_effect(raw.lower().ljust(86, "0")) == name
    assert m.parse_scene("01FFFFFFFF0000FFFFFFFF01F4".ljust(86, "0")) == (0, [0, 500])
    assert m.parse_scene("0000F003E8FFFF".ljust(85, "0") + "1") is None
    assert m.parse_scene("00FFFFFFFF03E9") is None


@pytest.mark.parametrize(
    "pid,index",
    [
        ("v3sjfa", 20),
        ("kHap0G", 60),
        ("v8yt71", 20),
    ],
)
def test_indexed_strip_commands_and_reports(pid, index):
    light = make_light(pid)
    assert "Gradient Ocean" not in light.effect_list
    asyncio.run(light.async_turn_on(effect="Scene 1"))
    light.coordinator.device.async_set_state.assert_awaited_once_with(
        {"1": 1, "2": 1, "19": index}
    )
    assert light.effect == "Scene 1"
    light.coordinator.data["2"] = 0
    assert light.effect is None
    with pytest.raises(ValueError):
        asyncio.run(light.async_turn_on(effect="Gradient Ocean"))
    assert light.coordinator.device.async_set_state.await_count == 1


def test_white_scene_uses_brightness_to_distinguish_matching_temperatures():
    light = make_light("s2l1bf")
    asyncio.run(light.async_turn_on(effect="Reading"))
    assert light.coordinator.data == {
        "1": 1,
        "2": 1,
        "4": 1000,
        "7": "01FFFFFFFF01F4FFFFFFFF01F4".ljust(86, "0"),
        "8": 1000,
    }
    assert light.effect == "Reading"
    light.coordinator.data["4"] = 500
    assert light.effect == "Relax"
    asyncio.run(light.async_turn_on(effect="Jump Ocean", brightness=128))
    assert light.coordinator.data["4"] == 502
    assert len(light.coordinator.data["7"]) == 86
    assert light.effect == "Jump Ocean"


def test_strip_compact_commands_preserve_speed_and_brightness_only_preserves_mode():
    light = make_light("d50v0i", {"8": 760})
    asyncio.run(light.async_turn_on(effect="Gradient Ocean"))
    assert len(light.coordinator.data["7"]) == 38
    assert light.coordinator.data["8"] == 760
    asyncio.run(light.async_turn_on(brightness=128))
    light.coordinator.device.async_set_state.assert_awaited_with({"1": 1, "4": 502})
    assert light.effect == "Gradient Ocean"


def test_no_inferred_music_or_scenes_from_shared_fields():
    light = make_light("z1o7zf")
    assert light.effect_list is None
    assert not light._profile.modes
    assert not light._profile.music
    assert not make_light("s2l1bf")._profile.music


def service_handler(c):
    # Execute the service functions with a registry double, without HA startup.
    ns = vars(_light_module()).copy()
    registry = SimpleNamespace(
        async_get=lambda entity_id: SimpleNamespace(
            platform="cozylife_local", config_entry_id="entry", disabled_by=None
        )
    )
    ns.update(
        er=SimpleNamespace(async_get=lambda hass: registry),
        HomeAssistant=object,
        ServiceCall=object,
        HomeAssistantError=RuntimeError,
    )
    tree = ast.parse((COMPONENT_DIR / "services.py").read_text())
    for node in tree.body:
        if getattr(node, "name", "") in {
            "_coordinators_for_entities",
            "_async_set_scene",
        }:
            exec(
                compile(
                    ast.Module(body=[node], type_ignores=[]), "services.py", "exec"
                ),
                ns,
            )

    def run(targets, **kwargs):
        hass = SimpleNamespace(data={"cozylife_local": {"entry": c}})
        call = SimpleNamespace(
            data={"entity_id": targets, "colors": ["ff0000"], "rhythm": 0, **kwargs}
        )
        asyncio.run(ns["_async_set_scene"](hass, call))

    return run


def test_validate_all_targets_before_writing_and_surface_transport_failure():
    c = make_light("d50v0i").coordinator
    run = service_handler(c)
    with pytest.raises(RuntimeError):
        run(["light.strip", "binary_sensor.door"])
    c.classification.is_light = False
    with pytest.raises(RuntimeError):
        run("light.strip")
    c.classification.is_light = True
    c.device.dpid.remove("8")
    with pytest.raises(RuntimeError):
        run("light.strip", speed=500)
    c.device.async_set_state.assert_not_awaited()
    c.device.async_set_state.return_value = False
    with pytest.raises(RuntimeError):
        run("light.strip")
    assert c.data == {}
    c.device.async_set_state.return_value = True
    run("light.strip")
    assert c.data == {"1": 1, "2": 1, "7": "00000003E8FFFF"}
    with pytest.raises(RuntimeError):
        service_handler(make_light("v3sjfa").coordinator)("light.strip")


def test_countdown_survives_group_rejection_and_optional_reads_rotate():
    Coordinator = _load_coordinator()
    c = object.__new__(Coordinator)
    c._closed = False
    c.device = make_light("d50v0i").coordinator.device
    c.device.is_connected = True
    c.device.async_get_state = AsyncMock(return_value=None)

    async def exercise():
        await c._async_read_missing_powered_state(["13"], ["7", "8"])
        await c._async_read_missing_powered_state([], ["7", "8"])

    asyncio.run(exercise())
    assert [call.args[0] for call in c.device.async_get_state.await_args_list] == [
        ["13"],
        ["7", "8"],
        ["7"],
        ["8"],
    ]
    assert c._powered_followup_task is None


def controls():
    """Load the actual entity classes against the light harness HA doubles."""
    ns = vars(_light_module()).copy()
    ns.update(
        NumberEntity=type("NumberEntity", (), {}),
        SelectEntity=type("SelectEntity", (), {}),
        NumberMode=SimpleNamespace(SLIDER="slider"),
        EntityCategory=SimpleNamespace(CONFIG="config"),
    )
    for filename in ("select.py", "number.py"):
        tree = ast.parse((COMPONENT_DIR / filename).read_text())
        for node in tree.body:
            if (
                (
                    isinstance(node, ast.ClassDef)
                    and (
                        node.name.startswith("CozyLifeLight")
                        or node.name
                        in {
                            "CozyLifeMusicEffectSelect",
                            "CozyLifeWorkModeSelect",
                            "CozyLifeMicSensitivityNumber",
                            "CozyLifeRgbOrderSelect",
                            "CozyLifeSceneSpeedNumber",
                        }
                    )
                    and "Countdown" not in node.name
                )
                or isinstance(node, ast.Assign)
                or getattr(node, "name", "") == "_option_from_report"
            ):
                exec(
                    compile(ast.Module(body=[node], type_ignores=[]), filename, "exec"),
                    ns,
                )
    return SimpleNamespace(**ns)


@pytest.mark.parametrize(
    ("pid", "command"),
    [
        ("d50v0i", {"2": 2, "15": 1}),
        ("v3sjfa", {"1": 1, "2": 2, "15": 1}),
        ("v8yt71", {"1": 1, "2": 2, "15": 4}),
    ],
)
def test_music_uses_panel_mode_and_enum(pid, command):
    c = make_light(pid).coordinator
    m = controls()
    entity = m.CozyLifeMusicEffectSelect(c)
    asyncio.run(entity.async_select_option("Soft"))
    c.device.async_set_state.assert_awaited_once_with(command)
    assert entity.current_option == "Soft"
    assert 4 not in m.CozyLifeWorkModeSelect(c)._options_map.values()


def test_light_settings_and_percentage_roundtrip():
    c = make_light("d50v0i").coordinator
    m = controls()
    speed = m.CozyLifeSceneSpeedNumber(c)
    asyncio.run(speed.async_set_native_value(73))
    c.device.async_set_state.assert_awaited_with({"8": 730})
    assert speed.native_value == 73
    mic = m.CozyLifeMicSensitivityNumber(c)
    asyncio.run(mic.async_set_native_value(6))
    c.device.async_set_state.assert_awaited_with({"2": 2, "10": 6})
    assert mic.native_value == 6
    order = m.CozyLifeRgbOrderSelect(c)
    asyncio.run(order.async_select_option("RGB"))
    c.device.async_set_state.assert_awaited_with({"1": 1, "2": 0, "11": 1})
    power = m.CozyLifeLightPowerOnStateSelect(c)
    asyncio.run(power.async_select_option("Previous state"))
    c.device.async_set_state.assert_awaited_with({"44": 1})
    assert power.current_option == "Previous state"


def test_every_catalogue_effect_round_trips_through_its_profile():
    _load_coordinator()
    from cozylife_local.discovery import _load_model_catalog, classify_device
    from cozylife_local.light_profiles import LightProfile

    for pid, model in _load_model_catalog().items():
        if (
            model.network_type != "02"
            or not classify_device(pid, model.type_code, model.dpids).is_light
        ):
            continue
        profile = LightProfile(SimpleNamespace(pid=pid, dpid=model.dpids))
        for name in profile.effects:
            if name == "Custom scene":
                continue
            payload = profile.command(name, {"4": 800, "8": 500})
            assert profile.current(payload) == name, (pid, name)
            assert ("7" in payload) != ("19" in payload)


@pytest.mark.parametrize(
    "pid,ids",
    [
        *((pid, range(40, 55)) for pid in ("p5kz3r", "d95f60", "MIjZn9")),
        *((pid, range(20, 38)) for pid in ("ldk0Pt", "ZsoddG", "5D9fVj")),
        ("x7pywp", (*range(20, 38), 44)),
    ],
)
def test_panel_scene_ids_and_companion_fields(pid, ids):
    light = make_light(pid)
    assert len(light.effect_list) == len(ids)
    assert light._profile.speed == (ids[0] != 40)
    assert not light._profile.music
    for n, scene_id in enumerate(ids, 1):
        asyncio.run(light.async_turn_on(effect=f"Scene {n}"))
        light.coordinator.device.async_set_state.assert_awaited_with(
            {"1": 1, "2": 1, "19": scene_id}
        )
        light.coordinator.data = {"2": "1", "19": str(scene_id)}
        assert light.effect == f"Scene {n}"
    light.coordinator.data["2"] = 5
    assert light.effect is None


def test_tree_priority_and_phone_mic_rhythm_strip():
    for pid in ("waiWzq", "R9Dr5r"):
        assert list(make_light(pid)._profile.indexes.values()) == [23, 33, 35, 38, 39]
    light = make_light("Oohd8O")
    assert not light._profile.music
    asyncio.run(light.async_turn_on(effect="Jump Neon"))
    data = light.coordinator.data
    assert data["7"] == "0600A803E8FFFF013803E8FFFF00A803E8FFFF".ljust(86, "0")
    assert data["8"] == 500
    assert light.effect == "Jump Neon"


@pytest.mark.parametrize("pid", ["p2z7xn", "wdtBp4", "nCTuOD"])
def test_native_scene_picker_without_static_hue_or_saturation(pid):
    light = make_light(pid)
    assert len(light.effect_list) == 12
    assert not {"5", "6"} & set(light.coordinator.device.dpid)
    assert "hs" not in light.supported_color_modes
    asyncio.run(light.async_turn_on(effect="Jump (3 colours)"))
    light.coordinator.device.async_set_state.assert_awaited_once_with(
        {
            "1": 1,
            "2": 1,
            "7": "06000003E8FFFF007803E8FFFF00F003E8FFFF".ljust(86, "0"),
            "8": 500,
        }
    )
    assert light.effect == "Jump (3 colours)"
    service_handler(light.coordinator)(
        "light.strip", colors=["ff0000", "00ff00"], rhythm=2, speed=730
    )
    data = light.coordinator.data
    assert data["7"] == "0A000003E8FFFF007803E8FFFF000003E8FFFF".ljust(86, "0")
    assert light.effect == "Breathing (3 colours)"
    asyncio.run(light.async_turn_on(effect="Strobe (1 colour)"))
    assert data["8"] == 730
    data["7"] = "0C"
    assert light.effect is None
    data["7"] = "0c00f003e8ffff"
    assert light.effect == "Strobe (1 colour)"
    data["2"] = 0
    assert light.effect is None


def test_no_palette_inference_from_shared_dpids_or_inactive_panel():
    for pid in (
        "s69j88",
        "n8dom3",
        "YuPVKh",
        "14h5k5",
        "kpa8Ya",
        "bCWPlt",
        "SbhFMn",
        "fQmW2M",
        "HvsMi2",
        "2wzwCL",
        "y1vu5q",
        "g4jw8f",
    ):
        assert make_light(pid).effect_list is None, pid
    m = _light_module()
    for missing in ("1", "2", "4", "7", "8"):
        ids = {"1", "2", "4", "7", "8"} - {missing}
        assert not m.LightProfile(SimpleNamespace(pid="p2z7xn", dpid=ids)).effects
