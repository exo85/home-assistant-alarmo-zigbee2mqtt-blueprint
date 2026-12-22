"""Blueprint tests: real Home Assistant and Alarmo code, simulated MQTT.

They use Alarmo's own test helpers, so run them from an Alarmo checkout
(https://github.com/nielsfaber/alarmo) with pytest-homeassistant-custom-component
and paho-mqtt installed:

    ln -s /path/to/this/repo/tests/test_blueprint.py tests/
    PYTHONPATH=. python -m pytest tests/test_blueprint.py

test_master_panel needs Alarmo 1.10.20, and test_entry_delay_shortened needs a
version with an entry delay per sensor. On recent Home Assistant versions,
Alarmo's tests/helpers.py may need two changes: `create=True` on the
start_http_server_and_save_config patch, and config entry version "1.0.0".

All codes in this file are made-up test values.
"""
import asyncio, copy, json, os, shutil
from pathlib import Path
import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_fire_mqtt_message, async_mock_service
from tests.factories import AreaFactory, SensorFactory, UserFactory
from tests.helpers import setup_alarmo_entry, patch_alarmo_integration_dependencies, advance_time, cleanup_timers

P = "alarm_control_panel.test_area_1"
NEW = str(Path(__file__).resolve().parents[1] / "frient_keypad_z2m_alarmo.yaml")
ACK_DELAY = 0.7
SA = {"day": "arm_day_zones", "night": "arm_night_zones", "away": "arm_all_zones", "disarm": "disarm", "sos": "emergency"}

class Rig:
    def __init__(s, hass, mqtt): s.hass, s.mqtt = hass, mqtt
    def sent(s):
        out = [(c.args[0], json.loads(c.args[1])["arm_mode"]) for c in s.mqtt.async_publish.call_args_list if c.args[0].endswith("/set")]
        s.mqtt.async_publish.reset_mock(); return out
    async def settle(s):
        await asyncio.sleep(ACK_DELAY); await s.hass.async_block_till_done()
    async def press(s, btn, code="", t=7, **kw):
        s.sent()
        async_fire_mqtt_message(s.hass, "zigbee2mqtt/Keypad", json.dumps({"action": SA[btn], "action_code": code, "action_zone": 23, "action_transaction": t, "battery": 90, **kw}))
        await s.hass.async_block_till_done(); await s.settle()
        return [m for _, m in s.sent()]
    def state(s, e=P): return s.hass.states.get(e).state
    async def alarmo(s, service, entity, **kw):
        await s.hass.services.async_call("alarmo", service, {"entity_id": entity, "code": "1234", **kw}, blocking=True)
        await s.hass.async_block_till_done(); await s.settle()

@pytest.fixture
async def make(hass, mqtt_mock, enable_custom_integrations):
    cms = []
    async def _make(bp=NEW, inputs=None, exit_time=0, sensor=None, exit_ok=False, code_arm=True, codes=("1234",), extra=(), panel=P, areas=1, load=True, second_door=None):
        area = AreaFactory.create_area(modes=["armed_away", "armed_home", "armed_night"], armed_away_exit_time=exit_time, armed_night_enabled=True, code_arm_required=code_arm, armed_away_entry_time=30)
        sensors = []
        if sensor:
            hass.states.async_set("binary_sensor.door", sensor)
            sensors = [SensorFactory.create_door_sensor(entity_id="binary_sensor.door", name="Door", area="area_1", modes=["armed_away"], allow_open=False, use_exit_delay=exit_ok, use_entry_delay=True, auto_bypass=False)]
        if second_door:
            hass.states.async_set("binary_sensor.door2", "off")
            sensors.append(SensorFactory.create_door_sensor(entity_id="binary_sensor.door2", name="Door 2", area="area_1", modes=["armed_away"], allow_open=False, use_exit_delay=False, use_entry_delay=True, auto_bypass=False, entry_delay=second_door))
        all_areas = [{**copy.deepcopy(area), "area_id": f"area_{i}", "name": f"Test Area {i}"} for i in range(1, areas + 1)]
        users = {f"u{i}": UserFactory.create_user(user_id=f"u{i}", name=f"User{i}", code=c) for i, c in enumerate(codes)}
        st, entry = setup_alarmo_entry(hass, areas=all_areas, sensors=sensors, entry_id="x", users=users, master_enabled=areas > 1)
        cm = patch_alarmo_integration_dependencies(st); cm.__enter__(); cms.append(cm)
        if load: assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        d = hass.config.path("blueprints/automation/t" + str(os.getpid())); os.makedirs(d, exist_ok=True)
        shutil.copy(bp, d + "/bp.yaml")
        base = {"keypad_name": "Keypad", "alarm_panel": panel}
        autos = [{"id": "a", "alias": "a", "use_blueprint": {"path": f"t{os.getpid()}/bp.yaml", "input": {**base, **(inputs or {})}}}]
        autos += [{"id": f"e{i}", "alias": f"e{i}", "use_blueprint": {"path": f"t{os.getpid()}/bp.yaml", "input": {**base, **x}}} for i, x in enumerate(extra)]
        assert await async_setup_component(hass, "automation", {"automation": autos})
        await hass.async_block_till_done()
        assert hass.states.get("automation.a").state == "on"
        r = Rig(hass, mqtt_mock); await r.settle(); r.sent(); return r
    yield _make
    await cleanup_timers(hass)
    shutil.rmtree(hass.config.path("blueprints/automation/t" + str(os.getpid())), ignore_errors=True)
    for cm in cms: cm.__exit__(None, None, None)

