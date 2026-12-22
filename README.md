# Frient keypad for Alarmo (Zigbee2MQTT)

A Home Assistant automation blueprint that connects a Frient KEPZB-110 keypad
(listed in Zigbee2MQTT as Develco KEYZB-110) to
[Alarmo](https://github.com/nielsfaber/alarmo).

Alarmo stays in charge: it checks every PIN and RFID tag, and decides whether a
code is needed. The keypad sends requests and shows the result.

> **Status:** tested with the real code of Home Assistant 2026.10.4 and Alarmo
> 1.10.20, and simulated MQTT. Not yet confirmed on a physical keypad.

## Features

- Arm and disarm with the PIN codes and RFID tags of your Alarmo users
- An answer to every request: accepted, wrong code, not ready (for example, a
  door is open) or already disarmed
- Entry and exit countdown, with optional beeps
- Your own action for the SOS button, and for when open sensors prevent arming
- Duress code that runs a silent action while the keypad behaves as usual
- Three special codes that run your own actions
- Choice of Alarmo mode for each arm button
- Alarm status sent to the keypad again after a restart
- Support for several keypads

## Requirements

- Home Assistant 2025.5 or newer, with the MQTT integration
- Alarmo 1.10.9 or newer. For the master panel of several areas, 1.10.20 or
  newer, because older versions do not always answer the keypad, or answer twice.
- The keypad paired with Zigbee2MQTT (this blueprint does not work with ZHA)

## Installation

1. Copy `frient_keypad_z2m_alarmo.yaml` to `config/blueprints/automation/` in
   Home Assistant. You can put it in a subfolder.
2. Reload automations under **Developer tools > YAML**, or restart Home Assistant.
3. In Alarmo, add a user for each PIN or RFID tag. Codes need at least 4
   characters. To find a tag's code, scan it and copy the `action_code` that
   Zigbee2MQTT publishes, including the `+`.
4. Create an automation from the blueprint. Enter the keypad's friendly name
   exactly as Zigbee2MQTT shows it, and select your Alarmo panel.
5. Turn off any other automation that controls the same keypad.

> **Warning:** keep **Retain** off for the keypad in Zigbee2MQTT. Otherwise an
> old arm or disarm request could be replayed after a restart.

## Settings

Only the first two are required.

| Setting | Default | What it does |
|---|---|---|
| Keypad friendly name | | The keypad's name in Zigbee2MQTT |
| Alarmo panel | | The Alarmo entity to control |
| SOS button action | none | Runs when the SOS button is pressed |
| Arming refused action | none | Runs when open sensors stop Alarmo from arming |
| Duress code | off | See [Duress code](#duress-code) |
| Arm buttons | Home, Night, Away | The Alarmo mode for each button; it must be enabled in Alarmo |
| Keypad sounds | on | Sound during exit delay, entry delay and alarm |
| Special codes 1-3 | off | See [Special codes](#special-codes) |
| Zigbee2MQTT base topic | `zigbee2mqtt` | Change it only if you changed it in Zigbee2MQTT |
| Keypad number | 1 | See [Several keypads](#several-keypads) |

To arm without a code, turn off the code requirement for arming in Alarmo.

The keypad has no display for vacation or custom bypass, so it shows both as
fully armed.

### Arming refused action

The open sensors are available in the action, for example in a notification:

```yaml
message: "Could not arm. Open: {{ trigger.event.data.sensors | default([]) | join(', ') }}"
```

### Duress code

The button you press works normally and the keypad reacts as usual, while your
silent action runs. The code must differ from every other code.

Set **Alarmo code to use instead** to a normal, working code, and Alarmo will
show that user. If you leave it empty, add the duress code as a user in Alarmo.

Test it once, and make sure the notification does not appear on a phone or
screen an intruder could see.

### Special codes

A special code runs its action with any arm or disarm button. By default it does
not reach Alarmo. Turn on **Also send the code to Alarmo** if the same code
should also arm or disarm.

### Several keypads

Create one automation for each keypad, and give each a different **Keypad
number**. Set the arming refused action in only one of them.

### Several areas

You can select one area, or Alarmo's master panel to control all of them. While
the master shows "disarmed", the keypad cannot disarm an area that you armed on
its own from somewhere else.

## Good to know

- **PIN codes in Home Assistant's data:** the code from each keypad request is
  stored as plain text in the recorder database and in the automation's traces.
  The special and duress codes are also stored in the automation itself and
  appear in all of its traces. Protect your backups, and remove codes before you
  share a trace. To keep codes out of the database, add this to
  `configuration.yaml`. The Activity page then no longer shows which action
  caused a change.

  ```yaml
  recorder:
    exclude:
      event_types:
        - call_service
  ```

- **No lockout:** neither Alarmo nor this blueprint limits the number of wrong
  codes. Use long codes if strangers can reach the keypad.
- **Long delays:** the keypad cannot count down from more than 255 seconds.

## Troubleshooting

| Problem | Check |
|---|---|
| Nothing happens when you press a button | The friendly name and base topic, including upper and lower case |
| Always "wrong code" | The code belongs to an enabled Alarmo user who may arm or disarm this area |
| Always "not ready" | Open sensors, whether that arm mode is enabled in Alarmo, and whether Alarmo is loaded |
| The keypad shows an old status | Zigbee2MQTT is running, and the keypad is within range |

The automation's **Traces** show what happened for each request. They contain PIN
codes, so remove those before sharing a trace.

## Tests

The tests use Alarmo's own test helpers, so they run from an Alarmo checkout.
The steps are at the top of
[`tests/test_blueprint.py`](tests/test_blueprint.py).

## Credits

Written from scratch, with ideas from
[Bygood91/frient_keypad_alarmo](https://github.com/Bygood91/frient_keypad_alarmo)
and
[lucasem75/frient-kepzb110-alarmo](https://github.com/lucasem75/frient-kepzb110-alarmo).
