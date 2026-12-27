# APK local product coverage

This integration uses the bundled CozyLife APK catalogue (`model.json`) as the
product inventory. A catalogue entry is eligible for local support only when
the APK marks it as Wi-Fi (`net: "02"`) and there is evidence for the DPID
meaning and a safe Home Assistant entity mapping.

New discovery entries require the Wi-Fi marker. Existing entries retain the
legacy classifier for compatibility with older or incomplete catalogue data. Motor
category alone does not establish fan support. Only the verified Wi-Fi fan PIDs
`Sbvq82`, `tG3wzK`, `blEGaW`, and `tJzvPV` create a fan. The legacy
`t2mpd2` curtain profile keeps its saved entry and registry IDs, but no longer
loads fan controls. A setup warning identifies the unsupported motor profile.

For the retained door-contact panel, DPID 7 reports open/closed and
DPID 9 reports charge in tenths of a percent. These contact profiles
expose a battery diagnostic when the device advertises DPID 9.

## Adding products

Add new products through a reviewed pull request after verifying them
against a newer CozyLife APK. Confirm the product ID, Wi-Fi transport,
and the panel's DPID read and write behavior for the proposed entities.

## Implemented local families

| APK family | Local entity coverage | Evidence |
| --- | --- | --- |
| Electrical | Relay/outlet switching, metering, and documented plug options | APK catalogue and `electrician_en.md` |
| Light | On/off, brightness, colour, colour temperature, countdown, power-off memory and panel-specific effects and settings | APK light transport and `light_en.md` |
| Motor | Native fan power, percentage and three-level speeds, and wind modes | APK catalogue and `motor_en.md` |
| Sensor | Temperature, humidity, battery, contact, water leak, and the Wi-Fi multi-sensor's motion/contact profile | APK catalogue and `sensor_en.md` |
| Home appliance | Documented DPID-1 `switch_power` as a generic switch | APK catalogue and `appliance_en.md` |
| Energy storage | Battery status, battery level/temperature, total and documented branch input/output power, remaining times, fault code, and documented branch-output switches when advertised | APK catalogue and `battery_en.md` |
| Gateway | Documented discovery-mode configuration switch | APK catalogue and `gateway_en.md` |
| Video intercom/doorbell | Reported active-call, battery, low-battery, and motion state when the documented video profile is advertised | CozyLife video project and `doorbell_en.md` |
| Smart speaker | X7 power, volume, play/pause, and Bluetooth/local/line-in source selection | Downloaded CozyLife X7 panel |
| AI lamp | On/off and brightness for the two Wi-Fi AI-lamp profiles | Downloaded CozyLife AI-lamp panel |
| AI companion | S3 expression selection (happy, sad, disappointed, angry, surprised) | Downloaded CozyLife S3 panel |

## Deliberately not guessed

- A Wi-Fi entry with no usable DPID cannot provide a reliable entity merely
  because it appears in the APK catalogue.
- DIY/passthrough products advertise DPID 51 as an opaque JSON configuration
  payload. There is no schema in the APK or published DPID documentation, so
  the integration must not expose an unsafe free-form control.
- Lock-only products commonly advertise only DPID 101. DPID 101 is documented
  as a call-state event for the video protocol, not as an unlock command.
  Lock actuation and video streaming stay out of scope until their local
  encrypted/session protocol is independently verified.
- AI conversation products, other than the two mapped AI-lamp profiles,
  remain in the evidence-gathering queue. Their
  201--203 DPID controls are not mapped in the APK resources or CozyLife's
  published DPID documentation yet. Once recovered from their panel source,
  the integration will add only entities that match verified local behavior.

## Partial reports and native sensor state

The APK's temperature/humidity panel `2023120210160168` reads DPIDs 4, 8,
and 9 independently. A battery-only report updates charge without advancing
temperature or humidity report timestamps. The optional measurement filter
continues to require nonduplicate sequence IDs for measurements; independent
battery reports do not consume a measurement sequence ID.

Home Assistant stores sensor values through `RestoreSensor`. Native values
take precedence over the older saved display state. Legacy Fahrenheit and
Kelvin temperatures are converted to Celsius, and restoration preserves the
existing entity IDs.

Supplementary powered-device reads are bounded to one task per properties
refresh for both lights and plugs. The task keeps light countdown separate
from optional settings, with the existing grouped-read fallback and rotation.
Late fragments continue to merge without starting another task.

Conventional static light profiles with retained panel handlers send 65535
for inactive colour/white channels. The handlers in `2020101401110009`
(`onGetHSL`) and related conventional panels define this envelope.
On `v3sjfa` variants exposing DPID 3, the DreamColor white handler also
invalidates hue and saturation; its packed-colour command remains DPID 16
plus mode 0. Unknown profiles and
other packed-colour implementations retain their existing command format.

## Product-audit boundary

Catalogue additions require manual review against a newer CozyLife APK. A profile
is supported only where the current catalogue, APK/panel evidence, and local
entity mapping agree. Catalogue refreshes do not automatically add entities.

The current evidence boundary is:

- Electrical, lights, motors, home appliances, sensors, energy storage,
  gateways, verified video-state profiles, X7 speakers, the two AI-lamp
  profiles, and the S3 expression profile have the mappings described above.
- DIY/passthrough DPID 51 payloads, lock actuation, video streaming, and
  untraced AI conversation controls remain deliberately unsupported.
- A catalogue entry that is marked Wi-Fi is still not enough to expose an
  entity: its DPID meaning and local behavior must be independently verified.

## Powered-metering compatibility invariant

