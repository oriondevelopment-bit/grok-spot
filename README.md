# grok-spot

![Grok Bot animated face cycling through idle, listening, thinking, and speaking](assets/grok-bot-animated.gif)

![Grok Bot idle, listening, thinking, and speaking states on the 480×480 round screen](assets/grok-bot-states.png)

Standalone **Direct Grok Voice 3.0 Realtime** home assistant daemon for a rooted Amazon Echo Spot 1st gen (`VN94DQ`, codename `rook`, 2.5" 480×480 round screen). The same daemon runs on macOS, Linux, and Windows so you can test the full voice loop on a computer before flashing hardware.

grok-spot talks straight to `wss://api.grok.com/v1/realtime?model=grok-voice-latest`. It stays idle on-device until a wake word, push-to-talk key, or always-on trigger fires, then opens a paid realtime session and closes it after silence or a goodbye.

This is a CLI / daemon / device UI project. It is not a hosted web app.

## Architecture

```mermaid
flowchart LR
    Mic[Mic / PTT / wake word] --> Wake[Wake detector]
    Wake -->|idle until trigger| Daemon[grok-spot daemon]
    Daemon -->|open session| RT[Grok Voice Realtime WS]
    RT -->|PCM16 24 kHz| Spk[Speaker]
    RT -->|function calls| Tools[Local tools]
    Tools --> Mem[(SQLite memory)]
    Tools --> Tasks[Timers / reminders / todos]
    Tools --> HA[Home Assistant REST]
    Daemon --> UI[480x480 circular UI]
    HW[Echo Spot mute / buttons] --> Daemon
```

Session lifecycle, which is how API cost stays in check (Grok Voice is billed per minute, currently **$0.08/min**):

1. The process sits idle locally. No WebSocket is open.
2. Wake word, `Space` / `Enter`, `--ptt`, or `--always-on` starts a session.
3. Audio streams as PCM16 at 24 kHz with server VAD. Barge-in cancels playback.
4. Tool calls run locally (memory, timers, Home Assistant) and results go back into the same session.
5. The socket closes after the idle timeout (default 20s of silence) or when the user says goodbye / stop.

## Desktop quickstart (about 2 minutes)

Python 3.10+ and a working microphone / speaker are enough.

```bash
git clone https://github.com/oriondevelopment-bit/grok-spot grok-spot
cd grok-spot
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[ui,dev]"
cp .env.example .env
cp config.example.yaml config.yaml
```

Put your key in `.env`:

```bash
XAI_API_KEY=your-xai-api-key
```

Start in push-to-talk mode so you can try it immediately:

```bash
export XAI_API_KEY=your-xai-api-key   # Windows: set XAI_API_KEY=...
grok-spot --ptt
```

Preview the round-screen animation without a key:

```bash
grok-spot --demo-ui
```

Press `Space` or `Enter` to open a session. Speak, then wait for the idle timeout or say “goodbye”. Use `--headless` over SSH. Use `--always-on` to skip the wake step while debugging.

Useful flags:

| Flag | Purpose |
| --- | --- |
| `--ptt` | Keyboard / push-to-talk wake |
| `--wake keyboard\|openwakeword\|always_on` | Wake backend |
| `--always-on` | Open sessions without a wake word |
| `--headless` | No 480×480 window |
| `--demo-ui` | Cycle the Grok Bot face through idle → listening → thinking → speaking → snarky |
| `--persona snarky\|jarvis\|friendly` | Persona preset |
| `--voice Ara\|Rex\|Sal\|Eve\|Leo` | Voice override |
| `--list-devices` | Show PortAudio devices |
| `--config path` | Alternate YAML config |

Optional extras:

```bash
pip install -e ".[wake]"   # openWakeWord
pip install -e ".[ui]"     # pygame circular preview
```

On Linux you may need PortAudio and SDL2:

```bash
# Debian / Ubuntu
sudo apt-get install -y portaudio19-dev libsdl2-dev
```

## Echo Spot 1st gen (`VN94DQ` / `rook`) hardware prep

**This process can permanently brick the device.** Many 2017 Spots have no recoverable BootROM USBDL path. Do this only on hardware you are willing to lose. grok-spot does not unlock or flash the Spot; it runs after the device is already on Linux.

Supported unlock targets (amonet-rook):

- Fire OS **5.5.6.9**
- Fire OS **5.5.5.2**
- Fire OS **5.5.3.4**

Anything else is refused by the unlocker. Confirm the model is the 2017 Spot (`VN94DQ` / `rook`), not the later Echo Spot.

### Unlock and Linux image

1. Read R0rt1z2’s unlock thread in full: [\[UNLOCK\]\[ROOT\]\[TWRP\]\[UNBRICK\] Amazon Echo Spot 2017 (rook)](https://xdaforums.com/t/unlock-root-twrp-unbrick-amazon-echo-spot-2017-rook.4754878/). The current package is **amonet-rook**. Follow that guide exactly. Do not interrupt the exploit after the grace period. Never flash bootloader / LK / preloader / TZ partitions yourself.
2. After TWRP is available, install a Linux userspace. The maintained Alpine image for this device is **[TECHO5 Spot](https://github.com/HuskerMinion/techo5-spot)** ([getting started](https://github.com/HuskerMinion/techo5-spot)). TECHO5 replaces Fire OS with Alpine and already owns the mics, speaker, and round panel on that image; grok-spot is a separate Python daemon you can run on that Linux userspace (or on another rooted rook image that exposes ALSA / a framebuffer).
3. Confirm audio devices (`grok-spot --list-devices`) and the 480×480 panel before enabling the service.

Hardware notes used by this repo:

- Display: 480×480, driven here as a circular 480×480 UI
- Mute: `/sys/devices/soc/10010000.keypad/privacy_state` when `hardware.echo_spot: true`
- CPU / RAM: MT8163-class, 2 GB RAM on confirmed units — keep the UI and wake model light

### Install the daemon on the Spot

Copy this repository onto the device, then:

```bash
sudo sh deploy/install-spot.sh
```

The helper:

- creates `/opt/grok-spot/.venv`
- installs the package
- writes `/etc/grok-spot/config.yaml` and `/etc/grok-spot/grok-spot.env`
- installs `deploy/openrc/grok-spot` on Alpine / TECHO5, or `deploy/systemd/grok-spot.service` on systemd images

Edit the env file with `XAI_API_KEY`, then:

```bash
# Alpine / TECHO5
rc-service grok-spot start

# systemd
systemctl start grok-spot
```

The on-device service starts with `--headless` only if you keep that flag in the unit file. For the round panel, drop `--headless` and make sure pygame / SDL can open the framebuffer or DRM device.

## Persona and memory

Built-in personas live in `src/grok_spot/personas/`:

| Preset | Default voice | Manner |
| --- | --- | --- |
| `snarky` (default) | Ara | Witty, dry, fast housemate. Helpful, never verbose. |
| `jarvis` | Leo | Calm, crisp, dry British-butler tone. |
| `friendly` | Eve | Warm, casual, concise. |

`config.yaml`:

```yaml
persona:
  preset: snarky
  custom_instructions: null   # set a full prompt to replace the preset
  voice: null                 # or Ara / Rex / Sal / Eve / Leo
```

Household memory is a local SQLite database (`memory.db_path`). Grok Voice receives these tools:

- `remember_fact(content, category, person_name=None)`
- `recall_memory(query, person_name=None)`
- `forget_fact(fact_id_or_query)`
- `upsert_person(name, notes, preferences=None)`
- `list_people()`

On connect, grok-spot injects a compact summary of known people, top facts, and recent session notes into the realtime `instructions` so the model already knows who lives in the house.

Say things like “remember that Jordan is allergic to peanuts” or “what do we know about Alex?”

## Timers, reminders, todos

Local tools, also stored in SQLite:

- `set_timer`, `cancel_timer`, `list_timers` — a finished timer plays a synthesized chime and updates the screen
- `add_reminder`, `list_reminders`, `complete_reminder`
- `add_todo`, `list_todos`, `complete_todo`
- `get_current_time`

## Home Assistant (optional)

Set both variables and the REST bridge turns on automatically:

```bash
HA_URL=http://homeassistant.local:8123
HA_TOKEN=your-long-lived-access-token
```

Tools:

- `ha_get_state(entity_id)`
- `ha_call_service(domain, service, entity_id, data=None)`
- `ha_list_entities(domain=None)`

Create a long-lived token in Home Assistant under your profile. Keep the token on the device, not in git.

## Wake word and audio

| Backend | When to use |
| --- | --- |
| `keyboard` | Desktop testing. `Space` / `Enter`, or `--ptt`. |
| `openwakeword` | On-device or desktop wake word. Optional dependency. |
| `always_on` | Direct session testing. |

Audio uses `sounddevice` / PortAudio. Configure sample rate, input device, and output device in `config.yaml`. While the assistant is speaking, the mic is muted or ducked to reduce echo. On a Spot, the hardware mute switch is honored when `hardware.echo_spot` is true.

## Round UI

The preview window is 480×480 and masked to a circle so it matches the Spot panel. A procedural headset Grok Bot sits in the center: slate-gray round head, charcoal over-ear headphones, cyan earcup lights, half-lidded visor eyes, minimal chin traces, and the signature smirk.

- **Idle:** gentle float, blinks, glance shifts, compact clock under the bot
- **Listening:** head perks up, eyes open wider, left-earcup sound waves pulse with mic level, cyan edge ring
- **Thinking:** eyes squint and glance side to side; earcup lights alternate
- **Speaking:** mouth opens with TTS energy and the headphones bounce; snarky persona keeps the smug half-lid and cheeky smirk
- **Timer / alert:** amber earcup lights, wide eyes, bouncing head
- **`--demo-ui`:** preview every state with no API key or microphone
- **`--headless`:** no display required

Re-render the README / social assets from the same pygame renderer:

```bash
python scripts/render_logo_assets.py
```

## Development

```bash
pip install -e ".[ui,dev]"
pytest
```

The test suite covers SQLite memory, timers / reminders / todos / scheduler expiry, persona prompts, mocked Home Assistant HTTP, and the realtime protocol (session payload, event parsing, tool-call dispatch) with a fake WebSocket.

## Configuration reference

See [`config.example.yaml`](config.example.yaml) and [`.env.example`](.env.example).

Secrets stay in the environment:

- `XAI_API_KEY` (required for live sessions)
- `HA_URL` / `HA_TOKEN` (optional)
- `GROK_SPOT_CONFIG` / `GROK_SPOT_DB` (optional path overrides)

## License

MIT. See [LICENSE](LICENSE).

Amazon, Echo, Echo Spot, Fire OS, Grok, xAI, and Home Assistant are trademarks of their respective owners. This project is independent and is not endorsed by Amazon or xAI.
