"""Minimal Reelvault plugin. Enable with REELVAULT_PLUGINS=hello."""
import logging

log = logging.getLogger("reelvault.hello")


def setup(ctx):
    ready = []

    def on_ready(event):
        ready.append(event["id"])
        log.info("video %s is ready (%s renditions)", event["id"], len(event["renditions"]))

    ctx.events.on("video.ready", on_ready)

    @ctx.app.get("/x/hello")
    def hello():
        return {"hello": "from a plugin", "ready_since_start": len(ready)}

    @ctx.report("viewer-progress", "Viewer progress", "پیشرفت بینندگان")
    def progress(video):
        """Export last recorded positions, not proof of completion."""
        duration = video["duration"] or 0
        viewers = ctx.db.stats(video["id"])["viewers"]
        return {"title": video["title"], "duration": duration, "viewers": [
            {"viewer": row["viewer"], "watched_seconds": round(row["watched"], 2),
             "position_percent": min(100, round(100 * row["furthest"] / duration)) if duration else None}
            for row in viewers
        ]}
