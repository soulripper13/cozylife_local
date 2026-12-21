"""Symphony panel 2026092310000000. DPID 7 starts with a one-based hex ID."""

import re

# Panel order, with default colours encoded as HHHHSSSSTTTT groups.
# Scenes without colours use ID only. DIY uses the selected palette below.
_SCENES = (
    ("Sunrise", "00DE03D8FFFF00E103D0FFFF00F103D4FFFF00CC03CDFFFF001E03B5FFFF"),
    ("Sunset", "001E03E8FFFF000B03E8FFFF000003E8FFFF016803E8FFFF002303CDFFFF"),
    ("Aurora", "0099034FFFFF008E03C8FFFF009003CCFFFF011103E8FFFF00EC03E4FFFF"),
    ("Forest", "007803E8FFFF004B0399FFFF007803E8FFFF005C0367FFFF007703E8FFFF"),
    ("Ocean", "00F003E8FFFF00DA03D0FFFF00D403C5FFFF00DF031AFFFF00DA03BFFFFF"),
    ("Flower field", "01450376FFFF015B03CDFFFF01440367FFFF002803CDFFFF000E03C1FFFF"),
    ("Desert", "002003CCFFFF001603CCFFFF002103C5FFFF001103CDFFFF002103DCFFFF"),
    ("Glacier", "00D4038AFFFF00BD0168FFFF00D6037DFFFF00CF024DFFFF00CF031EFFFF"),
    ("Waves", "00DF03D4FFFF00DB03D0FFFF00BA0376FFFF00CD0399FFFF00D803CCFFFF"),
    ("Spring breeze", "008403CDFFFF007A03CCFFFF004E0385FFFF008103C5FFFF007C03A9FFFF"),
    ("Cherry blossoms", "016001C7FFFF015B0260FFFF015D02E9FFFF015D02E9FFFF01600277FFFF"),
    ("Flames", "000903E0FFFF000003E8FFFF000E03E8FFFF000503E8FFFF000A03E0FFFF"),
    ("Snow", "00D003D0FFFF00E903CDFFFF00DD010FFFFF00CD01B3FFFF"),
    ("Fireflies", "00E503D4FFFF00F003E8FFFF003C03E4FFFF007003D4FFFF"),
    ("River", "00CC030BFFFF00D203C5FFFF00C303D0FFFF00A603CDFFFF009903B5FFFF"),
    ("Rainbow", ""),
    ("Lava", ""),
    ("Ripples", ""),
    ("Clear sky", "00E10399FFFF00CA0333FFFF009C0353FFFF009E027BFFFF0040025CFFFF"),
    ("Twilight", "000B03BDFFFF0000032AFFFF0153033FFFFF014A0382FFFF010B0395FFFF"),
    ("Moonlight", "010903C5FFFF00DA03C1FFFF00D30389FFFF00DF0196FFFF001F01E6FFFF"),
    ("Fog", "00F703E8FFFF011003E4FFFF010E0392FFFF009F03CDFFFF0092029FFFFF"),
    ("Garden", "010503CCFFFF015B0372FFFF001403A9FFFF003303CCFFFF008E03CDFFFF"),
    ("Cave", "00F103E8FFFF000E03B5FFFF001E03E0FFFF0008037AFFFF011103E8FFFF"),
    ("Wheat field", "002E03B1FFFF002003CCFFFF001703CDFFFF001203D0FFFF000C03E4FFFF"),
    ("Peach grove", "0166034BFFFF0000022BFFFF0079029BFFFF006E0379FFFF00380301FFFF"),
    ("Shade", "006E0389FFFF000002BAFFFF00D6038DFFFF00DC0353FFFF007803E8FFFF"),
    ("Lake", "007303C9FFFF00E103C9FFFF00E803C1FFFF00D303BDFFFF00E003B9FFFF"),
    ("Berries", "016203E8FFFF015403D0FFFF013303CDFFFF00FE03E8FFFF01660327FFFF"),
    ("Meadow", "0070037FFFFF006C0277FFFF00D30320FFFF003C0376FFFF"),
    ("White", ""),
    ("Reading", ""),
    ("Work", ""),
    ("Morning", "00B703CDFFFF002303C9FFFF00B503C9FFFF002103D0FFFF"),
    ("Afternoon", "001403B5FFFF002C038AFFFF00590386FFFF007B036EFFFF"),
    ("Dusk", "002703CDFFFF001003E8FFFF000403C9FFFF000E03CDFFFF002303C5FFFF"),
    ("Aquarium", "00F003E8FFFF00B403E8FFFF007C0392FFFF000C03C9FFFF001E03C0FFFF"),
    ("Train", "007903C5FFFF008703CDFFFF00660392FFFF003C03E8FFFF009103D0FFFF"),
    ("Sport", "000003E8FFFF002103D4FFFF00E003C8FFFF011103E8FFFF002303C9FFFF"),
    ("Technology", "00B403C4FFFF00F003E8FFFF011103E8FFFF012C03A1FFFF00E903C9FFFF"),
    ("Movie", "00C203CDFFFF00DC03D0FFFF"),
    ("Candy", "002E0367FFFF016102DDFFFF008F03CCFFFF"),
    ("Dreamy", "01490338FFFF001C035FFFFF009C031AFFFF00E10367FFFF010A02DDFFFF"),
    ("Sweet", "013E039AFFFF0153034FFFFF000002D2FFFF0004032CFFFF0167024FFFFF"),
    ("Deep", "00F003E8FFFF00F003E8FFFF00D103D0FFFF00DB03CDFFFF0053027FFFFF"),
    ("Romantic", "014403A5FFFF01630314FFFF0006036EFFFF000003A5FFFF015A0330FFFF"),
    ("Mysterious", "00DC03CDFFFF011203CCFFFF002A033BFFFF0099034FFFFF00C5034BFFFF"),
    ("Warm", "001503E8FFFF001703E4FFFF000003E8FFFF005B02F9FFFF0098027FFFFF"),
    ("Quiet", "008A035EFFFF0095037EFFFF00A503C1FFFF00C90376FFFF00D7036BFFFF"),
    ("Happy", "00B403E8FFFF011103E8FFFF003C03E4FFFF000E03C9FFFF000003E8FFFF"),
    ("Soothing", "00F003E8FFFF00B403E4FFFF"),
    ("Gentle", "0011039DFFFF014F0376FFFF"),
    ("Care", "000C034BFFFF000002AAFFFF00000330FFFF"),
    ("Breathing", ""),
    ("Gradient", ""),
    ("Colour wall", ""),
    ("Impact", ""),
    ("Shimmer", ""),
    ("Drip", ""),
    ("Chase", ""),
    ("Intersection", "0167038AFFFF010E03C9FFFF00D603D8FFFF009103C9FFFF"),
    ("Alternating", "000D03E4FFFF007603B9FFFF011003ADFFFF00DC03A9FFFF"),
    ("Dance", "001E03D0FFFF000E03CDFFFF00F003E4FFFF016703C9FFFF"),
    ("Marbles", "010A038DFFFF014E038AFFFF00F003E4FFFF007803E8FFFF00B403E8FFFF"),
    ("Flow", "001E03E8FFFF008B03CCFFFF002C03C9FFFF00000000FFFF00FF0376FFFF"),
    ("Split", "00B403E8FFFF015D0317FFFF003C03E4FFFF007803E8FFFF016002F5FFFF"),
    ("Mountain rain", "009F0391FFFF00970396FFFF008C038DFFFF006F039AFFFF008703B1FFFF"),
    ("Thunderstorm", "00F403CCFFFF00DF034BFFFF00F003E4FFFF00FE03CDFFFF00EA03C1FFFF"),
    ("Dream", "00F003E8FFFF00B403E8FFFF001B0356FFFF000F03CDFFFF016203D0FFFF"),
    ("Night", "00F603D0FFFF00F003E8FFFF00E103D0FFFF00D803CDFFFF00E503E4FFFF"),
    ("Mercury", "00E903D4FFFF00E003E3FFFF002B0367FFFF001003BDFFFF001E036EFFFF"),
    ("Mars", "001A03C5FFFF001303B1FFFF000F03D0FFFF000303E0FFFF000303A5FFFF"),
    ("Saturn", "001D02B1FFFF002E03DCFFFF002C038FFFFF001F03B2FFFF002703E8FFFF"),
    ("Uranus", "00B403E8FFFF00C603A9FFFF00A403C5FFFF00D8027BFFFF00BB01A8FFFF"),
    ("Pond rain", "009003CDFFFF009F03C4FFFF00EA03CCFFFF001E03E8FFFF"),
    ("Galaxy", "00F003E8FFFF011103E4FFFF00B403E8FFFF000003E8FFFF"),
    ("Rain", "01480099FFFF00B60159FFFF"),
    ("Stars", "00DE0396FFFF00F603CEFFFF00D9037AFFFF"),
    ("Earth", "00DB03CDFFFF007803E4FFFF002303D4FFFF"),
    ("Jupiter", "0025010DFFFF002002D5FFFF001A0397FFFF"),
    ("Night light", ""),
    ("Energy 1", ""),
    ("Energy 2", ""),
    ("Energy 3", ""),
    ("Sweet 1", ""),
    ("Sweet 2", ""),
    ("Sweet 3", ""),
    ("Quiet 1", ""),
    ("Quiet 2", ""),
    ("Quiet 3", ""),
    ("Soothing 1", ""),
    ("Soothing 2", ""),
    ("Soothing 3", ""),
    ("Happy 1", ""),
    ("Happy 2", ""),
    ("Happy 3", ""),
    ("Passion 1", ""),
    ("Passion 2", ""),
    ("Passion 3", ""),
    ("Care 1", ""),
    ("Care 2", ""),
    ("Care 3", ""),
    ("Healing 1", ""),
    ("Healing 2", ""),
    ("Healing 3", ""),
    ("Mysterious 1", ""),
    ("Mysterious 2", ""),
    ("Mysterious 3", ""),
    ("Father's Day 1", ""),
    ("Father's Day 2", ""),
    ("Father's Day 3", ""),
    ("Mother's Day 1", ""),
    ("Mother's Day 2", ""),
    ("Mother's Day 3", ""),
    ("Morning 1", ""),
    ("Morning 2", ""),
    ("Morning 3", ""),
    ("Dream 1", ""),
    ("Dream 2", ""),
    ("Dream 3", ""),
    ("Sleep 1", ""),
    ("Sleep 2", ""),
    ("Sleep 3", ""),
    ("Meditation 1", ""),
    ("Meditation 2", ""),
    ("Meditation 3", ""),
    ("Night 1", ""),
    ("Night 2", ""),
    ("Night 3", ""),
    ("Dusk 1", ""),
    ("Dusk 2", ""),
    ("Dusk 3", ""),
    ("Leisure 1", ""),
    ("Leisure 2", ""),
    ("Leisure 3", ""),
    ("Afternoon 1", ""),
    ("Afternoon 2", ""),
    ("Afternoon 3", ""),
    ("DIY Gradient 1", ""),
    ("DIY Gradient 2", ""),
    ("DIY Breathing 1", ""),
    ("DIY Breathing 2", ""),
    ("DIY Rainbow 1", ""),
    ("DIY Rainbow 2", ""),
    ("DIY Lava", ""),
    ("DIY Colour wall", ""),
    ("DIY Impact 1", ""),
    ("DIY Impact 2", ""),
    ("DIY Shimmer", ""),
    ("DIY Drip", ""),
    ("DIY Chase", ""),
)
PRESETS = {name: f"{i:02X}{colors}" for i, (name, colors) in enumerate(_SCENES, 1)}


