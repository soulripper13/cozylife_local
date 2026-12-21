"""Select local light commands by APK panel and device inventory."""

from .discovery import get_model_info
from .effects import CUSTOM_EFFECT, EFFECT_LIST, effect_payload, identify_effect

# CozyLife 1.21.19, scene picker and edit handlers, not shared DPID tables.
PALETTE = {
    "2020101401110009",
    "2020101401111009",
    "2020101401112009",
    "2021010514220001",
    "2021030310310002",
    "2021030515410003",
    "2021121015310059",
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
        self.indexes = {}
        if "2" in ids and (self.matrix or "19" in ids):
            if self.matrix:
                indices = range(60, 70)
            elif self.floor:
                indices = (20, 22, 42, 28, 23, 24, 25, 41, 40, 36, 37, 43, 33, 34, 35)
            elif panels & TREE:
                indices = (23, 33, 35, 38, 39)
            elif panels & DREAM:
                indices = range(20, 38)
            else:
                indices = ()
            self.indexes = {f"Scene {n}": i for n, i in enumerate(indices, 1)}
        conventional = bool(panels & PALETTE and {"2", "7"} <= ids and not self.indexes)
        self.palette = conventional and {"5", "6"} <= ids
        self.white = conventional and "2021030515410003" in panels and {"3", "4"} <= ids
        self.brightness = bool(
            panels & {"2020101401112009", "2021010514220001", "2021030515410003"}
            and "4" in ids
        )
        self.effects = list(self.indexes)
        if self.palette:
            self.effects.extend(EFFECT_LIST)
        if self.white:
            self.effects.extend(WHITE)
        self.speed = bool(self.effects and "8" in ids)
        self.music = bool(
            "2" in ids
            and "15" in ids
            and (panels & MUSIC or self.indexes)
            and not panels & {"2021080516090039", "2023062619040137"}
        )
        self.mic = self.music and "10" in ids
        self.rgb = bool("11" in ids and (panels & MUSIC or self.indexes))
        self.modes = {"Static": 0, "Scene": 1} if self.effects else {}
        if self.music:
            self.modes.update({"Static": 0, "Music": 2})
        if self.compact and "2" in ids:
            self.modes["DIY"] = 3
        self.fields = set()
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
        return identify_effect(data.get("7")) if self.palette else None

    def scene(self, value, data, speed=None):
        """Include the companion fields used by the panel's scene picker."""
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

    def command(self, name, data):
        if name not in self.effects:
            raise ValueError("Unsupported light effect")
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
