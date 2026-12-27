"""A tiny event bus so features can be added without touching the core.

Built-in events (payload is a dict):

    video.uploaded   {"id", "title", "size"}
    video.ready      {"id", "duration", "renditions"}
    video.failed     {"id", "error"}
    video.deleted    {"id"}
    playback.created {"id", "viewer", "expires_at"}
    session.blocked  {"id", "viewer", "sid", "ip"}

Plugins subscribe in their ``setup(app_ctx)`` function:

    def setup(ctx):
        ctx.events.on("video.ready", lambda e: print("ready", e["id"]))

Handlers run in a background thread; an exception in one handler is logged and
never breaks the request or the other handlers.
"""
import logging
import threading
from collections import defaultdict
from typing import Callable

log = logging.getLogger("reelvault.events")

Handler = Callable[[dict], None]


class EventBus:
    def __init__(self):
        self._handlers: dict[str, list[Handler]] = defaultdict(list)

    def on(self, event: str, handler: Handler) -> Handler:
        self._handlers[event].append(handler)
        return handler

    def emit(self, event: str, payload: dict, sync: bool = False):
        handlers = list(self._handlers.get(event, ())) + list(self._handlers.get("*", ()))
        if not handlers:
            return

        def run():
            for h in handlers:
                try:
                    h({"event": event, **payload})
                except Exception:  # noqa: BLE001
                    log.exception("handler %r failed for %s", h, event)

        if sync:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()
