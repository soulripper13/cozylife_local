"""Select local light commands by APK panel and device inventory."""

from . import symphony
from .discovery import get_model_info
from .effects import (
    CUSTOM_EFFECT,
    EFFECT_LIST,
    RHYTHMS,
    effect_payload,
    identify_effect,
    parse_scene,
)

# These panels encode colour inside the scene, independently of static HS.
_SCENE_PANELS = {
    "p2z7xn": "2021121015310059",
    "wdtBp4": "2020101401110009",
    "nCTuOD": "2020101401110009",
}
# Default hue lists in picker order. Each colour is fully saturated.
_PICKER = {
    f"{rhythm} ({len(hues)} colour{'s' if len(hues) != 1 else ''})": f"{4 * index + band:02X}"
    + "".join(f"{hue:04X}03E8FFFF" for hue in hues)
    for index, rhythm in enumerate(RHYTHMS)
    for band, hues in (
        (0, (240,)),
        (2, (0, 120, 240)),
        (3, (0, 120, 228, 286, 63, 183, 254)),
    )
}
_PICKER_NAMES = {value[:2]: name for name, value in _PICKER.items()}

# CozyLife 1.21.19, scene picker and edit handlers, not shared DPID tables.
PALETTE = {
    "2020101401110009",
    "2020101401111009",
    "2020101401112009",
    "2021010514220001",
    "2021030310310002",
    "2021030515410003",
    "2021121015310059",
    "2024071616460191",
}
MUSIC = {"2020101401111009", "2020101401112009", "2021030310310002", "2021121015310059"}
DREAM = {"2020121211331234", "2021081318240040", "2021122711490064"}
TREE = {"2021061018120023", "2023052011280133", "2023062619040137"}
FLOOR = {"2021091714160042", "2022102414540094"}
WHITE = {
    "Good night": (0, 100),
    "Reading": (500, 1000),
    "Work": (1000, 1000),
    "Relax": (500, 500),
}


