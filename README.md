# Reelvault

[راهنمای فارسی](README.fa.md) · [Upload API](docs/uploads.md) · [Extend Studio](docs/plugins.md)

## 0.5 · Review and low-data playback

[Studio guide and API](docs/studio.md) · [Change log](CHANGELOG.md)

- Leave private time-coded notes, loop a six-second edit, resolve feedback and
  publish chapters to viewers. Share a timestamp without the private note.
- Enter a data budget and pick a rendition using measured segment sizes.
  New videos with sound also get a separate 48 kb/s mono audio stream.
- Choose English, Persian, Arabic, Turkish, French or Spanish. Studio includes
  five palettes and automatic system light/dark mode.

## Pick up where an upload stopped

Studio at `/admin` keeps confirmed chunks across connection failures and server
restarts. Reopen Uploads and choose the original file to continue. Browse the
whole library by title, ID or status, retry failed conversions and download
plugin reports. The admin interface supports grid and list
views, and ships its own fonts and icons.

## What Reelvault does

**A small, self-hosted Mux / Cloudflare Stream.** Upload a video, get adaptive HLS
and signed, expiring playback links, all on one VPS. No per-minute billing.

- `POST /v1/videos` uploads a file; ffmpeg packages it into an HLS ladder (1080p/720p/480p/360p, never upscaled) plus a thumbnail.
- `POST /v1/videos/{id}/playback` mints a **signed, expiring** URL (optionally bound to a viewer id).
- The token lives in the URL *path*, so every segment request is checked and any HLS player or CDN just works. No playlist rewriting, no cookies.
- Webhooks (`video.ready`, `video.failed`) signed with HMAC.
- Embeddable player page (`/embed/{id}/{token}`) and a WordPress plugin (`[reelvault id="..."]`) for course and membership sites.
- In production, nginx serves the files from disk and asks Reelvault only whether the token is valid (`deploy/nginx.conf`).

### Anti-piracy and viewer features (v0.2)

- **Moving watermark** with the viewer's e-mail, phone or order number, drawn inside the player (also in fullscreen) and signed into the link so it can't be edited. If someone hides it, playback pauses.
- **Device limit**: one viewer can watch on at most `REELVAULT_MAX_SESSIONS` devices at once; extra devices get a clear message.
- **Seek-bar previews**: sprite sheets + WebVTT generated on upload (Plyr, Video.js and Vidstack read them).
- **Resume** where the viewer stopped, on any device.
- **Watch stats** per video and per viewer: plays, watch time, how far each person got, IP count, who is watching now.
- **Cloudflare R2 / B2 / S3 storage**: segments are served by short-lived presigned redirects, so video bytes never touch your VPS.
- **Admin panel** at `/admin`: drag-and-drop upload with progress, previews, share links, stats, delete.
- **No third-party CDN**: the player (Plyr + hls.js) is bundled, so it works on restricted networks too.

## Quick start

```bash
python3 configure.py  # creates .env once with random keys and a loopback binding
docker compose up -d --build
```

Open http://localhost:8080/admin and use REELVAULT_API_KEY from .env.
Before public use set REELVAULT_BASE_URL to the external HTTPS origin and
configure your reverse proxy to accept PATCH and at least 4 MiB request bodies.
For upgrades keep your .env and data directory. Back both up before deployment.
The new schema is additive. Existing admins must sign in again.

Without Docker (Python 3.10+ and ffmpeg, export real keys):

```bash
pip install .
REELVAULT_SECRET_KEY=... REELVAULT_API_KEY=... reelvault
```

## API

```bash
KEY=your-api-key
# upload
curl -H "Authorization: Bearer $KEY" -F file=@lesson1.mp4 -F title="Lesson 1" \
     -F metadata='{"course":"rust-101"}' http://localhost:8080/v1/videos
# status
curl -H "Authorization: Bearer $KEY" http://localhost:8080/v1/videos/<id>
# signed playback link, valid 2 hours, bound to a viewer
curl -X POST -H "Authorization: Bearer $KEY" \
     "http://localhost:8080/v1/videos/<id>/playback?ttl=7200&viewer=user-42"
# -> {"hls_url": ".../hls/<id>/<token>/master.m3u8", "embed_url": "...", "thumbnail_url": "...", "expires_at": ...}
# per-video stats
curl -H "Authorization: Bearer $KEY" http://localhost:8080/v1/videos/<id>/stats
# link with a watermark
curl -X POST -H "Authorization: Bearer $KEY" \
     "http://localhost:8080/v1/videos/<id>/playback?viewer=user-42&watermark=ali@example.com"
# list / delete
curl -H "Authorization: Bearer $KEY" http://localhost:8080/v1/videos
curl -X DELETE -H "Authorization: Bearer $KEY" http://localhost:8080/v1/videos/<id>
```

Mint links for viewers on your backend. Never give the management key to a viewer. The first-party admin UI is for trusted operators only.

### Webhooks

Set `REELVAULT_WEBHOOK_URL`. Each POST carries `X-Reelvault-Signature: sha256=<hmac of body with REELVAULT_SECRET_KEY>`.

## Configuration

See `.env.example`. The ladder is `height:kbps` pairs, e.g. `REELVAULT_LADDER=720:2800,360:700`.

## WordPress

Copy `wordpress/reelvault-embed` into `wp-content/plugins`, activate, fill in Settings → Reelvault,
then use `[reelvault id="VIDEO_ID"]`. Optional "logged-in users only" switch; links are minted per
viewer on the server.

## Extending and contributing

- [ARCHITECTURE.md](ARCHITECTURE.md): how it fits together, on one page
- [docs/plugins.md](docs/plugins.md): webhooks, plugins (events + your own routes), custom storage backends
- [CONTRIBUTING.md](CONTRIBUTING.md): set up in 5 minutes, PR checklist
- [docs/good-first-issues.md](docs/good-first-issues.md): small tasks to start with

```bash
pip install -e ".[dev]"
pytest -q && ruff check .
```

## Roadmap

- [ ] tus interoperability and upload-from-URL
- [ ] AES-128 segment encryption, optional Widevine/FairPlay plugin
- [ ] Auto-captions with whisper.cpp (plugin)
- [ ] AV1 / HEVC renditions
- [ ] Per-video domain allow-list
- [ ] Telegram bot uploader (plugin)
- [ ] Migration tool from Mux / Cloudflare Stream / Bunny

## License

MIT
