import hmac
import json
import re
import secrets
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Settings
from .db import DB
from .events import EventBus
from .plugins import Context, load_plugins
from .review import mount_review
from .signing import make_token, parse, verify
from .storage import MIME, from_settings
from .uploads import mount_uploads
from .worker import Worker, send_webhook

ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,40}$")
SID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
FILE_RE = re.compile(r"^(master\.m3u8|thumb\.jpg|thumbs\.vtt|sprite_[0-9]{1,4}\.jpg|"
                     r"(?:[0-9]{1,4}p|audio)/(index\.m3u8|seg_[0-9]{4,6}\.ts))$")
STATIC = Path(__file__).parent / "static"


def create_app(settings: Settings | None = None, start_worker: bool = True, storage=None) -> FastAPI:
    s = (settings or Settings()).validate()
    db = DB(s.data_dir / "reelvault.db")
    store = storage or from_settings(s)
    events = EventBus()
    if s.webhook_url:
        events.on("*", lambda e: send_webhook(s.webhook_url, e, s.secret_key))
    worker = Worker(s, db, store, events)

    @asynccontextmanager
    async def lifespan(_app):
        if start_worker:
            worker.start()
        yield

    app = FastAPI(title="Reelvault", version=__version__, lifespan=lifespan)
    app.state.settings, app.state.db, app.state.worker, app.state.storage = s, db, worker, store
    app.state.events = events
    app.state.reports = {}

    def require_key(authorization: str = Header(default="")):
        token = authorization.removeprefix("Bearer ").strip()
        if not token or not hmac.compare_digest(token, s.api_key):
            raise HTTPException(401, "invalid API key")

    mount_uploads(app, require_key)

    def public(v: dict) -> dict:
        return {k: v[k] for k in ("id", "title", "status", "error", "duration", "width", "height",
                                  "renditions", "audio_bytes", "metadata", "created_at", "updated_at")}

    def check_id(vid: str):
        if not ID_RE.match(vid):
            raise HTTPException(404, "not found")

    def ready_video(vid: str) -> dict:
        check_id(vid)
        v = db.get(vid)
        if not v:
            raise HTTPException(404, "not found")
        return v

    mount_review(app, require_key, ready_video)

    def media_path(video, mode):
        if mode == "auto":
            return "master.m3u8"
        if mode == "audio" and video.get("audio_bytes"):
            return "audio/index.m3u8"
        if re.fullmatch(r"[0-9]{1,4}p", mode) and any(r["name"] == mode for r in video.get("renditions", [])):
            return f"{mode}/index.m3u8"
        raise HTTPException(422, "unavailable rendition")

    @app.get("/healthz")
    def health():
        return {"ok": True, "version": __version__, "queue": worker.q.qsize(), "storage": store.kind}

    # ---------- management API (needs API key) ----------
    @app.get("/v1/config", dependencies=[Depends(require_key)])
    def config():
        return {"plugins": app.state.plugins, "reports": [r[0] for r in app.state.reports.values()],
                "max_ttl": s.max_ttl, "version": __version__, "storage": store.kind, "base_url": s.base_url,
                "ladder": [f"{h}p@{k}k" for h, k in s.ladder], "max_sessions": s.max_sessions,
                "watermark": s.watermark, "default_ttl": s.default_ttl, "max_upload_mb": s.max_upload_mb}

    @app.post("/v1/videos", status_code=201, dependencies=[Depends(require_key)])
    async def upload(file: UploadFile = File(...), title: str = Form(""), metadata: str = Form("{}")):
        try:
            meta = json.loads(metadata or "{}")
            if not isinstance(meta, dict):
                raise ValueError
        except Exception:
            raise HTTPException(422, "metadata must be a JSON object") from None
        vid = secrets.token_urlsafe(12)
        dest = s.data_dir / "uploads" / vid
        limit = s.max_upload_mb * 1024 * 1024
        size = 0
        with dest.open("wb") as fh:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    fh.close()
                    dest.unlink(missing_ok=True)
                    raise HTTPException(413, f"file larger than {s.max_upload_mb} MB")
                fh.write(chunk)
        if size == 0:
            dest.unlink(missing_ok=True)
            raise HTTPException(422, "empty file")
        db.create(vid, title or (file.filename or vid), meta)
        events.emit("video.uploaded", {"id": vid, "title": title or file.filename or vid, "size": size})
        worker.submit(vid)
        return public(db.get(vid))

    @app.get("/v1/videos", dependencies=[Depends(require_key)])
    def list_videos(limit: int = 50, offset: int = 0, q: str = "", status: str = ""):
        if status not in ("", "queued", "processing", "ready", "failed"):
            raise HTTPException(422, "unknown status")
        rows, counts = db.library(q.strip(), status, max(1, min(limit, 200)), max(offset, 0))
        return {"data": [public(v) for v in rows], "counts": counts,
                "total": counts.get(status, 0) if status else sum(counts.values())}

    @app.get("/v1/videos/{vid}/reports/{slug}", dependencies=[Depends(require_key)])
    def report(vid: str, slug: str):
        video = ready_video(vid)
        item = app.state.reports.get(slug)
        if not item:
            raise HTTPException(404, "unknown report")
        return JSONResponse(item[1](public(video)), headers={"Cache-Control": "no-store"})

    @app.get("/v1/videos/{vid}/thumbnail", dependencies=[Depends(require_key)])
    def thumbnail(vid: str):
        if ready_video(vid)["status"] != "ready":
            raise HTTPException(409, "video not ready")
        path = store.local_path(vid, "thumb.jpg")
        if path:
            return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})
        url = store.presign(vid, "thumb.jpg", 300)
        if url:
            return {"url": url}
        raise HTTPException(404, "no thumbnail")

    @app.post("/v1/videos/{vid}/retry", status_code=202, dependencies=[Depends(require_key)])
    def retry(vid: str):
        ready_video(vid)
        if not (s.data_dir / "uploads" / vid).is_file() or not db.retry(vid):
            raise HTTPException(409, "requires a failed video with a retained source")
        worker.submit(vid)
        events.emit("video.retried", {"id": vid})
        return {"id": vid}

    @app.get("/v1/videos/{vid}", dependencies=[Depends(require_key)])
    def get_video(vid: str):
        return public(ready_video(vid))

    @app.delete("/v1/videos/{vid}", status_code=204, dependencies=[Depends(require_key)])
    def delete_video(vid: str):
        ready_video(vid)
        store.delete(vid)
        (s.data_dir / "uploads" / vid).unlink(missing_ok=True)
        db.delete_sessions(vid)
        db.delete(vid)
        events.emit("video.deleted", {"id": vid})
        return Response(status_code=204)

    @app.get("/v1/videos/{vid}/stats", dependencies=[Depends(require_key)])
    def video_stats(vid: str):
        ready_video(vid)
        return db.stats(vid)

    @app.post("/v1/videos/{vid}/playback", dependencies=[Depends(require_key)])
    def playback(vid: str, ttl: int | None = None, viewer: str = "", watermark: str = "", mode: str = "auto"):
        """Mint a signed, expiring playback URL. Call from your backend, once per viewer.

        viewer:    your user id; enables the device limit, resume and per-viewer stats.
        watermark: text drawn over the video (e-mail, phone, order number). Defaults to viewer.
        """
        v = ready_video(vid)
        if v["status"] != "ready":
            raise HTTPException(409, f"video is {v['status']}")
        path = media_path(v, mode)
        suffix = "" if mode == "auto" else f"?mode={mode}"
        ttl = max(30, min(ttl or s.default_ttl, s.max_ttl))
        tok, exp = make_token(s.secret_key, vid, ttl, viewer[:64], watermark[:80])
        events.emit("playback.created", {"id": vid, "viewer": viewer[:64], "expires_at": exp})
        base = f"{s.base_url}/hls/{vid}/{tok}"
        return {"hls_url": f"{base}/{path}", "thumbnail_url": f"{base}/thumb.jpg",
                "previews_url": f"{base}/thumbs.vtt", "embed_url": f"{s.base_url}/embed/{vid}/{tok}{suffix}",
                "expires_at": exp}

    # ---------- public, signed playback ----------
    def guard(vid: str, token: str):
        check_id(vid)
        if not verify(s.secret_key, vid, token):
            raise HTTPException(403, "link expired or invalid")

    @app.get("/hls/{vid}/{token}/{path:path}")
    def hls(vid: str, token: str, path: str):
        guard(vid, token)
        if not FILE_RE.match(path):
            raise HTTPException(404, "not found")
        suffix = "." + path.rsplit(".", 1)[-1]
        mime = MIME.get(suffix, "application/octet-stream")
        cors = {"Access-Control-Allow-Origin": "*"}
        if store.kind == "local":
            f = store.local_path(vid, path)
            if not f:
                raise HTTPException(404, "not found")
            cache = "private, max-age=60" if suffix in (".m3u8", ".vtt") else "private, max-age=86400"
            return FileResponse(f, media_type=mime, headers={"Cache-Control": cache, **cors})
        if suffix in (".m3u8", ".vtt"):  # tiny text files: proxy them so relative URLs keep the token
            text = store.read_text(vid, path)
            if text is None:
                raise HTTPException(404, "not found")
            return Response(text, media_type=mime, headers={"Cache-Control": "private, max-age=60", **cors})
        return RedirectResponse(store.presign(vid, path, 600), status_code=302, headers=cors)

    @app.get("/_auth/{vid}/{token}")
    def nginx_auth(vid: str, token: str):
        """For nginx auth_request: nginx serves the files from disk, Reelvault only checks the token."""
        guard(vid, token)
        return Response(status_code=204)

    @app.post("/session/{vid}/{token}")
    async def heartbeat(vid: str, token: str, request: Request):
        guard(vid, token)
        try:
            body = await request.json()
            sid = str(body.get("sid", ""))
            position = float(body.get("position", 0))
            watched = float(body.get("watched", 0))
        except Exception:
            raise HTTPException(422, "bad heartbeat") from None
        if not SID_RE.match(sid):
            raise HTTPException(422, "bad session id")
        viewer = (parse(token) or {}).get("viewer", "")
        ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "").split(",")[0].strip()
        ok = db.heartbeat(sid, vid, viewer, ip, position, watched, s.max_sessions)
        if not ok:
            events.emit("session.blocked", {"id": vid, "viewer": viewer, "sid": sid, "ip": ip})
        return {"ok": ok, "reason": None if ok else "device_limit"}

    @app.get("/embed/{vid}/{token}", response_class=HTMLResponse)
    def embed(vid: str, token: str, mode: str = "auto"):
        check_id(vid)
        if not verify(s.secret_key, vid, token):
            return HTMLResponse("<p style='font-family:sans-serif;color:#888'>This link has expired.</p>", 403)
        v = db.get(vid)
        info = parse(token) or {}
        mark = (info.get("label") or info.get("viewer") or "") if s.watermark else ""
        path = media_path(v or {}, mode)
        cfg = {"src": f"/hls/{vid}/{token}/{path}", "poster": f"/hls/{vid}/{token}/thumb.jpg",
               "chapters": db.markers(vid, public=True), "mode": mode,
               "previews": f"/hls/{vid}/{token}/thumbs.vtt", "session": f"/session/{vid}/{token}",
               "watermark": mark, "resume": db.resume_position(vid, info.get("viewer", "")),
               "key": f"rv:{vid}:{info.get('viewer', '')}", "title": (v or {}).get("title") or ""}
        html = (STATIC / "player.html").read_text()
        return html.replace("__CONFIG__", json.dumps(cfg).replace("<", "\\u003c")).replace(
            "__TITLE__", escape(cfg["title"]), 1)

    app.mount("/static/studio", StaticFiles(directory=STATIC / "studio"), name="studio")
    app.mount("/static/vendor", StaticFiles(directory=STATIC / "vendor"), name="vendor")

    @app.get("/admin", response_class=HTMLResponse)
    def admin():
        return (STATIC / "admin.html").read_text()

    @app.get("/")
    def root():
        return RedirectResponse("/admin")

    @app.exception_handler(HTTPException)
    async def http_err(_req: Request, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    app.state.plugins = load_plugins(Context(s, db, events, store, app), s.plugins)
    return app
