# Plain-text memory (`MEMORY.md`)

`grok-spot.db` is still the runtime SQLite store. Beside it, grok-spot keeps a
human-readable twin:

```
~/.local/share/grok-spot/grok-spot.db
~/.local/share/grok-spot/MEMORY.md
```

Override with `memory.markdown_path` in `config.yaml`.

- Every SQLite write exports Markdown.
- If `MEMORY.md` is newer than the database on startup, it is imported.
- The 480×480 **MEMORY** panel (Settings → title → MEMORY) shows a short summary.
- The phone UI at `http://grok-spot.local:8742/` lets you edit the full file.

Do not put API keys in `MEMORY.md`. Export/import of a sanitized config bundle
includes this Markdown so another Spot can clone household memory without secrets.