@pytest.mark.parametrize("btn,state", [("day", "armed_home"), ("night", "armed_night"), ("away", "armed_away")])
async def test_new_arm_disarm(make, btn, state, caplog):
    r = await make()
    m = await r.press(btn, "1234", 0)
    assert r.state() == state and m == [{"transaction": 0, "mode": SA[btn]}, {"mode": SA[btn], "audiblenotif": 1}]
    # same mode again: Alarmo silent, keypad still answered
    assert await r.press(btn, "1234", 8) == [{"transaction": 8, "mode": SA[btn]}]
    m = await r.press("disarm", "1234", 255)
    assert r.state() == "disarmed" and m == [{"transaction": 255, "mode": "disarm"}, {"mode": "disarm", "audiblenotif": 1}]
    assert await r.press("disarm", "1234", 9) == [{"transaction": 9, "mode": "already_disarmed"}]
    assert "Error" not in caplog.text and "undefined" not in caplog.text

async def test_new_wrong_code(make):
    r = await make()
    assert await r.press("away", "9999") == [{"transaction": 7, "mode": "invalid_code"}]
    assert await r.press("away", "") == [{"transaction": 7, "mode": "invalid_code"}]
    await r.press("away", "1234")
    assert await r.press("disarm", "12") == [{"transaction": 7, "mode": "invalid_code"}]
    assert r.state() == "armed_away"

async def test_new_codefree(make):
    r = await make(code_arm=False)
    await r.press("away", None); assert r.state() == "armed_away"
    assert (await r.press("disarm", ""))[0]["mode"] == "invalid_code"; assert r.state() == "armed_away"

@pytest.mark.parametrize("code", ["0123", "+12345678", "+ACF5678B", "1e10", "00001234"])
async def test_new_odd_codes(make, code):
    r = await make(codes=(code,))
    await r.press("away", code); assert r.state() == "armed_away"
    await r.press("disarm", code); assert r.state() == "disarmed"

async def test_new_exit_open_entry_trigger(make, hass):
    r = await make(exit_time=60, sensor="off")
    m = await r.press("away", "1234")
    assert m[0] == {"transaction": 7, "mode": "arm_all_zones"}
    assert m[1]["mode"] == "exit_delay" and m[1]["delay"] in (59, 60), m
    assert await r.press("day", "1234") == [{"transaction": 7, "mode": "not_ready"}]
    await advance_time(hass, 61); await r.settle()
    assert r.state() == "armed_away" and [m for _, m in r.sent()][-1]["mode"] == "arm_all_zones"
    hass.states.async_set("binary_sensor.door", "on"); await hass.async_block_till_done(); await r.settle()
    assert r.state() == "pending"; m = r.sent()[-1][1]
    assert m["mode"] == "entry_delay" and m["delay"] in (29, 30)
    await advance_time(hass, 31); await r.settle()
    assert r.state() == "triggered" and r.sent()[-1][1] == {"mode": "in_alarm", "audiblenotif": 1}
    assert (await r.press("disarm", "1234"))[0] == {"transaction": 7, "mode": "disarm"}

