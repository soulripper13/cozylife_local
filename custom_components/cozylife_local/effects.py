"""Native scene effects for CozyLife lights (DPID 7 + DPID 8).

Verified on a Music Rhythm Light Strip (pid d50v0i, fw 1.0.8) on
2026-12-21 over the local TCP 5555 protocol:

- DPID 7 (scene) is ``"NN" + groups`` where each group is
  ``HHHHSSSSTTTT`` in hex: hue 0-360, saturation 0-1000 and colour
  temperature 0-1000 (``FFFF`` = use hue/saturation only).
- ``NN`` encodes rhythm and colour count: ``rhythm * 4 + band`` with
  rhythms 0 gradient, 1 jump, 2 breathing, 3 strobe and bands
  0 = 1 colour, 1 = 2 colours, 2 = 3 colours, 3 = 7 colours.
  Any other colour count is rejected by the device (res=2), so
  palettes of 4-6 colours are padded by repeating colours up to 7.
- A scene only plays while DPID 2 (work mode) is 1; DPID 8 is the
  shared scene speed, 10-1000.
"""

from __future__ import annotations

import colorsys
import re

RHYTHMS = ("Gradient", "Jump", "Breathing", "Strobe")

# Preset palettes (hex RGB), mirroring the standalone local page.
PALETTES: dict[str, tuple[str, ...]] = {
    "Rainbow": (
        "#ff0000",
        "#ffaa00",
        "#ffee00",
        "#00dd44",
        "#00aaff",
        "#4400ff",
        "#ff00cc",
    ),
    "Sunset": ("#ff4400", "#ff8800", "#ffcc33"),
    "Ocean": ("#0033ff", "#00aaff", "#00ffcc"),
    "Party": ("#ff0044", "#ffee00", "#00ff88", "#0044ff"),
    "Relax": ("#4422aa", "#2266cc"),
    "Neon": ("#00ffcc", "#ff00cc"),
    "Fire": ("#ff2200", "#ff7700", "#ffcc00"),
}

CUSTOM_EFFECT = "Custom scene"

EFFECT_LIST: list[str] = [
    f"{rhythm} {palette}" for rhythm in RHYTHMS for palette in PALETTES
] + [CUSTOM_EFFECT]

_BAND_BY_COUNT = {1: 0, 2: 1, 3: 2, 7: 3}
_COUNT_BY_BAND = {band: count for count, band in _BAND_BY_COUNT.items()}


def _hex_to_hs(colour: str) -> tuple[int, int]:
    """Convert '#rrggbb' to device hue 0-360 / saturation 0-1000."""
    value = colour.lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{6}", value) is None:
        raise ValueError(f"invalid colour: {colour!r}")
    r, g, b = (int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, sat, _ = colorsys.rgb_to_hsv(r, g, b)
    return round(hue * 360) % 360, round(sat * 1000)


def _hs_to_hex(hue: int, sat: int) -> str:
    r, g, b = colorsys.hsv_to_rgb(hue / 360, sat / 1000, 1)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def pad_palette(colours: list[str] | tuple[str, ...]) -> list[str]:
    """Pad/trim a palette to a colour count the device accepts (1/2/3/7)."""
    colours = list(colours) or ["#ffffff"]
    if len(colours) > 7:
        colours = colours[:7]
    if 4 <= len(colours) <= 6:
        source = list(colours)
        index = 0
        while len(colours) < 7:
            colours.append(source[index % len(source)])
            index += 1
    return colours


def build_scene(rhythm: int, colours: list[str] | tuple[str, ...]) -> str:
    """Build a DPID 7 scene string for a rhythm (0-3) and palette."""
    if rhythm not in range(4):
        raise ValueError(f"invalid rhythm: {rhythm!r}")
    colours = pad_palette(colours)
    number = rhythm * 4 + _BAND_BY_COUNT[len(colours)]
    groups = "".join("%04X%04XFFFF" % _hex_to_hs(colour) for colour in colours)
    return f"{number:02X}{groups}"


def parse_scene(value: object) -> tuple[int, list[str | int]] | None:
    """Return rhythm and RGB strings or integer white temperatures."""
    if not isinstance(value, str):
        return None
    value = value.strip().upper()
    if (
        len(value) < 14
        or (len(value) - 2) % 12
        or re.fullmatch(r"[0-9A-F]+", value) is None
    ):
        return None
    number = int(value[:2], 16)
    if number > 15:
        return None
    rhythm, band = divmod(number, 4)
    count = _COUNT_BY_BAND[band]
    groups = [
        value[2 + i * 12 : 2 + (i + 1) * 12] for i in range((len(value) - 2) // 12)
    ]
    # APK panels fill unused slots with zeros. Never strip zeros from
    # the active groups: zero is also a valid temperature.
    if len(groups) == 7 and all(group == "0" * 12 for group in groups[count:]):
        groups = groups[:count]
    if len(groups) != count:
        return None
    colours = []
    for group in groups:
        hue, sat = int(group[0:4], 16), int(group[4:8], 16)
        temp = int(group[8:], 16)
        if hue == sat == 0xFFFF and temp <= 1000:
            colours.append(temp)
            continue
        if hue > 360 or sat > 1000 or temp != 0xFFFF:
            return None
        colours.append(_hs_to_hex(hue, sat))
    return rhythm, colours


def effect_payload(effect: str) -> dict[str, object] | None:
    """Return the DPID payload that plays a named preset effect."""
    if effect == CUSTOM_EFFECT:
        # Keep whatever scene the device already holds; just play it.
        return {"1": 1, "2": 1}
    for rhythm_index, rhythm in enumerate(RHYTHMS):
        prefix = f"{rhythm} "
        if effect.startswith(prefix) and effect[len(prefix) :] in PALETTES:
            palette = PALETTES[effect[len(prefix) :]]
            return {"1": 1, "7": build_scene(rhythm_index, palette), "2": 1}
    return None


def identify_effect(scene_value: object) -> str | None:
    """Name the preset matching a reported scene, else Custom scene."""
    parsed = parse_scene(scene_value)
    if parsed is None:
        return None
    rhythm, _ = parsed
    for name, palette in PALETTES.items():
        if build_scene(rhythm, palette).ljust(86, "0") == str(
            scene_value
        ).strip().upper().ljust(86, "0"):
            return f"{RHYTHMS[rhythm]} {name}"
    return CUSTOM_EFFECT
