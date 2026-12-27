# Extending Reelvault

There are three ways to extend Reelvault without forking it.

## 1. Webhooks (no code on the server)

Set `REELVAULT_WEBHOOK_URL`. Every event is POSTed as JSON with
`X-Reelvault-Signature: sha256=<HMAC of the body with REELVAULT_SECRET_KEY>`.

## 2. Plugins (Python package)

A plugin is a normal pip package with a `setup(ctx)` function registered under the
`reelvault.plugins` entry point. `ctx` has:

| Field | What you can do |
|---|---|
| `ctx.events` | `ctx.events.on("video.ready", handler)`; `"*"` for every event |
| `ctx.app` | the FastAPI app: add routes (`@ctx.app.get("/x/my-plugin/...")`) |
| `ctx.db` | the database helper |
| `ctx.storage` | the active storage backend |
| `ctx.settings` | all settings |

Events: `video.uploaded`, `video.ready`, `video.failed`, `video.deleted`,
`playback.created`, `session.blocked`. Handlers run in a background thread.

A complete example lives in [`examples/reelvault-hello-plugin`](../examples/reelvault-hello-plugin):

```python
# reelvault_hello/__init__.py
def setup(ctx):
    ctx.events.on("video.ready", lambda e: print("ready:", e["id"]))

    @ctx.app.get("/x/hello")
    def hello():
        return {"hello": "from a plugin"}
```

```toml
# pyproject.toml
[project.entry-points."reelvault.plugins"]
hello = "reelvault_hello:setup"
```

Install it next to Reelvault and enable it: `REELVAULT_PLUGINS=hello` (or `*` for all installed).
Please prefix plugin routes with `/x/<plugin-name>/`.

## 3. Storage backends

Subclass `reelvault.storage.Storage`, implement `publish`, `delete`, `read_text`
(and `presign` or `local_path`), add a `from_settings(cls, settings)` classmethod,
and register it:

```toml
[project.entry-points."reelvault.storage"]
gdrive = "reelvault_gdrive:GDriveStorage"
```

Select it with `REELVAULT_STORAGE=gdrive`. Read your own settings from env vars
named `REELVAULT_<PLUGIN>_*`.

## Ideas that fit well as plugins

Telegram bot uploads · Discord/Slack notifications · auto-captions with whisper.cpp ·
AES-128 / DRM packaging · per-domain allow-lists · analytics export to Plausible/Umami ·
storage on SFTP, WebDAV, Google Drive.

## Add a Studio report (0.4+)

Within a trusted plugin's setup function, register a synchronous handler.
The Analytics dialog lists each report as a JSON download. The core applies
admin authentication and reads the requested video before calling the handler.

```python
def setup(ctx):
    @ctx.report("qualities", "Available qualities", "کیفیت‌های موجود")
    def qualities(video):
        return {"id": video["id"], "renditions": video["renditions"]}
```

Use a unique slug starting with a lowercase ASCII letter, followed by up to
47 lowercase letters, digits or hyphens. The Persian title is optional.
Handlers receive the same video fields as GET /v1/videos/{id}. Return
JSON-compatible data. Keep handlers read-only and quick. For expensive work,
use an event and store the result in advance. Plugins run with the full
permissions of the server. Only install trusted code. Custom routes added
through ctx.app need their own authorization.

Try the included viewer progress example from a source checkout with credentials
already set in the environment.

```sh
python -m pip install -e . -e examples/reelvault-hello-plugin
REELVAULT_PLUGINS=hello reelvault
```

Open a ready video's Analytics and click Viewer progress. The download includes
up to 200 identified viewers from the stats API. A seek can change a position.
Use this as a progress estimate only. Protect exports containing viewer IDs.
For Docker, install the plugin in a derived image before setting the environment
variable. Setting the variable alone does not install a package.
