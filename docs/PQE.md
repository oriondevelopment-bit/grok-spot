# Post-quantum encryption provider interface

NOIC mesh, intercom Drop In, and companion sync need a **swappable** crypto
provider. This repo does **not** invent a cipher.

| Backend | What it is |
| --- | --- |
| `unconfigured` (default) | Honest no-op. Encrypt raises `PQENotConfigured`. TLS 1.3 still covers HTTP/WebSocket. |
| `classical` | Optional `cryptography` extra: **X25519 + AES-256-GCM** (not post-quantum). |
| `pqe.plugin` | Import path for NOIC Security’s library once the algorithm is confirmed. |

```yaml
pqe:
  backend: unconfigured
  plugin: null
  # plugin: noic_security.pqe:Provider
```

A plugin must expose:

- `name`, `kem_algorithm`, `aead_algorithm`, `post_quantum`
- `generate_keypair`, `encapsulate`, `decapsulate`, `seal`, `open`

`post_quantum=True` is only accepted with a standard KEM name (`ML-KEM-*`,
Kyber*, Classic-McEliece*, …). Frames use the `GROK-PQE/1` envelope (header +
length-prefixed blobs) — a container, not an algorithm.
