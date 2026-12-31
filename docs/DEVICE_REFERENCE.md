# CozyLife Local: Device Reference

## Switches and Metered Plugs

### Wall Switches

Multi-gang wall switches use `DPID 1` as a bitmask. Home Assistant exposes each gang as its own switch entity while preserving one local device connection.

When a wall switch reports the required option DPIDs, CozyLife Local exposes:

*   **Power-on State** (`DPID 18`)
*   **LED Status** (`DPID 19`)

Supported Wi-Fi home-appliance profiles use the same documented `DPID 1`
power control and are shown as a generic Home Assistant switch rather than as
an invented appliance type.

### Metered Smart Plugs

Metered plugs expose outlet control plus electricity sensors:

*   **Energy** (`DPID 26`) and **Total energy** (`DPID 42`) independently, when reported, as kWh using `/1000`. Their reset behavior is device-specific.
*   **Current** (`DPID 27`) as raw mA
*   **Power** (`DPID 28`) as raw W
*   **Voltage** (`DPID 29`) as raw V

Compatible plugs can also expose:

*   **Countdown** (`DPID 2`)
*   **Power-on State** (`DPID 18`)
*   **LED Status** (`DPID 19`)
*   **Overcurrent Protection** (`DPID 32`)

### Scheduling

Use Home Assistant automations, Schedule helpers, or Timer helpers for recurring and one-time control. CozyLife Local does not create per-device schedule entities or write to/clear the CozyLife app's native DPID 3 timer records. Timers configured in the CozyLife app are left unchanged.

### Smart Lights

Compatible smart bulbs and light strips expose local light controls plus:

*   **Countdown** (`DPID 13`) exposed as the same seconds-based countdown number pattern used by compatible plugs
*   **Power-off Memory** (`DPID 9`) as a configuration switch where reported
*   **Light effects** depend on the device panel. Compatible RGB lights offer Gradient, Jump, Breathing and Strobe with seven palettes. Some bulbs also offer Good night, Reading, Work and Relax. DreamColor strips and matrix lights use numbered device presets.
*   **Scene colours** on p2z7xn, wdtBp4 and nCTuOD are independent of static colour controls. Choose Gradient, Jump, Breathing or Strobe with one, three or seven colours. For custom two-colour scenes, the first colour repeats in the third slot.
*   **Strip presets** include 15 HDMI scenes (p5kz3r, d95f60, MIjZn9), 18 RGBW scenes (ldk0Pt, ZsoddG, 5D9fVj) and 19 scenes on x7pywp. HDMI movie speed is separate from scene speed. The Oohd8O rhythm strip repeats the first colour of two-colour palettes to fit its three-colour setting.
*   **Symphony strip** (SMyw4R) offers 138 named scenes and 13 DIY effects. DIY effects reuse colours from the last reported scene when available, otherwise they use the app’s default Aurora palette. Phone-saved edits are local to the app.
*   **Effect speed** is shown as a percentage (1–100%). Changing brightness alone keeps the active effect on supported lights.
*   **Work mode**, **Music effect** and **Microphone sensitivity** (1–10) depend on the model. Music uses the device microphone. The integration does not stream audio from a phone.
*   **Power-on state** (Always on, Previous state or Always off) and **RGB order** appear as configuration selects on compatible lights.
*   **`cozylife_local.set_scene`** sends a custom palette to compatible RGB lights. Supply a rhythm, one to seven hex colours and optionally the device speed (10–1000). Palettes of four to six colours repeat to fill seven slots. For numbered presets and Symphony scenes, use the light's effect selector instead. See the [custom palette example](SETUP_GUIDE.md#custom-colour-palettes).

The two APK-panel-verified AI-lamp profiles use this same local light entity.

### Fans

Verified Wi-Fi tower-fan profiles create one native Home Assistant fan entity. Other motor products, including curtains, are not exposed as fans. Existing entries for an unsupported motor are retained, but their old fan controls are no longer loaded.

*   **Power** (`DPID 1`)
*   **Speed** using percentage (`DPID 4`) or three levels (`DPID 9`). Gear-only DPID 16 has no verified scale.
*   **Wind Mode** (`DPID 11`) when reported, including Normal, Natural, Sleep, Forest, Maternal and infant, and AI smart

