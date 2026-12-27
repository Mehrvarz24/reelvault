"""Plugin loading.

Two extension points, both discovered through standard Python entry points, so a
plugin is just a pip-installable package:

* ``reelvault.storage``  -> a class implementing :class:`reelvault.storage.Storage`.
  Selected with ``REELVAULT_STORAGE=<name>``.
* ``reelvault.plugins``  -> a ``setup(ctx)`` function. ``ctx`` gives access to
  ``settings``, ``db``, ``events`` and the FastAPI ``app`` (to add routes).
  Enabled with ``REELVAULT_PLUGINS=name1,name2`` (or ``*`` for all installed).

See docs/plugins.md for a complete example.
"""
import logging
import re
from dataclasses import dataclass
from importlib.metadata import entry_points
from typing import Any

log = logging.getLogger("reelvault.plugins")


@dataclass
class Context:
    settings: Any
    db: Any
    events: Any
    storage: Any
    app: Any

    def report(self, slug: str, title: str, fa: str = ""):
        """Register a read-only JSON report on the video stats dialog."""
        def register(handler):
            reports = self.app.state.reports
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", slug) or slug in reports:
                raise ValueError(f"invalid or duplicate report name: {slug}")
            reports[slug] = ({"id": slug, "title": title, "fa": fa or title}, handler)
            return handler
        return register


def _eps(group: str):
    try:
        return {ep.name: ep for ep in entry_points(group=group)}
    except TypeError:  # very old importlib.metadata
        return {ep.name: ep for ep in entry_points().get(group, [])}


def storage_backends() -> dict:
    from .storage import LocalStorage, S3Storage
    found = {"local": LocalStorage, "s3": S3Storage}
    for name, ep in _eps("reelvault.storage").items():
        try:
            found[name] = ep.load()
        except Exception:  # noqa: BLE001
            log.exception("could not load storage backend %s", name)
    return found


def load_plugins(ctx: Context, wanted: list[str]) -> list[str]:
    if not wanted:
        return []
    available = _eps("reelvault.plugins")
    names = sorted(available) if wanted == ["*"] else wanted
    loaded = []
    for name in names:
        ep = available.get(name)
        if not ep:
            log.warning("plugin %s is not installed", name)
            continue
        previous = ctx.app.state.reports.copy()
        try:
            ep.load()(ctx)
            loaded.append(name)
        except Exception:  # noqa: BLE001
            ctx.app.state.reports = previous
            log.exception("plugin %s failed to set up", name)
    return loaded
