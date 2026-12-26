# Smart home / IoT

grok-spot can control lights, plugs, thermostats, locks, and sensors through
one tool set. Settings → title tap → **HA ON/OFF** is the master switch.

## Home Assistant (primary)

Set both, never commit them:

```bash
HA_URL=http://homeassistant.local:8123
HA_TOKEN=your-long-lived-access-token
```

Existing tools stay: `ha_get_state`, `ha_call_service`, `ha_list_entities`.

Unified tools (also used by voice):

- `smarthome_list(kind?)` — `light` | `plug` | `thermostat` | `lock` | `sensor`
- `smarthome_get(device_id)`
- `smarthome_set(device_id, action, data?)` — `on` / `off` / `toggle` / `lock` /
  `unlock` / `set_temperature`

## MQTT (local LAN)

Optional extra: `pip install 'grok-spot[iot]'`

```yaml
smarthome:
  mqtt:
    enabled: true
    host: 192.168.1.10
    port: 1883
    topic_prefix: grok-spot
```

Username / password from `MQTT_USERNAME` / `MQTT_PASSWORD` only.

Topic convention:

```
grok-spot/light/<name>/state     ← JSON or plain on/off
grok-spot/light/<name>/set
grok-spot/plug/<name>/...
grok-spot/thermostat/<name>/...
grok-spot/lock/<name>/...
grok-spot/sensor/<name>/...
```

## Matter

Direct Matter commissioning is **not** in this repo (it needs a controller such
as Home Assistant’s Matter hub or `python-matter-server`). Devices already
joined to Home Assistant are listed with `source=matter` when the entity looks
like a Matter device.

## LAN discovery

Best-effort SSDP M-SEARCH plus optional mDNS types (`_home-assistant._tcp`,
`_hap._tcp`, `_matter._tcp`, `_mqtt._tcp`, `_noic-mesh._tcp`). Discovery is
read-only; control still goes through HA or MQTT.
