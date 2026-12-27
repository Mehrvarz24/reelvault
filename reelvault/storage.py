"""Where packaged videos live.

local: files stay in DATA_DIR/videos/<id>/ and are served directly (or by nginx).
s3:    files are uploaded to any S3-compatible bucket (Cloudflare R2, Backblaze B2,
       MinIO, AWS). Playlists are proxied (small, cached in memory); segments and
       images are answered with a short-lived presigned redirect, so the heavy
       bytes never touch your VPS and R2's free egress does the work.
"""
import mimetypes
import shutil
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path


class Storage(ABC):
    """Interface every storage backend implements. Register new ones under the
    ``reelvault.storage`` entry point (see docs/plugins.md)."""

    kind = "base"

    @abstractmethod
    def publish(self, vid: str, folder: Path) -> None:
        """Take ownership of a finished output folder (master.m3u8, renditions, images)."""

    @abstractmethod
    def delete(self, vid: str) -> None:
        """Remove every file of a video."""

    def local_path(self, vid: str, rel: str) -> Path | None:
        """Return a local file to stream directly, or None if the backend is remote."""
        return None

    @abstractmethod
    def read_text(self, vid: str, rel: str) -> str | None:
        """Return a small text file (playlist, VTT) or None if missing."""

    def presign(self, vid: str, rel: str, ttl: int) -> str | None:
        """Return a short-lived direct URL for a large file (segments), or None."""
        return None

    @classmethod
    def from_settings(cls, s) -> "Storage":
        raise NotImplementedError


MIME = {".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t", ".jpg": "image/jpeg", ".vtt": "text/vtt"}


class LocalStorage(Storage):
    kind = "local"

    def __init__(self, root: Path):
        self.root = root

    def publish(self, vid: str, folder: Path):
        dest = self.root / vid
        if folder.resolve() != dest.resolve():
            shutil.rmtree(dest, ignore_errors=True)
            folder.rename(dest)

    def delete(self, vid: str):
        shutil.rmtree(self.root / vid, ignore_errors=True)

    def local_path(self, vid: str, rel: str) -> Path | None:
        f = (self.root / vid / rel).resolve()
        root = (self.root / vid).resolve()
        return f if root in f.parents and f.is_file() else None

    def read_text(self, vid: str, rel: str) -> str | None:
        p = self.local_path(vid, rel)
        return p.read_text() if p else None

    @classmethod
    def from_settings(cls, s):
        return cls(s.data_dir / "videos")


class S3Storage(Storage):
    kind = "s3"

    def __init__(self, bucket: str, prefix: str = "", endpoint: str = "", region: str = "auto",
                 access_key: str = "", secret_key: str = "", client=None):
        if client is None:
            import boto3  # optional dependency: pip install "reelvault[s3]"
            from botocore.config import Config
            client = boto3.client("s3", endpoint_url=endpoint or None, region_name=region or None,
                                  aws_access_key_id=access_key or None, aws_secret_access_key=secret_key or None,
                                  config=Config(signature_version="s3v4"))
        self.c, self.bucket, self.prefix = client, bucket, prefix.strip("/")
        self._cache: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()

    def _key(self, vid, rel):
        return "/".join(p for p in (self.prefix, vid, rel) if p)

    def publish(self, vid: str, folder: Path):
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                rel = f.relative_to(folder).as_posix()
                ct = MIME.get(f.suffix) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                self.c.upload_file(str(f), self.bucket, self._key(vid, rel), ExtraArgs={"ContentType": ct})
        shutil.rmtree(folder, ignore_errors=True)

    def delete(self, vid: str):
        token = None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": self._key(vid, "")}
            if token:
                kw["ContinuationToken"] = token
            res = self.c.list_objects_v2(**kw)
            objs = [{"Key": o["Key"]} for o in res.get("Contents", [])]
            if objs:
                self.c.delete_objects(Bucket=self.bucket, Delete={"Objects": objs})
            if not res.get("IsTruncated"):
                break
            token = res.get("NextContinuationToken")

    def local_path(self, vid, rel):
        return None

    def read_text(self, vid: str, rel: str) -> str | None:
        key = self._key(vid, rel)
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > time.time():
                return hit[1]
        try:
            body = self.c.get_object(Bucket=self.bucket, Key=key)["Body"].read().decode()
        except Exception:
            return None
        with self._lock:
            self._cache[key] = (time.time() + 300, body)
        return body

    def presign(self, vid: str, rel: str, ttl: int) -> str:
        return self.c.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": self._key(vid, rel)},
                                             ExpiresIn=max(60, ttl))


    @classmethod
    def from_settings(cls, s):
        if not s.s3_bucket:
            raise RuntimeError("REELVAULT_S3_BUCKET is required when REELVAULT_STORAGE=s3")
        return cls(s.s3_bucket, s.s3_prefix, s.s3_endpoint, s.s3_region, s.s3_access_key, s.s3_secret_key)


def from_settings(s) -> Storage:
    from .plugins import storage_backends
    backends = storage_backends()
    if s.storage not in backends:
        raise RuntimeError(f"unknown storage backend {s.storage!r}; installed: {', '.join(sorted(backends))}")
    return backends[s.storage].from_settings(s)
