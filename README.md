# Mira — private Telegram media bot

Send Mira a video or audio page link. She asks whether you want **audio** 🎵
or **video** 🎬, which resolution, and which soundtrack when there are
several. After delivery, a **Delete from server** button frees the disk.

Private by design: every user must enter an access password (`/start`) before
anything else works.

## Quick start (Docker)

1. Talk to [@BotFather](https://t.me/BotFather): `/newbot`, then `/setname`
   to call it **Mira** (usernames can't all be renamed, the display name is
   what people see).
2. Get your numeric Telegram ID (e.g. [@userinfobot](https://t.me/userinfobot)).
3. Copy the config and fill it in:

```bash
cp .env.example .env
# edit .env: BOT_TOKEN, ACCESS_PASSWORDS, ADMIN_IDS
```

4. Run it:

```bash
# 50 MB uploads, token only
docker compose up -d --build

# 2 GB uploads (needs api_id/api_hash from https://my.telegram.org)
docker compose -f docker-compose.local.yml up -d --build
```

5. Open the bot, `/start`, enter the password, send a link.

## Commands

| Who | Command | What |
|-----|---------|------|
| User | `/start`, `/help` | Activate, show help |
| User | `/cancel` | Drop the current request |
| Admin | `/users` | List authorized users |
| Admin | `/revoke <id>` | Remove a user's access |
| Admin | `/disk` | Storage usage |
| Admin | `/cleanup` | Run retention cleanup now |

## Configuration

See `.env.example` for every variable. The important ones:

- `ACCESS_PASSWORDS` — comma-separated; give each friend their own so you
  can rotate individually. 5 wrong tries in 10 minutes = 15-minute lockout.
- `MAX_UPLOAD_MB` — 50 on the cloud API, 2000 with the local Bot API sidecar.
- `RETENTION_HOURS` — temp files older than this are deleted hourly (24 default).
- `POT_BASE_URL` — PO token provider sidecar (set automatically in compose).
  Lets yt-dlp mint YouTube proof-of-origin tokens itself so downloads work
  from flagged server IPs without login cookies.
- `YTDLP_PROXY` — egress proxy for YouTube traffic. Compose defaults to the
  WARP sidecar (`socks5h://warp:1081`), which gives YouTube a clean Cloudflare
  IP. Set empty to go direct, or point at your own proxy.
- `COOKIES_FILE` — path to a `cookies.txt` (Netscape format) exported from a
  burner account. YouTube often demands this from server IPs; without it
  expect "I couldn't read that link" errors. On Coolify, set
  `YOUTUBE_COOKIES_B64` instead (the base64 of the file, single line) — the
  bot writes it to `/data/cookies.txt` (mode 600) at startup.

## Coolify

Deploy `docker-compose.yaml` (or the `.local` variant) as a Docker Compose
service. No public port is needed — the bot uses long polling. Mount a
persistent volume at `/data` and set the secrets from `.env.example` in the
Coolify UI.

## Development

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest tests/ -q
BOT_TOKEN=dummy ACCESS_PASSWORDS=pw .venv/bin/python -m app.main --check
```

Tests are the spec: `tests/` covers config, auth lockout, format catalog,
URL guards, the database, retention cleanup, downloads (stubbed yt-dlp),
and keyboard payloads.
