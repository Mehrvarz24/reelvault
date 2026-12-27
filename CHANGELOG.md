# Changelog

## Unreleased

## 0.5.0
- Arabic, Turkish, French and Spanish alongside Persian and English, five themes and system mode.
- Private review notes, resolution state, JSON exports and published chapters.
- Six-second review loops and start-time sharing.
- Per-rendition payload measurements, Studio budget picker and separate audio HLS.
- Additive database migration and nginx example for signed audio access.

## 0.4.0
- Resumable upload API and Studio transfer queue with verified re-selection.
- English and Persian Studio, library search and filters, lazy thumbnails, conversion retry.
- Plugin-based JSON reports and viewer progress example.
- Local Docker configuration helper and session-only admin key storage.
- Initialize Plyr before attaching the HLS MediaSource to avoid a redundant blob request.

## 0.3.0
- Plugin system: event bus, `reelvault.plugins` and `reelvault.storage` entry points, example plugin.
- Contributor docs: ARCHITECTURE, CONTRIBUTING, plugins guide, good first issues, CI.
- Fixed nginx example regex (must be quoted).

## 0.2.0
- Moving signed watermark, device limit, seek-bar previews, resume, watch stats.
- S3-compatible storage (Cloudflare R2, B2, MinIO, AWS) with presigned segment redirects.
- Admin panel at `/admin`. Player libraries bundled (no CDN).

## 0.1.0
- Upload API, HLS ladder, signed expiring playback, webhooks, embed page, WordPress plugin.
