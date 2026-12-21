"""Scene-effect encoding, verified against pid d50v0i on 2026-12-21.

The device accepts exactly 1, 2, 3 or 7 colours per scene; the scene
number is rhythm * 4 + band (0=1, 1=2, 2=3, 3=7 colours). All sixteen
combinations were written to the real strip and read back.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1] / "custom_components" / "cozylife_local"
spec = importlib.util.spec_from_file_location("effects", ROOT / "effects.py")
effects = importlib.util.module_from_spec(spec)
spec.loader.exec_module(effects)


def test_scene_numbers_for_every_rhythm_and_count():
    hues = ["#ff0000", "#00dd44", "#0044ff", "#ffee00", "#ff00cc", "#00ddff", "#ff7700"]
    for count, band in ((1, 0), (2, 1), (3, 2), (7, 3)):
        for rhythm in range(4):
            scene = effects.build_scene(rhythm, hues[:count])
            assert int(scene[:2], 16) == rhythm * 4 + band
            assert len(scene) == 2 + count * 12


def test_four_to_six_colours_pad_to_seven():
    for count in (4, 5, 6):
        scene = effects.build_scene(0, ["#ff0000"] * count)
        assert int(scene[:2], 16) == 3
        assert len(scene) == 2 + 7 * 12


def test_original_device_scene_parses_as_custom():
    # Scene read from the strip before any writes: breathing, 7 colours.
    original = (
        "0B000003E8FFFF007803E8FFFF00E403E8FFFF011E03E8FFFF"
        "003F03E8FFFF00B703E8FFFF00FE03E8FFFF"
    )
    parsed = effects.parse_scene(original)
    assert parsed is not None
    rhythm, colours = parsed
    assert rhythm == 2
    assert len(colours) == 7
    assert effects.identify_effect(original) == effects.CUSTOM_EFFECT


def test_preset_round_trip_identifies_effect():
    for name in effects.EFFECT_LIST:
        if name == effects.CUSTOM_EFFECT:
            continue
        payload = effects.effect_payload(name)
        assert payload["1"] == 1 and payload["2"] == 1
        assert effects.identify_effect(payload["7"]) == name


def test_effect_list_has_28_presets_plus_custom():
    assert len(effects.EFFECT_LIST) == 29
    assert effects.EFFECT_LIST[-1] == effects.CUSTOM_EFFECT


def test_invalid_inputs():
    with pytest.raises(ValueError):
        effects.build_scene(4, ["#ff0000"])
    with pytest.raises(ValueError):
        effects.build_scene(0, ["not-a-colour"])
    assert effects.parse_scene("ZZ") is None
    assert effects.parse_scene(None) is None
    assert effects.effect_payload("Nope") is None