Turn-on actions apply any requested percentage and wind mode. Setting a speed sends an explicit power-on command; percentage zero turns the fan off. Normal is manual speed control and is reported without an active preset.

### Sensors and Safety Devices

Supported Wi-Fi sensor profiles expose only their documented local DPIDs:

*   **Temperature**, **Humidity**, and **Battery** (`DPID 8`, `4`, and `9`)
*   **Contact** (`DPID 7`), **Motion** (`DPID 6`), and **Moisture / Water Leak** (`DPID 10`) binary sensors where supported by the profile
*   Wi-Fi multi-sensors combine the relevant temperature, humidity, battery, contact, and motion entities

Battery-only reports update the battery entity without generating temperature or humidity samples. Restored sensor values retain their native units. Older saved temperature states in Fahrenheit or Kelvin are converted to Celsius before use; values with unknown units are left unrestored until a valid report arrives.

### Energy Storage and Gateways

Supported energy-storage profiles expose the telemetry they advertise:

*   **Battery Status**, **Battery**, **Battery Temperature**, **Fault Code**, and remaining usable/charging time
*   **Total** and per-branch **Input/Output Power** sensors
*   One **Output** switch for each documented output channel; an unknown bitmask never creates guessed channels

Supported Wi-Fi gateway profiles expose **Discovery Mode** as a configuration switch when `DPID 2` is present.

### Doorbells, Speakers, and AI Profiles

Supported local video-state profiles expose **Call Active**, **Battery**, **Low Battery**, and **Motion** only where their documented DPIDs are advertised. Video streaming and lock control are not exposed.

The two APK-panel-verified X7 Wi-Fi speaker profiles create a Home Assistant media player with **Power**, **Volume**, **Play/Pause**, and **Bluetooth**, **Local Playback**, or **Line-in** source selection. This is local media control, not voice-assistant support.

The panel-verified S3 profile exposes an **Expression** select with Happy, Sad, Disappointed, Angry, and Surprised. Conversation controls are not exposed.

---

## CozyLife Data Point IDs (DPIDs)

CozyLife devices report their functionalities via standard Data Point IDs (DPIDs). Below is a quick-reference mapping of known features exposed by this integration:

| DPID | Target Function | Description |
|------|-----------------|-------------|
| `1` | Power / Switch Bitmask | Master light power, plug power, or multi-gang rocker state bitmask. |
| `2` | Work Mode / Plug Countdown | Light profile settings on bulbs or the countdown control on compatible plugs. |
| `3` | Color Temperature / App Timer Records | White-light warmth on compatible lights; native timer records managed by the CozyLife app on compatible plugs. |
| `4` | Brightness / Humidity | Light intensity scaling on compatible lights or relative humidity on sensors. |
| `5` | Hue | 360-degree color hue control on addressable RGB lights. |
| `6` | Saturation | Color saturation percentage on RGB lights. |
| `7` | Contact | Door/window magnetic contact sensor state. |
| `8` | Temperature | Temperature sensor data in Celsius. |
| `9` | Battery Level | Exposes remaining battery charge on supported portable sensors. |
| `10` | Moisture Status | Water-leak detection and alarm sensor. |
| `13` | Light Countdown | Countdown seconds on compatible lights. |
| `18` | Power-on State | Relay restore behavior after power loss on compatible plugs and wall switches. |
| `19` | LED Status | Indicator LED behavior on compatible plugs and wall switches. |
| `26` | Energy | Independently reported energy counter on compatible metered plugs. |
| `42` | Total Energy Consumption (kWh)| Exposes total energy consumption, fully compatible with HA Energy Dashboard. |
| `27` | Active Current (mA) | Live electrical current monitoring. |
| `28` | Active Power (W) | Live active load power monitoring. |
| `29` | Line Voltage (V) | Live grid voltage monitoring. |
| `32` | Overcurrent Protection | Config switch for compatible metered plugs. |
| `72` | Timer Status | Timer or last-off status on compatible plugs. |