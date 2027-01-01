# Frient keypad for Alarmo (Zigbee2MQTT)

A Home Assistant automation blueprint that connects a Frient KEPZB-110 keypad
(listed in Zigbee2MQTT as Develco KEYZB-110) to
[Alarmo](https://github.com/nielsfaber/alarmo).

Alarmo stays in charge: it decides whether a code is needed, and checks it. The
keypad sends requests and shows the result.

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.][import-badge]][import-link]

> **Warning:** by default, Alarmo does not require a code. Until you turn that on
> in step 3 of the [installation](#installation), **any code, or no code at all,
> disarms the alarm**.

> **Status:** tested with the real code of Home Assistant 2026.12.4 and Alarmo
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
- A slow or stuck action never blocks disarming

## Requirements

- Home Assistant 2026.12 or newer, with the MQTT integration
- Alarmo 1.10.9 or newer. For the master panel of several areas, 1.10.20 or
  newer, because older versions do not always answer the keypad, or answer twice.
- Zigbee2MQTT 2.11 or newer, with the keypad paired. From 2.7 everything works
  except the sound settings. This blueprint does not work with ZHA.

## Installation

1. Import the blueprint with this button:

   [![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.][import-badge]][import-link]

   You can also copy `frient_keypad_z2m_alarmo.yaml` to
   `config/blueprints/automation/` yourself. Then reload automations under
   **Settings > Tools > YAML**.
2. In Alarmo, add a user for each PIN or RFID tag. Codes need at least 4
   characters. To find a tag's code, scan it and copy the `action_code` that
   Zigbee2MQTT publishes, including the `+`.
3. In Alarmo's **Codes** tab, turn on **Require code for disarming** and **Require
   code for switching mode**. Without the second one, anyone can change Away to
   Home without a code. **Require code for arming** is your choice.
4. Under **Settings > Automations & scenes > Blueprints**, create an automation
   from the blueprint. Enter the keypad's friendly name exactly as Zigbee2MQTT
   shows it, and select your Alarmo panel.
5. Turn off any other automation that controls the same keypad.
6. Arm the alarm, then try to disarm it with a wrong code and with no code. The
   keypad must refuse both.

To update later, select **Re-import blueprint** in the blueprint's menu. If you
copied the file yourself, replace it and reload automations.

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

To arm without a code, leave **Require code for arming** off in Alarmo.

The keypad has no display for vacation or custom bypass, so it shows both as
fully armed.

### Arming refused action

The open sensors are available in the action, for example in a notification:

```yaml
message: "Could not arm. Open: {{ trigger.event.data.sensors | default([]) | join(', ') }}"
```

### Long actions

An action may take a while, but it must end at some point. Give every wait a
timeout, for example when a notification waits for an answer:

```yaml
- wait_for_trigger:
    - trigger: event
      event_type: mobile_app_notification_action
  timeout: "00:10:00"
```

Unfinished actions cannot block the keypad, because part of the automation's 100
parallel runs is reserved for arming, disarming and the answers to the keypad:

- Special code and arming refused actions start only while fewer than 30 runs are
  active.
- SOS and duress actions start while fewer than 60 runs are active, so they still
  work when the actions above are stuck.
- If an action starts while 10 or more earlier runs are active, Home Assistant
  shows a notification. It is cleared on the next accepted trigger after the
  number of active runs drops below 10.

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

You can select one area, or Alarmo's master panel to control all of them. The
master only changes when all areas agree, so take care after you arm or disarm a
single area from somewhere else:

- **One area disarmed on its own:** the keypad still shows "armed", and arming
  again in the same mode is accepted but changes nothing. Disarm, then arm again
  to protect that area.
- **One area armed on its own:** the keypad still shows "disarmed" and cannot
  disarm that area.

## Good to know

- **PIN codes in plain text:** Alarmo stores codes securely, but the keypad's
  codes also end up in other places. This can reveal that someone used the duress
  code.
  - **Action code entity:** Zigbee2MQTT gives the keypad an *Action code* entity
    that shows the last code to every Home Assistant user, and in the history.
    Disable it on the keypad's device page. The blueprint does not need it.
  - **Database:** each request to Alarmo is stored with its code. To prevent that,
    add this to `configuration.yaml`. The Activity page then no longer shows which
    action caused a change.

    ```yaml
    recorder:
      exclude:
        event_types:
          - call_service
    ```

    Codes that are already stored stay there until they are purged, after 10 days
    by default.
  - **Zigbee2MQTT log:** it contains every keypad message. To prevent that, add
    this to the Zigbee2MQTT configuration:

    ```yaml
    advanced:
      log_namespaced_levels:
        z2m:mqtt: warning
    ```

  - **Automation and traces:** the special and duress codes are stored in the
    automation, and all codes appear in its traces. Administrators can read them,
    and so can an AI assistant with administrator access. Protect your backups.
- **No lockout:** neither Alarmo nor this blueprint limits the number of wrong
  codes. Use long codes if strangers can reach the keypad.
- **MQTT access:** anyone who can read your MQTT messages sees the codes. Anyone
  who can send them can imitate the keypad, or flood it so that real requests are
  dropped. Protect the broker with a password.
- **Long delays:** the keypad cannot count down from more than 255 seconds.

## Troubleshooting

| Problem | Check |
|---|---|
| Nothing happens when you press a button | The friendly name and base topic, including upper and lower case |
| Any code disarms the alarm | **Require code for disarming** in Alarmo's Codes tab |
| Always "wrong code" | The code belongs to an enabled Alarmo user who may arm or disarm this area |
| Always "not ready" | Open sensors, whether that arm mode is enabled in Alarmo, and whether Alarmo is loaded |
| The keypad shows an old status | Zigbee2MQTT is running, and the keypad is within range. After a restart, the status is sent about 10 seconds later. |

The automation's **Traces** show what happened, but only for the last 5 runs, and
one request uses several. Open them right after you press a button. They contain
PIN codes, so remove those before sharing a trace.

## Tests

The tests use Alarmo's own test helpers, so they run from an Alarmo checkout.
The steps are at the top of
[`tests/test_blueprint.py`](tests/test_blueprint.py).

## Credits

Written from scratch, with ideas from
[Bygood91/frient_keypad_alarmo](https://github.com/Bygood91/frient_keypad_alarmo)
and
[lucasem75/frient-kepzb110-alarmo](https://github.com/lucasem75/frient-kepzb110-alarmo).

[import-badge]: https://my.home-assistant.io/badges/blueprint_import.svg
[import-link]: https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fexo85%2Fhome-assistant-alarmo-zigbee2mqtt-blueprint%2Fblob%2Fmain%2Ffrient_keypad_z2m_alarmo.yaml
