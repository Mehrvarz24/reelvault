# Architecture

Reelvault is deliberately small: one Python process, SQLite, ffmpeg. Every part
is a short module with one job, so you can read the whole codebase in an hour.

```
            upload                      transcode                    publish
client ──▶ app.py ──▶ uploads/<id> ──▶ worker.py + transcode.py ──▶ storage.py (local | s3 | plugin)
                │                              │
                │                         events.py ──▶ webhooks, plugins
                ▼
         db.py (SQLite: videos, sessions, transfers, markers)

viewer ──▶ /embed/<id>/<token>  (player.html: Plyr + hls.js, watermark, heartbeats)
       ──▶ /hls/<id>/<token>/…  (signing.py verifies; local files or presigned redirects)
       ──▶ /session/<id>/<token> (device limit, resume, watch stats)
```

| Module | Job |
|---|---|
| `config.py` | All settings, read from `REELVAULT_*` env vars. |
| `app.py` | FastAPI routes: management API (API key), signed playback, embed page, admin panel. |
| `signing.py` | HMAC tokens `<exp>.<sig>[.<viewer>[.<label>]]` that live in the URL path. |
| `transcode.py` | ffprobe + one ffmpeg pass → HLS ladder, thumbnail, seek-bar sprites. |
| `worker.py` | Background queue; resumes unfinished jobs on restart; emits events. |
| `storage.py` | `Storage` interface + `LocalStorage` + `S3Storage` (R2/B2/MinIO/AWS). |
| `events.py` | Tiny event bus (`video.ready`, `session.blocked`, …). |
| `plugins.py` | Discovers storage backends and plugins via Python entry points. |
| `db.py` | Video library, status transitions and viewer sessions. |
| `review.py` | Authenticated marker API. Only published chapters enter player configuration. |
| `uploads.py` | Sequential chunk commits, transfer table and atomic handoff to the existing worker. |
| `static/studio/` | Browser modules for the library, transfer queue, dialogs, language and API client. |
| `static/` | `player.html`, `admin.html` and the bundled player libraries. No build step. |

## Design rules

1. **The token is in the path.** Relative URLs inside playlists inherit it, so no playlist rewriting and any CDN/player works.
2. **No build step for the front end.** Plain HTML/JS in `static/`; anyone can edit it.
3. **No required external services.** Local disk + SQLite by default. S3, Redis, Postgres etc. are optional backends/plugins.
4. **New features go through extension points first** (events, storage backends, plugins). The core only grows when a feature can't be built outside it.
5. **Never trust the viewer.** Everything the player shows (watermark, viewer id) comes from the signed token.
