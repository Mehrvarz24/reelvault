# Good first issues

Each of these is small, self-contained and has an obvious test. Comment on the
matching GitHub issue before starting so two people don't do the same one.

1. **Search by course** using a metadata filter with a database test.
2. **Rename a video**: `PATCH /v1/videos/{id}` for `title` and `metadata`, plus an edit button in the admin panel.
3. **Favicon and Open Graph tags** for the embed page so shared links look nice.
4. **Keyboard shortcut help** overlay in the player (`?` key).
5. **High contrast palette** with automated contrast checks.
6. **New Studio locale** with a mobile layout check.
7. **`reelvault doctor` command** that checks ffmpeg, disk space, env vars and prints fixes.
8. **Upload from URL**: `POST /v1/videos/from-url` that downloads with size limit and timeout.
9. **Chapter import** from a validated WebVTT file.
10. **Prometheus `/metrics`**: queue length, videos by status, live sessions.
11. **Docker image on GHCR** via a release workflow.
12. **Example plugin: Telegram notification** when a video is ready.
