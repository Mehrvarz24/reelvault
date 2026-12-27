import json
import logging
import queue
import threading
import time
import urllib.request

from .transcode import package

log = logging.getLogger("reelvault.worker")


def send_webhook(url: str, payload: dict, secret: str):
    """POST an HMAC-signed JSON event. Subscribed to the event bus when REELVAULT_WEBHOOK_URL is set."""
    if not url:
        return
    import hashlib
    import hmac
    body = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "X-Reelvault-Signature": f"sha256={sig}"})
    for attempt in range(3):
        try:
            urllib.request.urlopen(req, timeout=10).read()
            return
        except Exception as e:  # noqa: BLE001
            log.warning("webhook attempt %s failed: %s", attempt + 1, e)
            time.sleep(2 ** attempt)


class Worker:
    def __init__(self, settings, db, storage, events=None):
        from .events import EventBus
        self.s = settings
        self.db = db
        self.storage = storage
        self.events = events or EventBus()
        self.q: queue.Queue[str] = queue.Queue()
        self._threads = []

    def start(self):
        for vid in self.db.pending():  # resume after restart
            self.db.update(vid, status="queued")
            self.q.put(vid)
        for _ in range(max(1, self.s.workers)):
            t = threading.Thread(target=self._loop, daemon=True)
            t.start()
            self._threads.append(t)

    def submit(self, vid: str):
        self.q.put(vid)

    def _loop(self):
        while True:
            vid = self.q.get()
            try:
                self.process(vid)
            finally:
                self.q.task_done()

    def process(self, vid: str):
        src = self.s.data_dir / "uploads" / vid
        out = self.s.data_dir / "work" / vid
        if not src.exists():
            self.db.update(vid, status="failed", error="source file missing")
            return
        self.db.update(vid, status="processing")
        try:
            info = package(src, out, self.s.ladder, self.s.segment_seconds, self.s.ffmpeg_preset,
                           self.s.sprite_interval)
            self.storage.publish(vid, out)
        except Exception as e:  # noqa: BLE001  (TranscodeError or storage failure)
            self.db.update(vid, status="failed", error=str(e))
            self.events.emit("video.failed", {"id": vid, "error": str(e)})
            return
        self.db.update(vid, status="ready", error=None, duration=info["duration"], width=info["width"],
                       height=info["height"], audio_bytes=info.get("audio_bytes"), renditions=info["renditions"])
        src.unlink(missing_ok=True)
        self.events.emit("video.ready", {"id": vid, "duration": info["duration"], "renditions": info["renditions"]})
