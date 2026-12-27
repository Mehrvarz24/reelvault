"""Signed, expiring playback tokens.

Token: ``<exp>.<sig>[.<viewer_b64>[.<label_b64>]]``. ``sig`` is HMAC-SHA256 over
video id, expiry, viewer id and watermark label, so none of them can be changed
by the viewer. The token goes in the URL *path* (``/hls/<video>/<token>/master.m3u8``)
so every relative URL inside the playlists inherits it: no playlist rewriting,
no cookies, works with any HLS player and any CDN that forwards the path.
"""
import base64
import hashlib
import hmac
import time


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(s: str) -> str:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode()


def sign(secret: str, video_id: str, exp: int, viewer: str = "", label: str = "") -> str:
    msg = f"{video_id}|{exp}|{viewer}|{label}".encode()
    sig = hmac.new(secret.encode(), msg, hashlib.sha256).digest()[:18]
    tok = f"{exp}.{_b64(sig)}"
    if viewer or label:
        tok += "." + _b64(viewer.encode())
    if label:
        tok += "." + _b64(label.encode())
    return tok


def make_token(secret: str, video_id: str, ttl: int, viewer: str = "", label: str = "",
               now: int | None = None) -> tuple[str, int]:
    exp = int(now if now is not None else time.time()) + int(ttl)
    return sign(secret, video_id, exp, viewer, label), exp


def parse(token: str) -> dict | None:
    try:
        parts = token.split(".")
        if not 2 <= len(parts) <= 4:
            return None
        return {"exp": int(parts[0]),
                "viewer": _unb64(parts[2]) if len(parts) > 2 else "",
                "label": _unb64(parts[3]) if len(parts) > 3 else ""}
    except Exception:
        return None


def verify(secret: str, video_id: str, token: str, now: int | None = None) -> bool:
    p = parse(token)
    if not p or p["exp"] < int(now if now is not None else time.time()):
        return False
    return hmac.compare_digest(sign(secret, video_id, p["exp"], p["viewer"], p["label"]), token)