async def test_new_open_sensor(make):
    r = await make(sensor="on")
    assert await r.press("away", "1234") == [{"transaction": 7, "mode": "not_ready"}]; assert r.state() == "disarmed"

async def test_new_silent_mapping_unsupported(make):
    r = await make(exit_time=60, inputs={"sound_exit": False, "day_mode": "away", "night_mode": "vacation"})
    assert await r.press("night", "1234") == [{"transaction": 7, "mode": "not_ready"}]
    m = await r.press("day", "1234"); assert r.state() == "arming" and m[1]["audiblenotif"] == 0

async def test_new_special(make, hass):
    c1, c2, sos = (async_mock_service(hass, "test", x) for x in ("one", "two", "sos"))
    r = await make(codes=("1234", "5555"), inputs={"special_code_1": "0777", "special_action_1": [{"action": "test.one"}, {"delay": 5}],
        "special_code_2": "5555", "special_forward_2": True, "special_action_2": [{"action": "test.two"}], "emergency_action": [{"action": "test.sos"}]})
    await r.press("sos"); assert len(sos) == 1 and not r.sent()
    async_fire_mqtt_message(hass, "zigbee2mqtt/Keypad", json.dumps({"action": "arm_all_zones", "action_code": "0777", "action_transaction": 3}))
    await asyncio.sleep(1); assert len(c1) == 1 and r.state() == "disarmed" and r.sent()[0][1] == {"transaction": 3, "mode": "disarm"}
    await r.press("away", "5555"); assert len(c2) == 1 and r.state() == "armed_away"   # not blocked by the 5 s action
    await r.press("disarm", "077"); assert len(c1) == 1 and r.state() == "armed_away"

async def test_new_noise_resync_other_source(make, hass):
    r = await make()
    for p in ['{"battery":80,"tamper":false}', '{"action":""}', '{"action":null}', 'junk', '']:
        async_fire_mqtt_message(hass, "zigbee2mqtt/Keypad", p)
    async_fire_mqtt_message(hass, "zigbee2mqtt/bridge/state", '{"state":"offline"}')
    await hass.async_block_till_done(); await r.settle(); assert r.sent() == []
    async_fire_mqtt_message(hass, "zigbee2mqtt/bridge/state", '{"state":"online"}')
    await hass.async_block_till_done(); await r.settle(); assert r.sent()[0][1]["mode"] == "disarm"
    await hass.services.async_call("alarmo", "arm", {"entity_id": P, "code": "1234", "mode": "home"}, blocking=True)
    await hass.async_block_till_done(); await r.settle(); assert [m for _, m in r.sent()] == [{"mode": "arm_day_zones", "audiblenotif": 1}]

async def test_new_two_keypads(make):
    r = await make(extra=({"keypad_name": "Hall/Keypad 2", "keypad_id": 2},))
    async_fire_mqtt_message(r.hass, "zigbee2mqtt/Hall/Keypad 2", json.dumps({"action": "arm_day_zones", "action_code": "1234", "action_transaction": 5}))
    await r.hass.async_block_till_done(); await r.settle(); s = r.sent()
    assert [(t, m) for t, m in s if "transaction" in m] == [("zigbee2mqtt/Hall/Keypad 2/set", {"transaction": 5, "mode": "arm_day_zones"})]
    assert len(s) == 3

# ---- additions ----
@pytest.mark.parametrize("stand_in,codes", [("1234", ("1234",)), ("", ("1234", "6666"))])
async def test_add_duress(make, hass, stand_in, codes):
    c = async_mock_service(hass, "test", "duress"); sp = async_mock_service(hass, "test", "one")
    r = await make(codes=codes, inputs={"duress_code": "6666", "duress_alarmo_code": stand_in, "duress_action": [{"action": "test.duress"}],
        "special_code_1": "6666", "special_action_1": [{"action": "test.one"}]})
    for btn in ("away", "disarm", "disarm"):   # last one: already disarmed
        n = len(c); m1 = await r.press(btn, "6666"); assert len(c) == n + 1
        s1 = r.state()
        # same press with the normal code from the same starting point gives the same feedback
        if btn == "away": await r.press("disarm", "1234")
        elif len(m1) == 2: await r.press("away", "1234")
        n = len(c); assert await r.press(btn, "1234") == m1 and r.state() == s1 and len(c) == n
    assert not sp
    if stand_in: 
        await r.press("away", "6666"); assert hass.states.get(P).attributes["changed_by"] == "User0"

