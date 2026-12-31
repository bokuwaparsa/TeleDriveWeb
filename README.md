# TeleDriveWeb

<p align="center">
  <img src="static/favicon.svg" alt="TeleDriveWeb" width="80">
</p>

**A secure web panel for [TeleBotDrive](https://github.com/bokuwaparsa/TeleBotDrive/)** —
manage your Telegram-channel-backed virtual drive from the browser.

Log in once with your bot credentials and get a full admin panel: browse every
file, upload & download (heavy files included), rename, move, delete, and
create revocable public share links — all through a Telegram-inspired glass
UI with dark & light themes.

---

## Features

- **Credential login** — `TELEGRAM_BOT_TOKEN`, `TELEBOTDRIVE_CHANNEL_ID` and
  `TELEBOTDRIVE_OWNER_ID` are verified against the Telegram Bot API before a
  session is issued. **Nothing is ever posted to the channel on connect.**
- **Full file access** — the whole drive tree (restored from the pinned
  `index.tbd.json` mirror in your channel), with folder navigation,
  breadcrumbs, search and sorting.
- **Chunked uploads from the browser** — files are sliced into 8 MiB parts
  and stored as TeleBotDrive `.tbdpart` messages, so the desktop/WebDAV
  client stays fully compatible. Progress, speed and cancel included.
- **Streaming downloads with HTTP Range** — multi-GiB files are reassembled
  on the fly, part by part; nothing is buffered whole. Resume and seek work.
- **Public share links** — one click creates a `/s/<token>` URL that streams
  the file to anyone; revoke it any time. Links are automatically removed
  when their file is deleted.
- **File management** — create folders, rename, move, delete (channel
  messages are cleaned up), and send single-part files straight to the
  owner's Telegram chat.
- **Persistent sessions** — AES-256-GCM encrypted, HttpOnly, SameSite cookie
  (30 days, sliding) — no re-login on every visit — plus a real logout that
  revokes the session server-side.
- **Two themes** — dark (black & Telegram blue) and light (white & blue),
  glassmorphism, RTL Persian UI, fully responsive.

## Security

* Credentials **are** the authentication (single-tenant admin panel).
* Session cookie payload is encrypted with a key generated on first run
  (`data/secret.key`); sessions carry a `jti` so logout revokes them.
* CSRF token bound to the session is required on every mutating request,
  plus an Origin check.
* Login is rate-limited per IP (8 attempts / 10 minutes).
* Strict headers: CSP without inline scripts, `X-Frame-Options: DENY`,
  `nosniff`, `Referrer-Policy: no-referrer`.
* Bot tokens are scrubbed from logs; credentials never appear in URLs.
* After every index change a fresh mirror is pinned in the channel (same
  mechanism as the desktop client) so all your machines stay in sync.

## Quick start

```bash
pip install -r requirements.txt
python app.py            # listens on $PORT (default 8080)
```

Open `http://localhost:8080`, enter your bot token, channel id and owner id,
and you're in.

## Deploy to Railway

The repo ships with `railway.json` (Railpack build, `/healthz` healthcheck):

```bash
railway init --name TeleDriveWeb
railway up -s TeleDriveWeb
railway domain
```

No environment variables are required — everything is entered at login and
persisted encrypted in the data dir.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `PORT` | `8080` | Server port |
| `TDW_DATA_DIR` | `./data` | Session key, index, share registry |

> **Note:** Railway's filesystem is ephemeral — attach a volume mounted to
> the data dir if you want share links and sessions to survive redeploys.

## Architecture

```
browser ── HTTPS ──▶ TeleDriveWeb (aiohttp)
                      ├─ telebotdrive core (vendored, MIT) ── Bot API ──▶ your private channel
                      │    ├─ SQLite index  (paths ↔ message_id / file_id)
                      │    └─ pinned index.tbd.json mirror (sync & recovery)
                      ├─ sessions: AES-256-GCM cookie + CSRF + rate limit
                      └─ shares: public /s/<token> streaming (revocable)
```

The Telegram core is vendored from
[bokuwaparsa/TeleBotDrive](https://github.com/bokuwaparsa/TeleBotDrive/)
(`telebotdrive/` package): Bot API client, SQLite index, chunked storage and
the pinned-mirror sync. Files larger than 8 MiB are stored as
`name.tbdpart0000 …` messages exactly like TeleBotDrive does, keeping every
part under the 20 MB Bot API download cap.

## License

MIT — see [LICENSE](LICENSE).