class LightProfile:
    """Keep entity creation, reads and commands on the same panel protocol."""

    def __init__(self, device):
        model = get_model_info(device.pid)
        panels = model.panels if model else frozenset()
        ids = set(device.dpid or [])
        self.compact = device.pid == "d50v0i"
        self.floor = bool(panels & FLOOR)
        self.matrix = device.pid == "kHap0G" and "7" in ids
        hdmi = "2022010814440069" in panels
        self.rhythm_strip = "2024071616460191" in panels
        self.indexes = {}
        # Only expose auxiliary music/wiring controls for verified profiles.
        scene_only = False
        if "2" in ids and (self.matrix or "19" in ids):
            if self.matrix:
                indices = range(60, 70)
            elif self.floor:
                indices = (20, 22, 42, 28, 23, 24, 25, 41, 40, 36, 37, 43, 33, 34, 35)
            elif panels & TREE:
                indices = (23, 33, 35, 38, 39)
            elif panels & DREAM:
                indices = range(20, 38)
            elif hdmi:
                indices = range(40, 55)
                scene_only = True
            elif "2023050816540130" in panels:
                # Shared 0040 panel, phone microphone only. Tree takes priority.
                indices = range(20, 38)
                scene_only = True
            elif "2021101811130046" in panels:
                indices = (*range(20, 38), 44)
                scene_only = True
            else:
                indices = ()
            self.indexes = {f"Scene {n}": i for n, i in enumerate(indices, 1)}
        conventional = bool(panels & PALETTE and {"2", "7"} <= ids and not self.indexes)
        self.native_picker = (
            conventional
            and _SCENE_PANELS.get(device.pid) in panels
            and {"1", "4", "8"} <= ids
        )
        self.palette = self.native_picker or (conventional and {"5", "6"} <= ids)
        self.white = conventional and "2021030515410003" in panels and {"3", "4"} <= ids
        self.brightness = bool(
            panels & {"2020101401112009", "2021010514220001", "2021030515410003"}
            and "4" in ids
        )
        self.symphony = (
            device.pid == "SMyw4R"
            and "2026092310000000" in panels
            and {"1", "2", "4", "7", "8"} <= ids
        )
        # These conventional panels send 65535 on inactive static channels.
        # Do not apply that envelope to packed DreamColor or Symphony controls.
        self.static_sentinels = bool(
            panels & PALETTE
            and {"2", "3", "5", "6"} <= ids
            and not self.indexes
            and not self.symphony
            and device.pid != "v3sjfa"
        )
        self.white_sentinels = self.static_sentinels or (
            device.pid == "v3sjfa" and {"3", "5", "6"} <= ids
        )
        self.effects = list(symphony.PRESETS if self.symphony else self.indexes)
        if self.native_picker:
            self.effects.extend(_PICKER)
        elif self.palette:
            self.effects.extend(EFFECT_LIST)
        if self.white:
            self.effects.extend(WHITE)
        self.speed = bool(self.effects and "8" in ids and not hdmi)
        self.music = bool(
            "2" in ids
            and "15" in ids
            and (panels & MUSIC or (self.indexes and not scene_only))
            and not panels & {"2021080516090039", "2023062619040137"}
        )
        self.mic = self.music and "10" in ids
        self.rgb = bool(
            "11" in ids and (panels & MUSIC or (self.indexes and not scene_only))
        )
        self.modes = (
            {"Static": 0, "Scene": 1} if self.effects and not self.symphony else {}
        )
        if self.music:
            self.modes.update({"Static": 0, "Music": 2})
        if self.compact and "2" in ids:
            self.modes["DIY"] = 3
        self.fields = set()
        if self.symphony:
            self.fields.update({"2", "4"})
        if self.modes:
            self.fields.add("2")
        if self.effects:
            self.fields.add("19" if self.indexes else "7")
        for key, enabled in (
            ("8", self.speed),
            ("10", self.mic),
            ("11", self.rgb),
            ("15", self.music),
            ("44", "44" in ids),
        ):
            if enabled:
                self.fields.add(key)

    def current(self, data):
        if data.get("2") not in (1, "1") or not self.effects:
            return None
        if self.symphony:
            return symphony.current_scene(data.get("7"))
        if self.indexes:
            return next(
                (
                    name
                    for name, i in self.indexes.items()
                    if str(data.get("19")) == str(i)
                ),
                None,
            )
        if self.white:
            for name, (temp, brightness) in WHITE.items():
                if (
                    str(data.get("7", "")).upper().ljust(86, "0") == _white_scene(temp)
                    and data.get("4") == brightness
                ):
                    return name
        value = data.get("7")
        if self.native_picker:
            # The app highlights the same slot after editing its colours.
            if parse_scene(value) is None:
                return None
            return _PICKER_NAMES.get(value.strip().upper()[:2])
        if self.rhythm_strip and isinstance(value, str):
            # Undo the first-colour repeat used for two-colour presets.
            raw = value.strip().upper()
            if (
                len(raw) in (38, 86)
                and raw[:2] in {"02", "06", "0A", "0E"}
                and raw[2:14] == raw[26:38]
                and not raw[38:].strip("0")
            ):
                value = f"{int(raw[:2], 16) - 1:02X}" + raw[2:26]
        return identify_effect(value) if self.palette else None

    def scene(self, value, data, speed=None):
        """Include the companion fields used by the panel's scene picker."""
        if (self.rhythm_strip or self.native_picker) and len(value) == 26:
            # Repeat the first colour to fit the three-colour band.
            value = f"{int(value[:2], 16) + 1:02X}" + value[2:] + value[2:14]
        payload = {"1": 1, "2": 1, "7": value if self.compact else value.ljust(86, "0")}
        if self.speed:
            current = data.get("8")
            payload["8"] = (
                speed
                if speed is not None
                else (
                    current if type(current) is int and 10 <= current <= 1000 else 500
                )
            )
        if self.brightness and type(data.get("4")) is int and 1 <= data["4"] <= 1000:
            payload["4"] = data["4"]
        return payload

    def command(self, name, data, brightness=None):
        if name not in self.effects:
            raise ValueError("Unsupported light effect")
        if self.symphony:
            return symphony.scene_state(name, data, brightness)
        if self.native_picker:
            return self.scene(_PICKER[name], data)
        if name in self.indexes:
            return {"1": 1, "2": 1, "19": self.indexes[name]}
        if name in WHITE:
            temp, brightness = WHITE[name]
            return {**self.scene(_white_scene(temp), data, 1000), "4": brightness}
        if name == CUSTOM_EFFECT:
            return {"1": 1, "2": 1}
        return self.scene(effect_payload(name)["7"], data)


def _white_scene(temp):
    return ("01" + f"FFFFFFFF{temp:04X}" * 2).ljust(86, "0")