@pytest.mark.parametrize("exit_ok", [True, False])
async def test_add_refused_exit(make, hass, exit_ok):
    c = async_mock_service(hass, "test", "refused")
    r = await make(exit_time=60, sensor="off", exit_ok=exit_ok, inputs={"arm_refused_action": [{"action": "test.refused", "data": {"s": "{{ trigger.event.data.sensors }}"}}]})
    await r.press("away", "9999"); assert not c
    await r.press("away", "1234"); assert r.state() == "arming"
    import time; seen = []; pub = r.mqtt.async_publish
    async def watch():
        n = 0
        while True:
            for call in pub.call_args_list[n:]: seen.append((time.monotonic(), json.loads(call.args[1])["arm_mode"]["mode"])); n += 1
            await asyncio.sleep(0.02)
    w = asyncio.get_running_loop().create_task(watch())
    hass.states.async_set("binary_sensor.door", "on"); await asyncio.sleep(0.3)
    if exit_ok: assert r.state() == "arming"; await advance_time(hass, 61)
    await asyncio.sleep(8); w.cancel()
    assert r.state() == "disarmed" and [m for _, m in seen] == ["disarm", "not_ready", "disarm"], seen
    assert 4.8 < seen[2][0] - seen[1][0] < 5.5, seen
    assert len(c) == 1 and c[0].data["s"] == ["binary_sensor.door"]

async def test_add_refused_from_keypad(make, hass):
    c = async_mock_service(hass, "test", "refused")
    r = await make(sensor="on", inputs={"arm_refused_action": [{"action": "test.refused"}]})
    assert await r.press("away", "1234") == [{"transaction": 7, "mode": "not_ready"}]; assert len(c) == 1
    assert await r.press("disarm", "1234") == [{"transaction": 7, "mode": "already_disarmed"}]; assert len(c) == 1

async def test_add_state_change_during_hold(make, hass):
    r = await make(sensor="on")
    await hass.services.async_call("alarmo", "arm", {"entity_id": P, "code": "1234", "mode": "away"}, blocking=True)
    await asyncio.sleep(1.5); assert [m["mode"] for _, m in r.sent()] == ["not_ready"]
    m = await r.press("day", "1234"); assert m[-1]["mode"] == "arm_day_zones"
    await asyncio.sleep(5); assert r.sent() == []

# ---- found in review ----
P2, MASTER = "alarm_control_panel.test_area_2", "alarm_control_panel.master"

async def test_master_panel(make):
    r = await make(panel=MASTER, areas=2)
    assert await r.press("away", "9999") == [{"transaction": 7, "mode": "invalid_code"}]
    m = await r.press("away", "1234"); assert m[0] == {"transaction": 7, "mode": "arm_all_zones"} and r.state(P2) == "armed_away"
    # one area switched to another mode: the master still reads armed_away, but Away must re-arm that area
    await r.alarmo("arm", P, mode="home"); assert (r.state(P), r.state(MASTER)) == ("armed_home", "armed_away")
    m = await r.press("away", "1234"); assert m[0] == {"transaction": 7, "mode": "arm_all_zones"} and r.state(P) == "armed_away"
    m = await r.press("disarm", "1234"); assert [x for x in m if "transaction" in x] == [{"transaction": 7, "mode": "disarm"}]
    assert {r.state(P), r.state(P2), r.state(MASTER)} == {"disarmed"}
    assert await r.press("disarm", "1234") == [{"transaction": 7, "mode": "already_disarmed"}]

@pytest.mark.parametrize("how", ["never loaded", "unloaded"])
async def test_alarmo_missing(make, hass, how):
    d, s1 = async_mock_service(hass, "test", "duress"), async_mock_service(hass, "test", "one")
    r = await make(load=how != "never loaded", inputs={"duress_code": "6666", "duress_alarmo_code": "1234", "duress_action": [{"action": "test.duress"}],
        "special_code_1": "7777", "special_forward_1": True, "special_action_1": [{"action": "test.one"}]})
    if how == "unloaded": hass.states.async_set(P, "unavailable"); hass.services.async_remove("alarmo", "disarm"); hass.services.async_remove("alarmo", "arm")
    assert await r.press("disarm", "6666") == [{"transaction": 7, "mode": "not_ready"}] and len(d) == 1
    assert await r.press("away", "7777") == [{"transaction": 7, "mode": "not_ready"}] and len(s1) == 1
    assert await r.press("away", "1234") == [{"transaction": 7, "mode": "not_ready"}]

