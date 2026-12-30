# Blackmagic SmartView / SmartScope / Audio Monitor for Home Assistant

⭐ **Using or liking this integration? Give it a star on [GitHub](https://github.com/Videobarista/blackmagic-smartview-ha)**, it helps others find it.

[![Ruff](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/ruff.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/ruff.yml)
[![Hassfest](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/hassfest.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/hassfest.yml)
[![HACS](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/hacs.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/hacs.yml)
[![CodeQL](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/codeql.yml)
[![Tests](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/tests.yml)
[![Quality scale: Gold (aligned)](https://img.shields.io/badge/quality%20scale-Gold%20%28aligned%29-ffd700.svg)](#quality-scale)
[![Local only](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/local-only.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-smartview-ha/actions/workflows/local-only.yml)
[![IoT class](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FVideobarista%2Fblackmagic-smartview-ha%2Fmain%2Fcustom_components%2Fblackmagic_smartview%2Fmanifest.json&query=%24.iot_class&label=IoT%20class&color=41BDF5)](#local-only)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/Videobarista/blackmagic-smartview-ha?sort=semver)](https://github.com/Videobarista/blackmagic-smartview-ha/releases)

<!-- ha-marketplace:exclude-start -->
[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Videobarista&repository=blackmagic-smartview-ha&category=integration)
<!-- ha-marketplace:exclude-end -->

Home Assistant custom integration for Blackmagic Design SmartView and
SmartScope monitors (SmartView Ethernet Protocol, TCP port 9992) and the
Blackmagic Audio Monitor 12G (Audio Monitor Ethernet Protocol, TCP port 9996).
Both device families speak the same text protocol; the integration detects
which one it is talking to.

Switch the tally border from an automation, put a waveform on the left screen
and a vectorscope on the right when the show starts, follow the volume knob of
the Audio Monitor live, and see at a glance when a monitor in the rack is off.

## Supported devices

| Device | Protocol | Port | Status |
| --- | --- | --- | --- |
| SmartScope Duo 4K | SmartView 1.3 | 9992 | tested |
| Audio Monitor 12G | Audio Monitor 1.0 | 9996 | tested |
| SmartView Duo, SmartView HD, SmartView 4K | SmartView | 9992 | same protocol, expected to work |
| Audio Monitor 12G G3 | Audio Monitor 1.4 | 9996 | same protocol, expected to work |

The integration only creates the entities a device supports: it looks at what
the device reports and at what its model is known to support. Other Blackmagic
devices (HyperDeck, Videohub, ATEM, cameras, Teranex) use other protocols and
are not supported here.

## Use cases

- **Tally**: light the border of the monitor that shows the camera that is live
  or recording, in red, green, blue or white.
- **Show presets**: one script sets the scopes, audio channels and brightness of
  every monitor for a show, a grade or a QC session.
- **Audio**: mute the Audio Monitor during a call, pick the input, or follow the
  front-panel volume knob in a dashboard.
- **Studio overview**: a Connection sensor per device shows what is switched on;
  dim the monitors when the studio is empty.
- **Rack work**: the identify button shows a white border for 15 seconds, so you
  find the right monitor.

<!-- ha-marketplace:exclude-start -->
## Installation

HACS → Custom repositories → add this repository URL → category
**Integration** → install → restart Home Assistant. Then add a device in one of
the two ways below.
<!-- ha-marketplace:exclude-end -->

## Adding a device

### Automatic discovery

SmartView and SmartScope monitors announce themselves on the network (mDNS,
`_blackmagic._tcp`). Home Assistant shows them under Settings → Devices &
services → **Discovered**: click **Add** and confirm. The monitor announces a
fixed ID, so Home Assistant recognises it, also when it gets a new IP address
from DHCP. An Audio Monitor is added by hand.

### Adding by hand

Settings → Devices & services → Add integration → *Blackmagic SmartView /
SmartScope / Audio Monitor*.

| Field | What to enter |
| --- | --- |
| Host | IP address or host name of the device, without `http://`, a path or a port. A fixed IP address or DHCP reservation is recommended. |
| Device | *Detect automatically* (default) tries 9992 (SmartView, SmartScope) and then 9996 (Audio Monitor). Pick *SmartView / SmartScope (port 9992)* or *Audio Monitor (port 9996)* to look for one type only. |

The device must answer before it is added; the model, name and number of
monitors are read from it.

## Configuration options

There are no options to set after adding the device: everything the device
offers is an entity. To change the address, use **Reconfigure** (below).

## Changing the IP address

Settings → Devices & services → *Blackmagic SmartView / SmartScope / Audio
Monitor* → three-dot menu on the entry → **Reconfigure** and enter the new address.
The device type and port stay the same. The new address is only saved once
the device answers on it. Entities, history, dashboards and
automations all stay as they are.

A discovered SmartView or SmartScope is followed to a new address by itself.
An Audio Monitor is recognised by its Unique ID: reconfigure refuses an address
where a different device answers, and adding an Audio Monitor that is already
set up, at its new address, simply updates the address of the existing entry.

Giving each device a DHCP reservation saves you from doing any of this.

## How data is updated

Local push. The device sends a full state dump on connect and pushes changes
after that. The integration holds one persistent connection and never polls.
Changes made elsewhere (front panel, Blackmagic setup software, a hard-wired
tally) show up in Home Assistant at once.

What the SmartScope Duo 4K does in practice, and how the integration deals
with it:

- It acknowledges a setting (`ACK`) but does not report the new value back to
  the client that changed it. The integration therefore shows an acknowledged
  setting straight away. Anything the device reports later still wins.
- It does not support a protocol keep-alive (`PING` is answered with a syntax
  error). A switched-off monitor is detected with TCP keepalive instead.
- It answers every setting with `ACK`. No answer within three seconds means the
  monitor is not reachable, and Home Assistant shows an error instead of
  pretending the setting was applied.
- Right after a connection closes, for example while the integration reloads,
  it can refuse a new connection for a moment. The integration retries a few
  times before giving up, and then keeps retrying in the background.

What the Audio Monitor 12G does in practice:

- It pushes every change, including the volume knob and the buttons on the
  front panel, so Home Assistant always follows the device.
- It acknowledges an invalid value (`ACK`) and then reports its real, unchanged
  state. The integration therefore never assumes: after each setting it asks
  the device for the current state and shows what the device reports.
- Its Unique ID is used to recognise it, so a new IP address does not make it a
  different device.

## When the device is switched off

Switching off the studio is a normal situation, not an error:

- Short network hiccups are ignored. Only when the device has not answered for
  about a minute is it considered offline.
- Then the **Connection** sensor turns off and all other entities become
  unavailable. One line is logged at info level, and one more when the device
  is back; nothing is logged as a warning or error.
- The integration keeps trying to reconnect in the background, at most once a
  minute, and picks the device up by itself when it comes back.
- Home Assistant also starts normally while the device is off. Its type, model
  and number of monitors are remembered from the last connection, so all
  entities are there, just unavailable until the device is reachable.

## Supported functions

A control only becomes usable once the device has reported its current value,
so nothing is changed from a setting Home Assistant does not know. Until then
it shows as unavailable. A value the device reports in a form the integration
does not recognise (for example a scope mode of newer firmware) is shown as
unknown, never as a made-up value.

### SmartView and SmartScope

Each LCD is a monitor: **A** (left) and **B** (right) on a Duo.

Per monitor:

| Entity | Type | Models |
| --- | --- | --- |
| Monitor A scope | select | SmartScope Duo 4K |
| Monitor A audio channels | select | SmartScope Duo 4K |
| Monitor A tally | switch | all |
| Monitor A tally color | select | all |
| Monitor A brightness | number (0–255) | all |
| Monitor A contrast, saturation | number (0–255, 127 = neutral) | not SmartView 4K |
| Monitor A SD aspect ratio | select (16:9 / 4:3) | Duo, HD, SmartScope |
| Monitor A LUT, input | select | SmartView 4K |
| Monitor A identify | button | all |

Scope options: picture (video monitor), waveform (luma), vectorscope 100% and
75%, RGB parade, YUV parade, histogram, audio dBFS and audio dBVU. The audio
channels select picks the pair shown on the audio meters (1 & 2 up to 15 & 16).

For the device:

| Entity | Type |
| --- | --- |
| Connection | binary sensor (stays available when the monitor is off) |
| DHCP, Mounted inverted | binary sensor |
| IP address (netmask, gateway and static settings as attributes) | sensor |
| Model, Protocol version | sensor |
| Hostname (disabled by default: it contains the MAC address) | sensor |
| Device name | text |

### Audio Monitor

| Entity | Type |
| --- | --- |
| Speaker volume | number (0–255, as the device uses) |
| Headphone volume (disabled by default, see below) | number (0–255) |
| Mute | switch |
| Input | select |
| Meter | select |
| Solo | select (off, left, right) |
| Device name | text |
| Connection | binary sensor (stays available when the device is off) |
| DHCP | binary sensor |
| IP address (subnet, gateway and static settings as attributes) | sensor |
| Model, Protocol version | sensor |
| Audio delay, SDI output level | sensor, only on devices that report them (protocol 1.4) |

Input options: SDI stereo pairs 1-2 up to 63-64, XLR AES/EBU, XLR analog and
RCA, as the device lists them; devices with ST 2110 also offer the ST 2110
pairs. Meter options: VU and PPM EBU/BBC with a -20 or -18 dBFS reference, and
EBU loudness on the +9 or +18 scale.

The volume knob, mute and solo on the front panel are followed live.

**Headphone volume is disabled by default.** On an Audio Monitor 12G with
protocol 1.0 and no headphones connected, a headphone volume command changed
the *speaker* volume instead (the front-panel knob also controls whichever
output is in use). To avoid a sudden loud speaker, enable the entity only if
you use headphones: Settings → Devices & services → the device → *Headphone
volume* → enable.

### Tally

The **tally** switch shows or hides the soft tally border. Switching it on uses
the last colour that was active on that monitor, red by default. Pick the colour
with **tally color**: red, green, blue, white or none.

A tally signal on the DB-9 port always overrides the soft tally. The switch then
follows what is actually on screen.

### Identify

Shows a white border around the picture for 15 seconds, to find the right
monitor in a rack. It temporarily overrides any tally border.

### Renaming the device

Names are up to 64 printable characters; line breaks are refused.

Renaming a SmartView or SmartScope makes it restart its network and advertise
the new name. The connection drops for a moment and the integration reconnects
by itself. A new rename is refused for 30 seconds, while the monitor restarts
its network. Renaming an Audio Monitor (its *Label*) takes effect at once.

### Network settings

DHCP and static IP are shown, not changed. One wrong value would make the
device unreachable from Home Assistant, so change them in Blackmagic SmartView
Setup or Blackmagic Audio Monitor Setup instead. (The Audio Monitor only allows
that over USB anyway.)

## Examples

Entity IDs start with the device name your monitor reports, so yours may differ.
The entities in the triggers (a recording camera, a studio occupancy sensor)
stand for whatever you have.

Tally on monitor A while a camera records:

```yaml
automation:
  - alias: "Tally follows recording"
    triggers:
      - trigger: state
        entity_id: switch.pyxis_6k_record
        to: ["on", "off"]
    actions:
      - action: "switch.turn_{{ trigger.to_state.state }}"
        target:
          entity_id: switch.smartscope_duo_monitor_a_tally
```

Scopes for a grading session, from one script:

```yaml
script:
  grading_scopes:
    alias: "Grading scopes"
    sequence:
      - action: select.select_option
        target:
          entity_id: select.smartscope_duo_monitor_a_scope
        data:
          option: waveform_luma
      - action: select.select_option
        target:
          entity_id: select.smartscope_duo_monitor_b_scope
        data:
          option: parade_rgb
      - action: select.select_option
        target:
          entity_id: select.smartscope_duo_monitor_b_tally_color
        data:
          option: green
```

Dim both monitors when the studio is empty:

```yaml
automation:
  - alias: "Dim monitors when the studio is empty"
    triggers:
      - trigger: state
        entity_id: binary_sensor.studio_occupancy
        to: "off"
        for: "00:15:00"
    actions:
      - action: number.set_value
        target:
          entity_id:
            - number.smartscope_duo_monitor_a_brightness
            - number.smartscope_duo_monitor_b_brightness
        data:
          value: 40
```

Set the Audio Monitor volume, or mute it:

```yaml
action: number.set_value
target:
  entity_id: number.studio_audio_monitor_speaker_volume
data:
  value: 120
```

```yaml
action: switch.turn_on
target:
  entity_id: switch.studio_audio_monitor_mute
```

A notification when a monitor goes offline during the day:

```yaml
automation:
  - alias: "SmartScope offline"
    triggers:
      - trigger: state
        entity_id: binary_sensor.smartscope_duo_connection
        to: "off"
    conditions:
      - condition: time
        after: "09:00:00"
        before: "18:00:00"
    actions:
      - action: notify.notify
        data:
          message: "The SmartScope is not reachable."
```

## Known limitations

- **No authentication.** Neither protocol has a password or encryption; see
  [Security](#security).
- **One extra connection.** The devices accept few connections at once. With
  Blackmagic's setup software also connected, a new connection can be refused
  for a moment; the integration retries by itself.
- **SmartView settings are not echoed.** A SmartView does not report a change
  back to the client that made it, so an acknowledged setting is shown straight
  away (see [How data is updated](#how-data-is-updated)).
- **Hard-wired tally wins.** A tally signal on the DB-9 port overrides the soft
  tally border; the switch then shows what is on screen.
- **Renaming restarts a SmartView's network.** The connection drops briefly and
  a new rename is refused for 30 seconds.
- **Network settings are read-only.** DHCP and static IP are shown, not changed.
- **Headphone volume** is disabled by default; on an Audio Monitor 12G with
  protocol 1.0 it changed the speaker volume when no headphones were connected.
- **Audio delay and SDI output level** only exist on Audio Monitors that report
  them (protocol 1.4).
- **The Audio Monitor is not discovered automatically**; add it by IP address.
- **Discovery does not cross VLANs** without an mDNS reflector.
- **Up to eight monitors** (A to H) per SmartView; more is not read.

## Troubleshooting

**Cannot connect when adding.** Check the IP address (it is shown on the
device's LCD or in Blackmagic SmartView Setup / Audio Monitor Setup), and that
Home Assistant can reach TCP 9992 (SmartView, SmartScope) or 9996 (Audio
Monitor): a firewall between VLANs is the usual cause. Close Blackmagic's setup
software if it is connected, and try again.

**Not discovered.** Discovery needs the monitor and Home Assistant in the same
network (or an mDNS reflector). A monitor that is already set up, or ignored, is
not offered again. Adding by IP address always works.

**All entities unavailable.** The **Connection** sensor shows whether the
device is reachable. A switched-off device is picked up again by itself. If the
IP address changed, use **Reconfigure**, or give the device a DHCP reservation.

**"The device rejected this setting".** The model or firmware does not support
that value; the entity stays as the device reports it.

**"The SmartView is still restarting its network".** Wait the number of seconds
shown, then rename again.

**Debug logging.** Add this to `configuration.yaml` to see the protocol
traffic:

```yaml
logger:
  logs:
    custom_components.blackmagic_smartview: debug
```

**Download diagnostics** on the integration entry shows the full state dump the
device sends, including fields this integration does not use yet. IP addresses
and the hostname are redacted and MAC addresses are masked, so the file can be
attached to a public issue. Debug logs mask MAC addresses too.

## Brand images

The integration ships its own icon in
`custom_components/blackmagic_smartview/brand/`, which Home Assistant 2026.3
and later picks up automatically. It is an original, generic design (a dual
monitor showing a waveform and a tally border), not the Blackmagic Design logo.
Replace `icon.png` (256x256) and `icon@2x.png` (512x512) with your own artwork
if you prefer, then restart Home Assistant. That folder may only hold the image
files Home Assistant uses; the requirements are in
[`Brand/README.md`](Brand/README.md).

## Removal

Settings → Devices & services → *Blackmagic SmartView / SmartScope / Audio
Monitor* → three-dot menu on the entry → **Delete**. To remove the code as
well, uninstall the repository in HACS and restart Home Assistant. Nothing is
changed on the device itself.

## Security

Neither protocol has authentication or encryption: anyone who can reach TCP
port 9992 (SmartView, SmartScope) or 9996 (Audio Monitor) can change tally,
scopes, picture and audio settings, rename the device, or change a SmartView's
network settings. **The network is the real protection.**

Recommended network setup:

- Put the devices in an AV or management VLAN, each with a DHCP reservation.
- Firewall: allow only Home Assistant (and the computer running the Blackmagic
  setup utility) to reach them on TCP 9992 and 9996; block everything else into
  that VLAN.
- Block internet access for the devices. They do not need any.
- No port forwarding and no UPnP.
- Discovery uses mDNS. Across VLANs it needs an mDNS reflector; entering the IP
  address by hand works just as well.

What the integration adds itself:

- Values never contain line breaks or control characters, so a name or setting
  can never add commands (no command injection). Host names are validated.
- Data from the device is treated as untrusted: line length, block size,
  number of blocks, number of monitors (A to H) and value length are limited, so
  a faulty or malicious device cannot make memory grow.
- Updates pushed by the device are bundled to at most ten per second (turning
  the Audio Monitor's volume knob sends about ten per second), and an error in
  one entity never breaks the connection.
- One connection, commands one at a time, reconnects with back-off: the
  integration never floods the device.
- The hostname and the Audio Monitor's Unique ID contain the MAC address; both
  are masked in debug logs and redacted in diagnostics.
- No listening ports, no external Python packages, nothing stored but host,
  port and the device type, model, name and monitor count for offline starts.
- CI runs with read-only permissions; GitHub's own actions are pinned to commit
  hashes and kept current by Dependabot.

See [SECURITY.md](SECURITY.md) to report a vulnerability.

## Local only

The integration only talks to your device, never to the internet or any other
service. Two automated checks back the **Local only** badge:

- `scripts/check_local_only.py` (the badge's workflow) reads the manifest and
  the code: local IoT class, no dependencies, no extra Python packages, no
  HTTP, no listeners or webhooks, no external programs, connections only from
  `client.py` with the configured address, and no hard-coded internet
  addresses. One narrow exception is written out in the script: `client.py`
  reads TCP keepalive constants from Python's `socket` module, so a switched-off
  device is noticed; nothing else may be used from it.
- The tests run the real client against simulated devices and record every
  connection during the config flow (manual and discovery), setup, pushed
  updates, a reconnect and commands. All of them go to the configured address
  and port; anything else is refused, and UDP is not used at all.

What goes over the network: one TCP connection to the device (9992 or 9996).
When you let the config flow detect the device, it tries those two ports on the
address you entered, and from then on only the one that answered. Discovery
uses Home Assistant's own mDNS listener; the integration opens nothing for it.
If you enter a host name instead of an IP address, your system resolves it
through its normal DNS.

The **IoT class** badge shows the class declared in the manifest
(`local_push`: the device pushes changes over the local network).

This covers the integration itself; what Home Assistant does (for example its
optional analytics) is up to your Home Assistant settings.

## Quality scale

Aligned with the Home Assistant quality scale: **Gold**. Home Assistant only
grades core integrations, so this is a self-assessment, recorded rule by rule
in [`quality_scale.yaml`](custom_components/blackmagic_smartview/quality_scale.yaml).
Every Bronze, Silver and Gold rule is either done or exempt with a reason.

Exempt, and why:

- *test-before-setup*: that rule wants setup to fail when the device cannot be
  reached, which would turn every switched-off studio into a "Failed to set up"
  error. The connection is tested in the config flow and in reconfigure instead.
- *reauthentication-flow*: the devices have no password.
- *dynamic-devices*, *stale-devices*: one device per entry; its monitors are
  fixed per model.
- *repair-issues*: nothing needs you to act; a switched-off device is normal.
- *action-setup*, *docs-actions*, *docs-conditions*, *docs-triggers*,
  *docs-configuration-parameters*, *appropriate-polling*: there are no service
  actions, conditions, triggers or options, and nothing is polled.

The test suite covers the config flow (user with port detection, discovery with
address following and reconfigure), setup with the device on and off, all
controls of both device families, translated errors, logging when the device
goes away and comes back, diagnostics redaction, and the protocol client against
a simulated SmartScope and Audio Monitor, including hostile input, and that
every connection goes to the configured device (see [Local only](#local-only)).
Test coverage is above 95%; the Tests workflow fails below that.

## License

MIT — see [LICENSE](LICENSE).
