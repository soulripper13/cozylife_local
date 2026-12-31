<div align="center">
<img src="assets/brand/logo.png" srcset="assets/brand/logo.png 1x, assets/brand/logo@2x.png 2x" alt="CozyLife Local for Home Assistant" width="600" style="max-width: 100%; height: auto; display: block; margin: 0 auto 12px;">

[![Marketplace Default](https://img.shields.io/badge/Marketplace-Default-orange?style=for-the-badge)](https://github.com/hacs/default)
[![GitHub Release](https://img.shields.io/github/release/soulripper13/cozylife_local.svg?style=for-the-badge)](https://github.com/soulripper13/cozylife_local/releases)
[![GitHub License](https://img.shields.io/github/license/soulripper13/cozylife_local.svg?style=for-the-badge)](https://github.com/soulripper13/cozylife_local/blob/main/LICENSE)
[![GitHub Issues](https://img.shields.io/github/issues/soulripper13/cozylife_local.svg?style=for-the-badge)](https://github.com/soulripper13/cozylife_local/issues)
[![GitHub Stars](https://img.shields.io/github/stars/soulripper13/cozylife_local?style=for-the-badge&logo=github)](https://github.com/soulripper13/cozylife_local/stargazers)
![Maintenance](https://img.shields.io/maintenance/yes/2026.svg?style=for-the-badge)
[![Donate on Ko-fi](https://img.shields.io/badge/Ko--fi-Donate-29ABE0?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/soulripper13)
[![Donate via PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?style=for-the-badge&logo=paypal&logoColor=white)](https://paypal.me/SKatoaroo)

<br>
  <img src="https://raw.githubusercontent.com/soulripper13/cozylife_local/main/assets/hero_banner.jpeg" alt="CozyLife Local Hero Banner" width="100%" style="max-width: 100%; height: auto;">
  <br><br>
  <strong>A premium, 100% local Home Assistant integration for CozyLife smart devices. Control your switches, lights, smart plugs, and environment sensors without any cloud dependency.</strong>
</div>

---

## Quick-Start Guide

For complete, detailed instructions on onboarding new hardware, configuring your router, and optimizing your network, read our [Comprehensive Device Setup Guide](docs/SETUP_GUIDE.md).

### Install from Marketplace

CozyLife Local is in the default Marketplace catalog.

<a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=soulripper13&repository=cozylife_local&category=integration">
  <img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open Repository in Marketplace">
</a>

1. Use the button above, or search for **CozyLife Local** in Marketplace.
2. Select **Download** and choose the version you want to install. Enable pre-releases only if you want to test one.
3. Restart Home Assistant.

### Manual installation

Download the `cozylife_local.zip` asset from the chosen GitHub release, extract it into your Home Assistant configuration directory so that `custom_components/cozylife_local/manifest.json` exists, then restart Home Assistant. Manual installation does not receive Marketplace updates automatically.

---

## Configuration

Once Marketplace has completed installation and Home Assistant has restarted:

<a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=cozylife_local">
  <img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Add Integration">
</a>

1. Navigate to `Settings` ➔ `Devices & Services`.
2. Click `+ ADD INTEGRATION` in the bottom-right.
3. Search for **"CozyLife Local"** and click to open the configuration flow.
4. Choose **Enable local network discovery** and click **Submit**. This creates the integration's one discovery controller; it has no fields.

The controller keeps one shared local UDP listener active. A supported Wi-Fi device that announces itself on UDP/6095 appears in Home Assistant's normal discovered-device card. Click **Add** to create its entry from the captured DID, PID, and IP plus the APK model catalogue DPID profile. Adding the entry does not require a synchronous TCP inventory reply; later local state and control use TCP/5555.

### Adding a Device by IP Address

UDP discovery uses broadcasts, which do not cross subnets or VLANs. If a device lives in another subnet but Home Assistant can reach it on TCP/5555, open the integration flow again (or choose it from the first menu) and select **Add a device by IP address**. With **Auto-detect**, the integration reads the device's DID, PID, and DPIDs over TCP/5555 and creates its entry; the device must be online. For a sleeping temperature/humidity sensor, pick its model instead so the entry is created without waking it. Give such devices a static IP or DHCP reservation: discovery cannot follow an address change across subnets.

When updating an existing installation, restart Home Assistant after Marketplace has installed the update. Do not remove a working CozyLife config entry merely to update it: removing an entry can discard Home Assistant's entity-registry continuity and history.

### Sleeping Environment Sensors

Battery-powered environment sensors spend most of their time asleep. CozyLife Local keeps the APK-derived local TCP status path available and records valid incoming reports; it does not claim a fixed wake or reporting interval. See the [Sleeping Battery-Powered Sensors](docs/SETUP_GUIDE.md#sleeping-battery-powered-sensors-temphumidity) section for setup details.

---

## Local network security

CozyLife devices accept unencrypted local commands on TCP port 5555 without
authentication. Anyone with network access to that port may be able to control
the device. Restrict access to trusted hosts and keep the port off the internet.
Discovery checks the UDP sender address and verifies device and product IDs
over TCP before moving a configured device. These identifiers can be imitated.

## Supported Local Capabilities

**CozyLife Local supports the APK-catalogued Wi-Fi profiles whose local DPIDs have a verified Home Assistant mapping.**

Covered profiles include switches and outlets, metered plugs, lights, fans, environment and safety sensors, supported energy-storage and gateway profiles, video-state profiles, X7 speakers, and the APK-panel-verified AI profiles. Physical device specifications still vary by manufacturer and model layout; a UDP-announcing device must also accept the documented local TCP/5555 protocol before its entities can be available. See the [APK local product coverage](docs/APK_LOCAL_PRODUCT_COVERAGE.md) for the evidence boundary and unsupported controls.

We are still looking for reports to expand coverage for:

*   Single gang wall switches & smart plugs
*   High-power/power-monitoring smart plugs and outlets
*   RGB & Tunable White lights (bulbs, ceiling fixtures, and LED strips)
*   Battery-powered smart sensors (temperature, humidity, motion, door/window, water leak)

> [!NOTE]
> If you have an unsupported device model or experience issues, follow the [Setup & Troubleshooting Guide](docs/SETUP_GUIDE.md#6-safe-diagnostics-and-device-reports). Debug output is deliberately safe to share: do not post your local IP address or device ID.

---

## Key Features

*   ⚡ **100% Local Control**: Zero reliance on the CozyLife cloud. All control commands and sensor status requests happen locally over your Wi-Fi network.
*   📶 **Powered-Device Availability**: Supported powered devices are checked locally in the background and become unavailable after a physical power cut when they no longer respond. Normal controls remain independent of that background check.
*   🔌 **Automatic Local Discovery**: One submitted CozyLife Local entry runs a shared UDP/6095 listener and sends APK-style `cmd:0` discovery broadcasts every 10 seconds. Home Assistant presents each newly announced device through its normal discovered-device card. The shared listener stops when the last device or controller entry unloads.
*   ⏱️ **Sleeping Sensor Wake Windows**: Supported sleeping temperature/humidity sensors use separate local status probes every 250 ms. This is independent of UDP discovery and is an attempt cadence—not a claim about the device's wake or reporting schedule.

Local TCP commands retain CRLF termination by default, including initial identity discovery. The `h38t1p` plug requires this delimiter for both queries and controls. The existing `Z4tRml` sensor profile uses bare JSON. This exception differs from the CozyLife app’s CRLF framing.

Temperature/humidity device options include an optional four-sample median outlier filter. Temperature radius is expressed in °C (default 2); humidity radius is in percentage points (default 10). Samples outside the radius of the preceding window median are held, but advance the raw-sample window so sustained real changes eventually become accepted. Duplicate sequence IDs and reports without sequence IDs cannot advance the window. The first valid sample initializes the filter without spike protection. Filtering is disabled by default and valid zero readings pass through. Users experiencing false zeros or other measurement spikes can enable Filter temperature and humidity outliers in the device options. Zero is treated like any other valid numeric reading. This is optional signal filtering, not an APK-defined validity rule or proof of independent physical sampling.
*   📍 **Resilient Local Addressing**: Each device exposes its local IP diagnostically, and a changed address announced over UDP is verified over TCP against the known device and product IDs before it is saved.
*   🧭 **Visible Device IP Diagnostics**: Exposes each configured device's local IP address as a diagnostic sensor in Home Assistant, making router checks and troubleshooting easier.
*   🎛️ **Multi-Gang Switch Bitmasks**: Native, low-level bitmask control on DPID 1 ensures multi-gang rockers (e.g., double or triple rocker switches) act as individual, responsive entities.
*   🧩 **Switch Option Controls**: Exposes Power-on State, LED Status, and overcurrent protection controls only where the individual device reports the required DPIDs.
*   📈 **Smart Energy Metering**: Exposes voltage, current, active power, and separate device-reported energy counters (compatible with the HA Energy Dashboard), plus supported countdown and plug option controls.
*   🔊 **Local Speaker Control**: The APK-catalogued Wi-Fi X7 speaker profiles expose local power, volume, play/pause, and Bluetooth, local-playback, or line-in source controls through one Home Assistant media player.
*   💡 **State & Color-Mode Safeguards**: Smooth transitions and automatic work-mode state preservation prevents smart lights from glitching or flashing dark blue during custom RGB commands.
*   🕒 **Light Countdowns**: Exposes validated local countdown controls on compatible bulbs.
*   🗓️ **Home Assistant Scheduling**: Use Home Assistant automations, Schedule helpers, or Timer helpers for timed control. CozyLife Local does not create a second per-device scheduler.

---

[Switches and Metered Plugs](docs/DEVICE_REFERENCE.md#switches-and-metered-plugs), [CozyLife Data Point IDs (DPIDs)](docs/DEVICE_REFERENCE.md#cozylife-data-point-ids-dpids), and related device behavior: [Device reference](docs/DEVICE_REFERENCE.md).

---

## Troubleshooting & FAQ

Please refer to the [Troubleshooting & Network Tuning Section in our Setup Guide](docs/SETUP_GUIDE.md#5-network-troubleshooting--router-tuning) if you encounter:
*   Devices repeatedly dropping offline or showing as `Unavailable`
*   Network firewall questions or router Access Point (AP) isolation settings
*   Multicast auto-discovery failures or IGMP Snooping advice
*   Missing electricity metering or power monitoring entities

---

## Contributing

We welcome contributions. Read [CONTRIBUTING.md](CONTRIBUTING.md) before proposing a catalogue mapping or a new entity. Include the integration version, product name, supported DPIDs, and safe diagnostic output; never publish a local IP address, device ID, or raw state values.

---

## Support the Project

This project is developed and maintained in spare time and is provided free to the community. Any contribution is appreciated — but never required ❤️

### Ways to Support

*   **Ko-fi**: [https://ko-fi.com/soulripper13](https://ko-fi.com/soulripper13)
*   **PayPal**: [https://paypal.me/SKatoaroo](https://paypal.me/SKatoaroo)
*   **Bitcoin (BTC)**: `bc1qvu8a9gdy3dcxa94jge7d3rd7claapsydjsjxn0`
*   **Solana (SOL)**: `4jvCR2YFQLqguoyz9qAMPzVbaEcDsG5nzRHFG8SeaeBK`

Thank you for being part of the CozyLife Local community!