async def test_entry_delay_shortened(make, hass):
    r = await make(sensor="off", second_door=10); await r.press("away", "1234")
    hass.states.async_set("binary_sensor.door", "on"); await hass.async_block_till_done(); await asyncio.sleep(2)
    m = [x for _, x in r.sent()]; assert len(m) == 1 and m[0]["delay"] in (29, 30), m
    hass.states.async_set("binary_sensor.door2", "on"); await hass.async_block_till_done(); await r.settle()
    m = [x for _, x in r.sent()]; assert len(m) == 1 and m[0]["mode"] == "entry_delay" and m[0]["delay"] in (9, 10), m

async def test_repeat_and_wrong_moment(make, hass):
    c = async_mock_service(hass, "test", "refused")
    r = await make(exit_time=60, sensor="off", inputs={"arm_refused_action": [{"action": "test.refused"}]})
    assert len(await r.press("away", "1234", 1)) == 2 and r.state() == "arming"
    assert await r.press("away", "1234", 2) == [{"transaction": 2, "mode": "arm_all_zones"}] and r.state() == "arming"
    assert await r.press("day", "1234", 3) == [{"transaction": 3, "mode": "not_ready"}]
    await advance_time(hass, 61); hass.states.async_set("binary_sensor.door", "on"); await hass.async_block_till_done(); await r.settle()
    assert r.state() == "pending"
    assert await r.press("away", "1234", 4) == [{"transaction": 4, "mode": "not_ready"}] and r.state() == "pending"
    assert await r.press("disarm", "9999", 5) == [{"transaction": 5, "mode": "invalid_code"}] and r.state() == "pending"
    assert (await r.press("disarm", "1234", 6))[0] == {"transaction": 6, "mode": "disarm"} and r.state() == "disarmed"
    assert not c

async def test_remapped_buttons_echo_request(make):
    r = await make(inputs={"day_mode": "away", "away_mode": "home"})
    assert await r.press("day", "1234") == [{"transaction": 7, "mode": "arm_day_zones"}, {"mode": "arm_all_zones", "audiblenotif": 1}]
    assert await r.press("day", "1234") == [{"transaction": 7, "mode": "arm_day_zones"}]
    assert await r.press("away", "1234") == [{"transaction": 7, "mode": "arm_all_zones"}, {"mode": "arm_day_zones", "audiblenotif": 1}]

async def test_empty_inputs_in_yaml(make):
    r = await make(codes=("1234", "6666"), inputs={"duress_code": "6666", "duress_alarmo_code": None, "special_code_1": None})
    await r.press("away", "1234"); await r.press("disarm", "6666"); assert r.state() == "disarmed"

@pytest.mark.parametrize("t", [None, "x", 256, 5000, -1])
async def test_odd_transaction(make, t):
    r = await make(); m = await r.press("away", "1234", t)
    assert r.state() == "armed_away" and m == [{"mode": "arm_all_zones", "audiblenotif": 1}]

async def test_stuck_actions_do_not_block_disarm(make, hass):
    stuck = [{"wait_for_trigger": [{"trigger": "event", "event_type": "never"}]}]
    r = await make(inputs={"emergency_action": stuck}); await r.press("away", "1234")
    try:
        for i in range(40): async_fire_mqtt_message(hass, "zigbee2mqtt/Keypad", '{"action":"emergency"}')
        await asyncio.sleep(1); r.sent()
        async_fire_mqtt_message(hass, "zigbee2mqtt/Keypad", json.dumps({"action": "disarm", "action_code": "1234", "action_transaction": 9}))
        await asyncio.sleep(1.5); assert r.state() == "disarmed" and r.sent()[0][1] == {"transaction": 9, "mode": "disarm"}
    finally:
        await hass.services.async_call("automation", "turn_off", {"entity_id": "automation.a"}, blocking=True)
