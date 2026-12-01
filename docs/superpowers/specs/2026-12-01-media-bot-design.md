# Mira Media Bot — Design

**Date:** 2026-12-01
**Status:** Approved by request (build on Coolify)

## Intent

A private Telegram bot that turns a YouTube link into a downloadable audio or
video file. It runs on the owner's Coolify server, is invisible to strangers
without the access password, and lets the owner free disk space from Telegram
after a file has been delivered.

## Goals

- Send a YouTube link → choose **audio** or **video**.
- Video: choose an available resolution (up to 1080p by default; H.264/AAC MP4
  so it plays on iPhone and macOS).
- Audio: choose a soundtrack when the video has more than one audio track;
  otherwise convert the best audio to MP3 with title/artist tags.
- After delivery, a **Delete from server** button removes the temporary file.
- Password activation: `/start` asks for a password; only users who enter a
  configured password are persisted and allowed to download.
- Admin can list authorized users, revoke access, inspect disk usage, and run
  cleanup.
- Optional 2 GB uploads through a local Telegram Bot API server.
- Neutral naming everywhere: no "YouTube", "downloader", or "yt-dlp" in the
  bot display name, Coolify app name, or container name.

## Non-goals

- Public multi-tenant bot, payments, or quotas.
- Playlists, channels, live streams, or bulk downloads.
- DRM circumvention, Spotify/Apple Music, or non-YouTube sites by default.
- A web UI. All interaction is Telegram.

## Anti-goals

- A stranger can use the bot without the password.
- Temporary media accumulates forever or fills the server disk.
- A bot check or failed download leaves a half-written file behind.
- Uploading a VP9/AV1 MP4 that iOS refuses to play.

## Constraints

- Telegram cloud Bot API: 50 MB max bot upload.
- Local Bot API server: 2 GB max, needs `api_id`/`api_hash` from
  my.telegram.org and an `aiogram/telegram-bot-api` sidecar.
- YouTube frequently requires cookies or a PO token from datacenter IPs. The
  bot supports a mounted `cookies.txt` and configurable extractor args.
- yt-dlp needs a JavaScript runtime for YouTube; Deno is installed in the
  image.
- Coolify API token currently available to the agent is read-only; deployment
  needs a token with `write` + `deploy` abilities.

## Architecture

```
Telegram ──long poll──> bot (aiogram 3)
                          ├─ auth gate (password, SQLite users)
                          ├─ yt-dlp probe (title, formats, audio tracks)
                          ├─ inline keyboards (audio/video, resolution, track)
                          ├─ yt-dlp download + ffmpeg (MP3 or MP4)
                          ├─ upload via cloud API or local Bot API
                          ├─ delete button + hourly retention cleanup
                          └─ /data volume (SQLite + job files)
```

- Python 3.12, aiogram 3, yt-dlp, ffmpeg, Deno, aiosqlite.
- One worker process; a global semaphore limits concurrent downloads (default 2).
- Job files live in `/data/jobs/<uuid>/`; metadata in `/data/mira.db`.
- Retention default 24 h; the delete button removes a job immediately.
- Coolify deployment: Docker Compose service (bot + optional local Bot API),
  no public HTTP port, long polling only.

## Auth model

- `ACCESS_PASSWORDS` is a comma-separated list (one per friend if desired).
- Unauthorized text is treated as a password attempt.
- 5 failures / 10 min → 15 min lockout.
- Success stores `user_id`, username, and timestamp in SQLite.
- `ADMIN_IDS` are always authorized and can use admin commands.
- `ALLOWED_USER_IDS` is an optional hard whitelist; empty means "anyone with
  the password".
- Passwords are compared with `hmac.compare_digest`; they are never logged.

## Delivery and deletion

- Cloud mode: files > `MAX_UPLOAD_MB` (default 50) are refused before upload;
  the bot suggests a lower resolution and deletes the temp file.
- Local mode: `MAX_UPLOAD_MB=2000`.
- After upload, the media caption carries a `🗑 Delete from server` button.
- The button is owner/admin-only, removes the job directory, and edits the
  caption to confirm. The Telegram copy is untouched.
- Hourly cleanup removes jobs older than `RETENTION_HOURS` and orphan files.

## Naming

- Bot display name: **Mira** (set in BotFather; username without YouTube terms).
- Coolify project: `Utilities`; service/app: `mira-media`; container: `mira-bot`.
- Repo may be `mira-media`; internal code references "Mira", never the blocked
  words in user-facing strings.

## Open deployment inputs

- Telegram bot token from BotFather.
- Numeric Telegram admin user ID.
- Access password(s), or let the agent generate one.
- Optional `api_id` / `api_hash` for 2 GB mode.
- Coolify API token with write+deploy, or the owner creates the resource in the
  Coolify UI and the agent supplies the compose file.
