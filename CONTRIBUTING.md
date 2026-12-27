# Contributing to Reelvault

Thanks for helping! Small PRs are very welcome. Fixes, docs and tests count as much as features.

## Set up (5 minutes)

You need Python 3.10+ and ffmpeg.

```bash
git clone <your fork> && cd reelvault
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]" ruff
pytest -q          # all tests should pass
ruff check .       # lint
```

Run it locally:

```bash
REELVAULT_SECRET_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(48))") \
REELVAULT_API_KEY=dev-key-1234567890 REELVAULT_BASE_URL=http://localhost:8080 reelvault
# open http://localhost:8080/admin and sign in with dev-key-1234567890
```

## Where to start

- Read [ARCHITECTURE.md](ARCHITECTURE.md) (one page).
- Pick an issue labelled **good first issue**, or one from [docs/good-first-issues.md](docs/good-first-issues.md).
- Want to add something big (DRM, a new storage, Telegram uploads)? Check [docs/plugins.md](docs/plugins.md); most features can ship as a plugin without changing the core.

## Pull requests

1. One change per PR; describe *why* in the description.
2. Add or update a test in `tests/` (tests use a short generated clip, so they run in seconds).
3. `pytest -q` and `ruff check .` must pass (CI runs both).
4. Update `CHANGELOG.md` under **Unreleased**.
5. New settings go in `config.py`, `.env.example` and the README table.

## Code style

- Plain, readable Python. Type hints where they help. No clever metaprogramming.
- Keep library SQL in `db.py` and transfer transactions in `uploads.py`. Register routes through `app.py` or a plugin. ffmpeg only in `transcode.py`.
- Front end: vanilla JS in `static/`, no build tools, no new CDN dependencies.

## Security issues

Please don't open public issues for vulnerabilities, see [SECURITY.md](SECURITY.md).

By contributing you agree your work is released under the MIT license.

## Browser regression test

To exercise the real Studio queue, FFmpeg and HLS playback in an isolated
temporary server, run the following in a development environment with Chromium
and H.264 playback support.

```sh
python -m pip install playwright
CHROMIUM_PATH=/usr/bin/chromium pytest -q tests/browser_smoke.py
```

The test disconnects after one chunk, reloads the page, rejects a different file
of the same size, resumes, plays the result, creates sharing links and checks the
mobile view. It creates temporary credentials and uses a separate data directory.

If your organization requires a TLS inspection certificate, BuildKit can mount
its trusted CA bundle only during Python dependency installation.

```sh
docker build --secret id=pip_ca,src=/etc/ssl/certs/ca-certificates.crt -t reelvault:local .
```