def current_scene(value):
    """The app receives numeric IDs or hex strings with optional colours."""
    if isinstance(value, str):
        raw = value.strip()
        if not re.fullmatch(r"[0-9a-fA-F]+", raw):
            return None
        value = int(raw[:2], 16)
    if type(value) is int and 1 <= value <= len(_SCENES):
        return _SCENES[value - 1][0]
    return None


def _level(value, default):
    """Round a device level through the panel's 1–100 percent slider."""
    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdigit()
        and len(value) <= 4
    ):
        value = int(value)
    if type(value) is int and 10 <= value <= 1000:
        return ((value + 5) // 10) * 10
    return default


def _scene_value(name, data):
    value = PRESETS[name]
    if int(value[:2], 16) < 139:
        return value
    # DIY uses the selected colours (up to seven), initially the Aurora palette.
    # A local client can recover these from a prior scene, not phone storage.
    previous = data.get("7")
    if isinstance(previous, str) and current_scene(previous):
        colors = previous.strip().upper()[2:]
        if re.fullmatch(r"(?:[0-9A-F]{8}FFFF){1,7}", colors) and all(
            int(colors[i : i + 4], 16) <= 360 and int(colors[i + 4 : i + 8], 16) <= 1000
            for i in range(0, len(colors), 12)
        ):
            return value + colors
    return value + "00AF02C4FFFF00E00305FFFF01140298FFFF01530268FFFF"


def scene_state(name, data, brightness=None):
    """Expected state after the panel's three writes have succeeded."""
    level = _level(data.get("4"), 700)
    if brightness is not None:
        level = max(1, round(brightness * 100 / 255)) * 10 if brightness else 0
    return {
        "1": int(level > 0),
        "2": 1,
        "7": _scene_value(name, data),
        "8": _level(data.get("8"), 500),
        "4": level,
    }
