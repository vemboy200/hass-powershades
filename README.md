# PowerShades Home Assistant Integration

<!-- ha-marketplace:exclude-start -->
[![Home Assistant Marketplace](https://img.shields.io/badge/Home%20Assistant-Marketplace-41BDF5.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vemboy200&repository=hass-powershades&category=integration)
<!-- ha-marketplace:exclude-end -->

The Home Assistant Powershades integration allows to control your [Powershades](https://powershades.com) shades. This integration is tested with PoE Powershades controllers. The underlying protocol also recognizes an RF hub, but its behavior with Home Assistant hasn't been verified, since the maintainer doesn't have access to that hardware.

If you have RF shades it is recommended you buy a [Bond Bridge](https://bondhome.io/) and connect your RF shades using that, then connect it to Home Assistant using the [built in integration](https://www.home-assistant.io/integrations/bond/). If you already have Powershade's RF Hub, please open an issue and report what the results are trying to connect the hub to Home Assistant using this integration.

The shades' UDP protocol is implemented in the [pyowershades](https://github.com/vemboy200/pyowershades) library ([PyPI](https://pypi.org/project/pyowershades/)), which this integration uses.

## How you can use this integration
This intgeration can be used to control your Powershades shades, you can have it open in the morning to get you out of the bed, or close them at sunset for extra privacy. 
 
PoE Powershades do not come with a remote, so controlling them without a smart device is difficult. To fix this you can use a smart button (such as a Zigbee or Z-Wave button) with an automation to control your shade. This may be convient to you or others, including guests controlling your shades without having to open a smart device.

## Features

- **Cover Platform**: Control blinds as Home Assistant covers (open, close, set position, stop), with a real motor-reported opening/closing state, plus a Slow/Medium/Fast `speed` option on open/close/set position (Gen 1 only)
- **Button Platform**: Buttons for toggling, identifying, rebooting, limit calibration (jog, step, set/clear limits, save limits), and checking for firmware updates
- **Update Platform**: A Firmware update entity (disabled by default) showing the installed version and the latest version last reported by the Check for Updates button (there's no Install yet, see Firmware Updates below)
- **Sensor Platform**: Diagnostic battery percentage and voltage sensors (disabled by default), an LED color sensor (off/green/red/yellow, disabled by default) reflecting the shade's status LEDs, an Error sensor decoding the shade's logged error codes, Current RPM/Motor Power sensors (disabled by default) for live motor telemetry while moving, and a Desired RPM sensor (disabled by default, Gen 2 only)
- **Binary Sensor Platform**: Motor Awake and Charging diagnostic sensors (both disabled by default)
- **Number Platform**: A settable Speed (40-100%, enabled by default, Gen 1 only), for the shade's motor speed, and a Reset Speed To number (40-100%, enabled by default, Gen 1 only) controlling what the speed-carrying cover moves reset back to
- **Switch Platform**: Reset Speed After Move (enabled by default, Gen 1 only), controlling whether the cover's Slow/Medium/Fast speed presets are automatically reset back afterward instead of sticking
- **Services**: `powershades.set_shade_name`, for renaming a shade, and `powershades.sync_shade_names`, for copying your Home Assistant names onto the shades
- **UDP Communication**: Direct UDP communication with PowerShades controllers
- **Config Flow**: Easy setup through Home Assistant's UI, with automatic and DHCP discovery
- **Local Control**: No cloud dependencies for normal operation - the one exception is Check for Updates/the Firmware update entity, which ask the shade itself to reach out to PowerShades' own cloud dashboard on your behalf

## Prerequisites

It is unknown if UDP communication is enabled by default on every PowerShades controller. If the integration's discovery doesn't find your shade and manual entry with its IP address gives a "cannot connect" error, you may need to enable UDP on the device yourself. If you figure out how to enable UDP on a shade that didn't have it on by default, please open an issue and explain how, so it can be documented here.

### Finding your shade's IP address

The integration's discovery step will usually find shades on your network automatically. If you need to enter an IP manually:

- **Via the PowerShades App (Recommended)**: Open the official PowerShades mobile app, navigate to your desired shade, select Enable Configuration, and confirm the prompt. Scroll down to view the assigned IP address.
- **Via Your Router's DHCP Client List**: Log into your network router's administration panel and check the connected devices list. Look for a device manufactured by "Wideband Labs LLC" — this is likely your PowerShades device.

<!-- ha-marketplace:exclude-start -->
## Installation

### Marketplace Installation (recommended)

PowerShades is in the Home Assistant Marketplace, which is built into Home Assistant 2026.11 and later (it replaced HACS). Click this button to open it there:

[![Open your Home Assistant instance and show this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vemboy200&repository=hass-powershades&category=integration)

Or find it yourself:

1. Go to **Settings** → **Marketplace** and search for "PowerShades"
2. Select it, then select **Install**
3. The setup page opens once it's installed. If you close it, see [Configuration](#configuration) to add your shades later

On Home Assistant 2026.10, open **HACS** instead, search for "PowerShades", select **Download**, then restart Home Assistant.

**Note**: This integration uses semantic versioning with proper GitHub releases. See the [Releases](https://github.com/vemboy200/hass-powershades/releases) page for the latest version.

### Manual Installation (not recommended)

1. Download this repository (clone or download ZIP)
2. Copy the `custom_components/powershades` folder to your Home Assistant `config/custom_components/` directory
3. Restart Home Assistant
<!-- ha-marketplace:exclude-end -->

## Supported Devices
Any PoE Powershade shade with UDP communication enabled, on the same local network as Home Assistant.

⚠️ Note: The RF Powershades bridge is currently untested and may be unsupported. For RF Powershades, please use a [Bond Bridge](https://bondhome.io/).

## Configuration

1. Go to **Settings** → **Devices & Services**
2. Click **Add Integration**
3. Search for "PowerShades"
4. The integration scans your network and lists discovered shades — pick one, or choose manual entry and provide the shade's IP address
5. The device is verified before the entry is created; if it doesn't respond you'll get a "cannot connect" error

## Usage

### Cover Controls

Once configured, your PowerShades will appear as covers in Home Assistant. You can:

- **Open**: Fully open the blinds
- **Close**: Fully close the blinds  
- **Set Position**: Set blinds to a specific percentage (0-100)
- **Stop**: Stop blinds in their current position

### Button Controls

Each shade also gets buttons for:

- **Toggle Shade**: Open/close based on current position, or stop if moving (under Configuration - the cover entity already covers this for everyday use)
- **Identify**: Makes the shade motor wiggle so you can tell which physical shade this is (under Diagnostic)
- **Reboot**: Restarts the shade's controller (under Diagnostic). Only use it while the shade has PoE: on battery, a Gen 1 shade dropped off the network and only came back once PoE was on again (tried once, on one shade, with a 3 minute wait)
- **Jog Up/Down, Set Upper/Lower Limit, Clear Limits, Step Up/Down, Save Limits**: Limit calibration tools (under the device's Configuration section). Typical workflow: jog near the desired position, step to fine-tune, set the limit, then save it so it persists to the device's flash storage. Set Upper/Lower Limit, Clear Limits, and Save Limits are disabled by default - enable them from the device page when you actually need to recalibrate - since an accidental press (e.g. Clear Limits, or Set Upper/Lower Limit while the shade isn't at the right physical position) can miscalibrate the shade's travel range and isn't easily undone. Jog and Step stay enabled since they're reversible (jog/step the other way undoes them).
- **Check for Updates**: Asks the shade to check its own cloud dashboard for newer firmware (under Diagnostic) - see Firmware Updates below.

### Diagnostic Entities

Battery percentage and battery voltage are available as diagnostic sensor entities (disabled by default — enable them from the device page). 100% is 12.2 V, measured on Gen 1 shades. 0% is 10.0 V, which is an estimate, since no shade has been run all the way down. Gen 2 hasn't been checked and may need a different scale, so if you have one, please share its voltage in [#44](https://github.com/vemboy200/hass-powershades/issues/44). Note: in versions before 0.2.0 these values were exposed as attributes on the cover entity; templates referencing `battery_percentage`/`battery_voltage_mv` cover attributes should switch to the sensors.

An LED Color sensor (disabled by default — enable it from the device page) mirrors the shade's two physical status LEDs (green and red) as a single sensor with four states: `off`, `green`, `red`, and `yellow` (both LEDs on at once) — useful since these LEDs can turn on unpredictably and aren't otherwise visible unless you're standing in front of the shade.

An Error sensor (enabled by default) decodes the shade's logged error codes (`PoEErrorCode` values like `Motor_Stall`, `TCP_Keep_Alive`, `Battery_Low_Power_Down`) into a named state, with `mdi:check-circle` when there's no error and `mdi:alert-circle` otherwise. The shade can log more than one error at once, but this sensor can only show one - it shows the most recent entry in the list. A code the integration doesn't recognize shows as `unknown` rather than failing.

Two more diagnostic binary sensors are also available. **Motor Awake** (disabled by default — enable it from the device page) shows whether the motor driver (H-bridge) is powered, which the official PowerShades app labels "H-Bridge Power". In practice it's on while the motor is driving and off while the shade is idle. The cover's opening/closing state is still the better way to tell which direction the shade is moving. **Charging** (disabled by default, like the battery/voltage sensors - enable it from the device page) reflects whether PoE is present and negotiated normally; it turns off when a shade that has a battery loses PoE and keeps running on it. A battery is confirmed on all 15 of the maintainer's Gen 1 shades: with PoE cut at the switch for 10 minutes, this turned off and every shade kept answering. One of them, about 6 years old, ran for 37 hours without PoE and still hadn't shut off when the test was stopped, though it moved noticeably slower near the end. It also seemed a little slower than usual while it was still recharging, so expect that for the first half day or so after a long time without PoE. Gen 2 is untested. A shade without a battery should just become unavailable instead.

**Current RPM** and **Motor Power** (disabled by default — enable from the device page) show live motor telemetry: the measured motor speed and its power level as a percentage. Both read 0 while the shade is idle. On the Gen 1 shade checked, RPM moves in steps of about 3 (30, 33, 36), so it's normal for it to jump between two values during a steady move.

**Desired RPM** (disabled by default, **Gen 2 only** — not created at all on Gen 1) would show the firmware's RPM-based speed-control target. It isn't offered on Gen 1 because Gen 1 shades run with `SpeedControlEnable` off, so that control loop never runs there and the field reads a constant 0 regardless of actual motion - confirmed on real Gen 1 hardware, not just a guess. Whether it reports anything meaningful on Gen 2 is unverified - there's no Gen 2 unit to test against yet.

### Speed control

**Speed** (40-100%, enabled by default, Number platform) sets the shade's motor speed - the same "Speed (%)" field in the official PowerShades app. Unlike everything else in this integration, writing it requires unlocking a privileged command on the device first (Admin Access, a fixed factory key sent immediately before the actual command). The valid range is 40-100 - the official app itself refuses anything lower, so values below 40 are rejected before anything is sent. This is currently only implemented for **Gen 1** hardware: Gen 1 and Gen 2 firmware handle this write completely differently (confirmed from the official app's own code), and Gen 2's behavior hasn't been verified, so the Speed number isn't created on other shades. Before v1.1.8 it was created on Gen 2 too, but it always showed unknown and failed when set, so updating removes it there. The write carries the shade's whole motor config, so the current config is read first and only the speed is changed - before 1.1.4 the official app's fixed Gen 1 template was sent instead, which also halved the power the shade uses for the last stretch of travel, making it visibly crawl through the final ~1% of every move. Unlike the disabled-by-default entities above, this one is enabled out of the box and left uncategorized (shown under Controls, not Configuration) - it's meant for active use, e.g. a slower speed for quiet nighttime automations and a faster one for manual operation.

The cover entity also supports a Slow/Medium/Fast `speed` option (40%/70%/100%) on `cover.open_cover`, `cover.close_cover`, and `cover.set_cover_position`, using Home Assistant's built-in [cover speed feature](https://github.com/home-assistant/architecture/discussions/789) - the shade's speed is set to match right before the move. This only appears on **Gen 1** hardware, for the same reason as the Speed number above, and requires **Home Assistant 2026.10 or later** (`hacs.json` declares this minimum version for Marketplace and HACS installs; there's no equivalent check for a manual install on an older core - the entity would just fail to reference `CoverEntityFeature.SPEED` on setup in that case).

Unlike some other integrations' equivalent of this feature, the shade's motor speed is a persistent device setting, not something scoped to a single move - so a speed-carrying move otherwise leaves every later move (manual switch, the official app, another automation without a `speed` argument) running at whatever preset was last used. Two more entities (Gen 1 only, same as above) let you control that: **Reset Speed After Move** (Switch platform, enabled by default) and **Reset Speed To** (Number platform, 40-100%, enabled by default, seeded from the current Speed value at setup). With the switch on, once a speed-carrying move actually finishes - detected by polling Debug Info more tightly than the normal 10-second cycle until the motor reports idle and the position stops changing - the speed is set back to the Reset Speed To value. If the shade never reports idle within 2 minutes, the reset is skipped and the preset speed is left as-is rather than guessing; if Home Assistant restarts mid-move, the same thing happens, since there's nothing to resume the wait after a restart.

Setting a speed and the reset-after-move behavior have been tested on real hardware, Gen 1 only (see Tested on real hardware below).

### Cloud connection

Earlier versions had an **Allow Cloud Connection** switch that blocked the shade's own connection to PowerShades' cloud dashboard. It was removed in v1.1.5 because turning it off caused problems. On a Gen 1 shade with cloud turned off, the shade's daily cloud check-in turned into a loop: it stopped answering local commands every minute or two for over an hour, until cloud was turned back on. Turning it back on from Home Assistant only worked on the third try, because the shade kept dropping out mid-command.

Updating removes the switch, but it doesn't change the setting on the shade. If you turned it off on an earlier version, turn it back on before you update. If you've already updated and a shade keeps going unavailable every minute or two, re-enable its cloud connection with PowerShades Config.NET.

### Firmware Updates

This is the "the shade fetches it from PowerShades' own cloud" kind of firmware update, not the "upload a firmware file yourself" kind - this integration never handles firmware bytes directly. Pressing **Check for Updates** (Button platform) asks the shade to query its own cloud dashboard and reports back a revision number, shown as the **Firmware** update entity's latest version; the entity's installed version is the same active-bank revision already shown on the device info page. There's no Install button: asking the shade to install an update has never been tested on a real shade, because the update check has never answered (see below), so there has never been an update to install. It was removed in v1.1.8 and may come back once someone can confirm it works.

Since v1.1.8, Check for Updates and the Firmware update entity are **disabled by default**, because the check has never answered on a real shade (see below). Enable both from the device page if you want to try them. Installs that already had them keep them as they were.

Two things about this are unconfirmed, not just unverified, because the vendor's own app never needed to answer them: whether the "latest version" number is even on the same numeric scale as the installed version (the app only ever displays it to a human, never compares the two), and whether an update in progress (for example one started from PowerShades' own app) is reliably reflected by the update entity's `in_progress` state - that's inferred from a `TCP_Firmware_Update` entry in the shade's general event log, which also logs unrelated events (stalls, reboots, CRC mismatches), so it's a best-effort signal, not a confirmed one. Until verified, a version mismatch shown here should be treated as "worth checking on PowerShades' own app," not as certain proof an update is waiting.

Checking for updates is the only thing in this integration that causes the shade itself to talk to PowerShades' cloud - see Local Control in Features above.

**The update check may never answer.** On the maintainer's Gen 1 shades, Check for Updates has never gotten a reply, so it fails with "did not respond to the update check" and the Firmware entity's latest version stays unknown. Waiting longer doesn't help: a direct test waited 30 seconds (the official Config.NET app waits 10) and still got nothing back. That was with the shade's cloud connection on, PowerShades' servers reachable from the network, and the shade otherwise working normally. Why the shade doesn't answer is unknown. If a check does succeed on your shades, please open an issue saying which generation and firmware they're on.

**Server hostname safety check.** Which server the update check actually connects to is itself a device setting (Server Hostname, PowerShades' own protocol) with no authentication protecting it - anyone on your network could redirect it. The same hostname is also where the shade's own cloud connection goes, which is what lets the official PowerShades app control the shade remotely (away from home) - so a redirected hostname isn't just a firmware-data risk, it could mean remote-control commands for the shade going to a server that isn't PowerShades' own. On every setup, this integration reads that setting back (via Get Serial Number) and compares it against PowerShades' own domains (`dashboard.powershades.com` on Gen 1, `cloudserver.powershades.com` on Gen 2); if it doesn't match, a Critical repair issue appears in Settings → Repairs explaining the mismatch, The repair has a **Fix** button that resets it back to the factory value for the shade's generation in one click. Checking for updates still works either way, but treat its result as untrustworthy until the repair issue is resolved. A hostname that was never configured at all (empty) is treated as the vendor's own default rather than evidence of tampering.

If you pointed the shade somewhere else on purpose (for example a local server of your own), you can **Ignore** the repair in Settings → Repairs. The ignore only covers that exact hostname and stays through restarts and reloads. If the shade ever reports a different untrusted hostname, a new repair appears.

### Tested on real hardware

These are the writes that change a shade's stored settings or its cloud connection, and what's been seen on real shades. Anything not listed here as tested is turned off rather than shipped untested.

| Write | Tested on | What was seen |
|---|---|---|
| Motor speed (Speed number, cover `speed` presets, Reset Speed After Move) | Gen 1 PoE shade, firmware 109 | An automation sets the shade to 40% and back to 100% after the move every night (checked Dec 2-11, 2026). Each write is read back and matched. A read-only dump of the shade's motor config afterwards matched an untouched shade's in every field except speed, so the rest of the config is left alone. Gen 1 only. |
| Server hostname (`powershades.set_server_hostname`, repair Fix button) | Gen 1 PoE shade, firmware 109 | Set three times on Nov 27, 2026: to a `.local` name, to a LAN IP, then back to `dashboard.powershades.com`. Each new value was read back from the shade. The shade kept its open cloud connection and used the new hostname on its next connect (looked up in DNS: the `.local` name and the IP both failed to connect, the PowerShades hostname worked). Admin-only. |
| Server hostname, Gen 2 (`powershades.set_server_hostname`, repair Fix button) | Gen 2 PoE shades (POE2 motors), firmware 231(B) | First hit by accident in [#17](https://github.com/vemboy200/hass-powershades/issues/17): the Fix button in v1.1.1 wrote Gen 1's hostname, the shades stored it and lost their cloud connection, and the owner got them back with a factory reset. Tested on purpose on Dec 19, 2026: writing `cloudserver.powershades.com/` (with a stray slash) through the action gave no error, cut the shade off from the official PowerShades app and raised the repair. Writing `cloudserver.powershades.com` through the action brought the app back and cleared the repair. Writing the wrong value again and pressing the repair's Fix button also cleared it. Home Assistant control kept working the whole time. Admin-only. |
| Firmware install | Not tested | Removed in v1.1.8. The update check has never answered on a real shade, so there has never been an update to install. |

Gen 2 has one report so far, [#17](https://github.com/vemboy200/hass-powershades/issues/17): POE2 motors on firmware 231(B), from October to December 2026.

- **Setup:** on v1.1.0, adding those shades stopped them from moving from any control, even Config.NET and the shade's web page, until a factory reset. The main suspect is the motor speed read at setup, which only goes to Gen 1 since v1.1.1.
- **Hostname:** see the table above. Confirmed on Gen 2: the shade stores the new value, a wrong one cuts off the official app and raises the repair, and writing Gen 2's own hostname brings the app back.

Motor speed stays Gen 1 only.

### Services

Besides the standard cover services, the integration provides `powershades.set_shade_name` (renames the shade on the device itself; the Home Assistant device name follows), `powershades.sync_shade_names` (see below) and `powershades.set_server_hostname` (sets the DNS hostname the shade resolves for its own outbound connections - see Server hostname safety check above; the Fix button on the repair issue calls this with PowerShades' own domain for you, but the service accepts any value if you have a specific reason to set something else). `set_server_hostname` is admin-only. The shade's firmware always looks the hostname up in DNS: an IP address or a `.local` name doesn't work (both tested on Gen 1). Toggling, jogging, stepping, and limit calibration are buttons instead (see Button Controls above) — as of v1.0.0 they're no longer also exposed as services, since a button already covers the exact same no-parameters action.

`powershades.sync_shade_names` copies the name you gave each shade's device in Home Assistant onto the shade itself, so other apps that read the name from the shade see it too. Pick the shades, or leave the field empty for all of them. It goes one shade at a time and doesn't move them. Shades you never renamed in Home Assistant and shades that already have the right name are left alone. A shade stores 1-50 ASCII characters: curly quotes are straightened for you, but a name that's too long or has accents or emoji is reported instead of changed. If some shades fail, the rest are still renamed and the error lists the ones that weren't.


### Known Limitations

- PowerShades devices send replies and asynchronous move feedback only to the **last controller that sent them a command** (the "UDP subscriber"). Avoid running PowerShades Config.NET or another driver at the same time as Home Assistant — control still works, but live position feedback may intermittently lag until the next poll.
- This will cause a problem with other hubs using the UDP communication (ex: Control4) that rely soley on the push data, to have the wrong state of the shade.
- Position updates during a move are not instant. The shade sends its position roughly every 10 seconds while it's moving, plus once when it arrives.
- The shade must be on the same network subnet as Home Assistant, or UDP broadcast traffic must be routed between subnets.
- Only PoE Shades are fully supported, so it is recommened that you connect your RF Powershades to Home Assistant using a Bond Bridge, and report what went wrong when adding your Powershades RF bridge.
- Reset Speed After Move waits up to 2 minutes for the shade to report idle before resetting the speed; if Home Assistant restarts during that wait, the reset doesn't happen and the speed stays at whatever preset was last used until the next speed-carrying move overwrites it.
- The Firmware update entity's "update available" comparison is only as good as whether the shade's cloud dashboard reports a revision number on the same scale as the installed one - unconfirmed either way (see Firmware Updates above). Don't treat it as a reliable "you're up to date" signal yet.

### Data Updates

The shade pushes its position and battery voltage to Home Assistant while it's moving, as long as Home Assistant is the last controller that sent it a command (the "UDP subscriber"). It doesn't push while it's sitting still. On top of that, Home Assistant polls the shade every 10 seconds so that changes made by another controller — such as the PowerShades app or a Control4 system — are also picked up. Each poll is a single request (Get Debug Info), which returns the position, battery voltage, LED state and motor state together. The LED and motor state are never pushed, so they only update when Home Assistant polls.

Home Assistant's `iot_class` manifest field only allows a single value, and this integration declares `local_push`. In practice though, its behavior has something in common with both of Home Assistant's local classifiers:

- **Local Push**: while Home Assistant is the "UDP subscriber", the shade pushes its status roughly every 10 seconds during a move, and also sends an extra push the instant it reaches the position it was told to move to — so Home Assistant finds out a move finished without waiting for its next poll.
- **Local Polling**: the 10-second poll keeps everything up to date while the shade is sitting still, and is what catches position changes made by another controller — without it, those changes would go unnoticed until the next Home Assistant-issued command.

The cover's "Opening"/"Closing"/"Open"/"Closed" state is read directly from the device rather than guessed: `is_closed` comes straight from the reported position (0%), and the opening/closing indication comes from the shade's own `motor_state` field (idle, moving up, or moving down) obtained via Get Debug Info — no heuristic or position-delta guessing is involved.

All communication between Home Assistant and the shade is local and doesn't leave your house, which is kind of weird considering that in the official Powershades app, all data goes through their cloud. The one exception is Check for Updates (see Firmware Updates above) - it explicitly asks the shade itself to reach out to PowerShades' cloud, so it only happens if you press that button. Local control keeps working when the shade can't reach PowerShades' cloud, but how well depends on how it fails to get there:

| What happens | What the shade does |
|---|---|
| Cloud reachable (normal) | About one short unavailable blip a day, when it reconnects |
| The cloud's name doesn't resolve (for example a DNS block) | Drops out of Home Assistant for about 12 seconds every 5-10 minutes |
| The name resolves but nothing answers (seen when a local stand-in server was down for about 10 hours after a power cut) | Blinks its green LED 4 times in a loop (see What the shade's LEDs mean below), but stays available |
| The shade's own cloud connection turned off (the old Allow Cloud Connection switch, or Config.NET) | Drops out every minute or two (see Cloud connection above) |
| Full internet outage | Untested. The shade only reaches out to the cloud when it opens a new connection: at its daily check-in, or when its open connection breaks. So an outage that doesn't overlap one of those likely goes unnoticed. If it does overlap one, which of the rows above you'd get is unknown |
| [powershades-cloud-stub](https://github.com/vemboy200/powershades-cloud-stub) | Same as normal: one short blip a day (week-long test on two Gen 1 shades) |

If you'd rather keep the shades off the internet entirely, [powershades-cloud-stub](https://github.com/vemboy200/powershades-cloud-stub) is a small server that stands in for PowerShades' cloud on your own network. With the stub in place, the official PowerShades app can't control the shades away from home, and Check for Updates won't work. Gen 2 shades haven't been tested with it.

### Automation Examples

Open a shade in the morning:

```yaml
alias: Open bedroom shade
description: ""
triggers:
  - trigger: time
    at: "07:00:00"
conditions: []
actions:
  - action: cover.open_cover
    target:
      entity_id: cover.bedroom_shade
mode: single
```

Close shades at dusk:

```yaml
alias: Close shades at dusk
description: ""
triggers:
  - trigger: state
    entity_id:
      - sensor.sun_next_dusk
conditions:
  - condition: state
    entity_id: cover.bedroom_shade
    state: "open"
actions:
  - action: cover.close_cover
    target:
      entity_id:
        - cover.bedroom_shade
mode: single
```

## Requirements

- A recent version of Home Assistant — the latest is recommended. The integration relies on modern APIs (config entry `runtime_data`, PEP 695 type aliases) that older releases don't have.
- PowerShades controller with UDP communication enabled

## Troubleshooting

### I got an error about it not being able to connect
- This means that Home Assistant could not communicate to the shade, make sure home assistant can access port 42 on your shade, and that UDP broadcasts can be routed between different subnets if needed.
- You entered a wrong IP address or you entered an IP address that was already in use by a config entry
### Cover entity shows as unavailable 
- This means that Home Assistant could not communicate to the shade, make sure home assistant can access port 42 on your shade, and that UDP broadcasts can be routed between different subnets if needed.
- It could also mean that your shade is not connected to your local network
- If it's only unavailable for anywhere from 10 seconds to a couple of minutes and then recovers on its own, that comes from the shade itself, not your network or Home Assistant. The shade briefly stops responding to local commands, then recovers at the same moment its green status LED turns solid - you can see this by enabling the LED Color sensor (disabled by default) and comparing its history with the cover's. PowerShades' LED guide lists solid green as "connected to PowerShades Cloud", so each of these blips ends as the shade finishes a new cloud connection (normally about once a day). The shade most likely restarts itself, then reconnects: at these times its network link drops at the switch and its PoE power dips, even though the switch keeps delivering PoE. A managed switch may show this as the port going down for a moment, which is expected. Why it does this every day is still unknown. If it keeps happening every minute or two instead of about once a day, the shade's cloud connection has probably been turned off - see Cloud connection above. If its green LED is blinking 4 times in a loop, it's trying and failing to reach PowerShades' cloud - see What the shade's LEDs mean below. See [pyowershades' known behaviors](https://github.com/vemboy200/Pyowershades/blob/main/docs/KNOWN_BEHAVIORS.md) for the details.
### What the shade's LEDs mean

PowerShades' LED guide for shades on firmware 100 and newer ("+100 firmware, version 2"; the installed version is on the device page) lists these patterns:

- **Power on:** the green LED blinks fast 3 times.
- **Network connection:** a single LED blinks a repeating count. Green means the shade uses DHCP, red means it has a static IP. The red LED has no 3-blink code.

| Blinks | Meaning |
|---|---|
| 1 | Looking for a network connection, no link detected |
| 2 | Link down (stays here for 1 minute if the connection doesn't come back) |
| 3 | Getting an IP address from DHCP (green only) |
| 4 | Trying to connect to PowerShades' cloud server |
| Solid | Normal operation, connected to PowerShades' cloud |

- **Errors:** green and red alternate at the same speed. 2 blinks is a low battery warning, 3 is overcurrent, and 4 is a stall.

In practice, on a Gen 1 shade (firmware 109), "solid" lasts about 2 minutes after each new cloud connection and then the LED goes off, rather than staying on. Repeating 4 blinks means the shade can reach your network but not PowerShades' cloud, for example because of a DNS block, a firewall rule, or a local stand-in server that's down. Local control keeps working while it does this: during a 10-hour stretch of 4-blink loops on two shades, neither went unavailable in Home Assistant. The brief unavailable periods (see above) come with a connection that succeeds, not with the failed attempts.

The LED Color sensor is read every 10 seconds, so it can't count blinks. It only shows short green blips. To read a code, watch the shade itself.

### Marketplace Installation Issues

If you encounter errors when installing from the Marketplace (or HACS on Home Assistant 2026.10):

1. **Version Error**: Ensure the repository has a proper release tag (see the [Releases](https://github.com/vemboy200/hass-powershades/releases) page)
2. **PowerShades Not Showing Up**: The Marketplace checks its catalog for updates every 6 hours, so try again later
3. **Download Failed**: Check that Home Assistant can reach GitHub, then try again

### Debug Logging

Click this button in the integration menu in the top right enable debuging log

<img width="378" height="244" alt="Screenshot 2026-05-28 at 4 40 56 PM" src="https://github.com/user-attachments/assets/443bae92-4350-4ef5-bb4f-e13d6ad17e52" />

If you're confused by what I just showed you
- Navigate to Settings → Devices & Services and select the PowerShades integration.
- Click the three dots menu in the top right and select Enable debug logging.
  
Then trigger the error, and download the logs from Settings > System > Logs > Download logs
If you stop the debuging log from the Home Assistant Companion App it should automatically download

## Removing This Integration

Removing this integration is the same as most Marketplace integrations:

- Go to **Settings** → **Devices & Services** and select the PowerShades integration card.
- From the list of devices, select the PowerShades entry.
- Next to the entry, select the three-dot menu, then select **Delete**.
- Repeat steps 2 and 3 for every entry you have
- If you installed it through the Marketplace (or HACS on Home Assistant 2026.10), uninstall **PowerShades** there.
- If you did a manual installation, delete the `custom_components/powershades` folder,
- Then (regradless of installtion method) restart Home Assistant to clear the cache.

## Development

### Contributing

1. Fork this repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Acknowledgments

- [dstocking](https://github.com/dstocking/powershades-homeassistant), the original author of this integration
- PowerShades for their UDP protocol documentation
- Home Assistant community for the integration framework

## Support

For issues and feature requests, please use the [GitHub Issues](https://github.com/vemboy200/hass-powershades/issues) page.

