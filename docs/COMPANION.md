# Live Agent Companion Mode

The Echo Spot can show a Cursor / Grok Bot run as it happens: steps on the
480×480 face, a wink + chime when a task finishes, and a Usage & Reset ring.

## On the Spot

Companion HTTP listens on **port 8742** (WebSocket on **8743**).

- `GET  http://grok-spot.local:8742/` — phone Settings + memory UI (vanilla HTML)
- `GET  http://grok-spot.local:8742/status`
- `GET  http://grok-spot.local:8742/health`
- `GET  http://grok-spot.local:8742/usage`
- `GET  http://grok-spot.local:8742/api/status` — companion + privacy badge + usage + peers
- `POST http://grok-spot.local:8742/api/settings` — voice/persona/language/mute/mesh/firewall
- `GET/PUT http://grok-spot.local:8742/api/memory` — `MEMORY.md`
- `GET/POST http://grok-spot.local:8742/api/config/export|import` — sanitized clone bundle
- `POST http://grok-spot.local:8742/companion/events`  `{"type":"step","title":"Running tests","status":"running"}`
- `POST http://grok-spot.local:8742/companion/complete` `{"title":"Done"}`

Avahi overlay advertises `_http._tcp` and `_grok-spot._tcp`. Optional Python
extra: `pip install 'grok-spot[companion]'` for zeroconf from the daemon itself.

Settings → title → **COMPANION** toggles the hub. **USAGE** opens the circular
countdown (local session minutes + monthly reset day — not billed xAI data).

When a `done` event arrives, the Grok Bot **winks** (left visor closes) and the
Spot plays the existing timer chime (or a short voice line if a session is idle).

## Desktop watcher

```bash
grok-spot-watch status --host grok-spot.local
grok-spot-watch step "Applying overlay"
grok-spot-watch done "Flash complete"
grok-spot-watch tail ./agent-events.jsonl
```

JSONL lines look like `{"type":"step","title":"pytest","status":"running"}`.

## Grok Spot Mini (ESP32-C3)

Scaffold in `firmware/grok-spot-mini/`. Copy `include/config.h.example` to
`include/config.h` (gitignored), then PlatformIO build. It polls `/status` and
chirps on wink. Needs the physical keychain PCB before it is more than a plan.

## Still needs the physical Spot

- Confirm mDNS `grok-spot.local` on the TECHO5 image (avahi may need installing)
- Confirm wink readability on the 480×480 panel in room light
- Point a real agent log at `grok-spot-watch tail`