The APK establishes `cmd:2, attr:[0]` as the powered-product state request,
but a successful response may be partial.  A transport change is incomplete
unless it preserves all of the following:

- Keep previously received DPID state when a later listener report is partial.
- Build every known product's capability inventory by merging observed/cached
  DPIDs with its verified APK catalogue profile. This happens at device
  inventory time, before platform setup, so old config entries and new
  discovery entries expose the same supported entity set.
- For a supported plug, request only the catalogue-advertised metering and
  option DPIDs omitted from the `attr:[0]` report. Do not treat a successful
  `res:0` as proof that every advertised DPID was returned.
- Retain the complete fallback policy for currently exposed powered entities:
  power-on state, LED status, overcurrent protection, Current, timer status,
  Voltage, and light countdown.
- Expose DPID 26 (**Energy**) independently from DPID 42 (**Total energy**)
  when both are advertised; neither entity may suppress the other.
- Before release, compare the powered-device DPID and fallback path against
  the last known working implementation (1.0.16), and test a partial response
  that omits DPID 27 (Current) and DPID 29 (Voltage).

This is an evidence-preservation rule, not a product-specific workaround: the
fallback is limited to DPIDs already advertised by the local product catalogue.

### 1.0.16 powered-path preservation audit

| Retained entity family | Targeted fallback DPIDs |
| --- | --- |
| Switch configuration | 18 power-on state, 19 LED status, 32 overcurrent protection |
| Plug telemetry/options | 27 Current, 29 Voltage, 72 timer status |
| Light configuration | 13 countdown |

The CozyLife app uses DPID 3 for its native timer records on compatible plugs.
CozyLife Local intentionally leaves those records untouched; Home Assistant
automations, Schedule helpers, and Timer helpers are the supported scheduling
path.

## Transport rule

The APK uses `cmd:2, attr:[1]` for sleeping-sensor status checks and
`cmd:2, attr:[0]` for a powered product's complete property state. The
integration preserves that split: high-frequency waking-sensor probes never
become a polling scheme for powered products.


## Local lighting effects

CozyLife 1.21.19 uses different scene pickers for devices with overlapping
DPID lists. The integration uses the panel references in the model catalogue
and the device inventory together. DPID 7 alone cannot select a protocol.

| Panel or device | Local behavior |
| --- | --- |
| Music Rhythm Light Strip `d50v0i` (2021121015310059) | Rafael Abrantes verified the compact DPID 7 format and DPID 44 on firmware 1.0.8 in [#135](https://github.com/soulripper13/cozylife_local/pull/135). The panel also reads and writes 44 as power-on state. |
| Conventional RGB panels | Read compact and zero-padded scenes. Send power, scene mode, DPID 7 and speed where supported. Older brightness-aware panels include the current brightness when known. |
| 2021030515410003 | White scenes pair two temperature slots with brightness. Reading and Relax use the same temperature and different brightness. |
| DreamColor, tree and floor panels | Use the panel's DPID 19 preset indices. Selecting a preset does not overwrite DPID 18 custom scene data. |
| Rhythm strip `p2z7xn` (2021121015310059) and lights `wdtBp4`, `nCTuOD` (2020101401110009) | The 12 picker slots use power, mode 1, an 86-character DPID 7 palette and DPID 8 speed. The first byte identifies the slot even after colour edits. Static hue and saturation are independent. |
| HDMI (2022010814440069) | DPID 19 indices 40–54. DPID 8 controls movies, so there is no scene-speed slider. |
| RGBW (2023050816540130) and ceiling (2021101811130046) | DPID 19 indices 20–37, plus 44 on the ceiling panel. Existing tree mappings take priority. |
| Rhythm (2024071616460191) | Padded DPID 7 with one, three or seven colours and DPID 8 speed. Two colours expand to three by repeating the first. |
| Symphony (2026092310000000, downloaded panel) | Read DPID 7 as a numeric ID or a hex prefix in scene mode. Send scene, speed and brightness as separate acknowledged writes in that order. The first 138 presets use panel defaults. IDs 139–151 use up to seven colours. |
| Matrix `kHap0G` (2022011014060070) | The ten panel buttons use indices 60–69 on DPID 19, even though the catalogue omits 19. |
| Music and calibration | Conventional music panels pair 15 or 10 with mode 2 and RGB order with mode 0. Indexed panels use a separate sensitivity control. Floor panels remap music values 1 and 2 to 4 and 5. |

The light speed number converts the device value to percent by dividing by ten.
The custom scene action keeps its raw speed field. Countdown reads run separately
from optional lighting queries. If a grouped query fails on an open connection,
later reads rotate through individual fields. Unverified panels need a matching
app handler or local command and readback evidence before enabling effects.


### Lighting panels that still need evidence

The following products have no verified local scene command in the retained
CozyLife 1.21.19 panels or the available downloaded panels.

| Models | Evidence needed |
| --- | --- |
| `14h5k5`, `kpa8Ya` | Panel 2023031413530120 uses the white-light branch of 2021030914310005. It queries scene fields but the scene selection and readback route is inactive. Verify that the device offers a scene picker and capture a selection and its report. |
| `y1vu5q`, `g4jw8f` | The catalogue has no control panel link. Identify the active panel or capture the local command and report. |
| `s69j88`, `n8dom3`, `YuPVKh`, `bCWPlt`, `SbhFMn`, `fQmW2M`, `HvsMi2`, `2wzwCL` | The listed control panels are missing. Verify the effect field, encoding, mode and companion writes from the panel or a device capture. |

The vendor lists `BGEMRC` under lighting but identifies it as a universal IR
remote. Its panel (2023063011130139) is missing. Discovery skips this model
until its local controls can be verified.
