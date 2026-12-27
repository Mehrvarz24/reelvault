import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_LADDER = "1080:5000,720:2800,480:1200,360:700"


def _ladder(spec: str):
    rungs = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        h, kbps = part.split(":")
        rungs.append((int(h), int(kbps)))
    return sorted(rungs, reverse=True)


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("REELVAULT_DATA_DIR", "./data")).resolve())
    secret_key: str = field(default_factory=lambda: os.getenv("REELVAULT_SECRET_KEY", ""))
    api_key: str = field(default_factory=lambda: os.getenv("REELVAULT_API_KEY", ""))
    base_url: str = field(default_factory=lambda: os.getenv("REELVAULT_BASE_URL", "http://localhost:8080").rstrip("/"))
    ladder: list = field(default_factory=lambda: _ladder(os.getenv("REELVAULT_LADDER", DEFAULT_LADDER)))
    segment_seconds: int = field(default_factory=lambda: int(os.getenv("REELVAULT_SEGMENT_SECONDS", "4")))
    default_ttl: int = field(default_factory=lambda: int(os.getenv("REELVAULT_DEFAULT_TTL", "3600")))
    max_ttl: int = field(default_factory=lambda: int(os.getenv("REELVAULT_MAX_TTL", "86400")))
    webhook_url: str = field(default_factory=lambda: os.getenv("REELVAULT_WEBHOOK_URL", ""))
    ffmpeg_preset: str = field(default_factory=lambda: os.getenv("REELVAULT_FFMPEG_PRESET", "veryfast"))
    workers: int = field(default_factory=lambda: int(os.getenv("REELVAULT_WORKERS", "1")))
    storage: str = field(default_factory=lambda: os.getenv("REELVAULT_STORAGE", "local"))
    s3_bucket: str = field(default_factory=lambda: os.getenv("REELVAULT_S3_BUCKET", ""))
    s3_prefix: str = field(default_factory=lambda: os.getenv("REELVAULT_S3_PREFIX", "videos"))
    s3_endpoint: str = field(default_factory=lambda: os.getenv("REELVAULT_S3_ENDPOINT", ""))
    s3_region: str = field(default_factory=lambda: os.getenv("REELVAULT_S3_REGION", "auto"))
    s3_access_key: str = field(default_factory=lambda: os.getenv("REELVAULT_S3_ACCESS_KEY", ""))
    s3_secret_key: str = field(default_factory=lambda: os.getenv("REELVAULT_S3_SECRET_KEY", ""))
    max_sessions: int = field(default_factory=lambda: int(os.getenv("REELVAULT_MAX_SESSIONS", "2")))
    watermark: bool = field(default_factory=lambda: os.getenv("REELVAULT_WATERMARK", "1") not in ("0", "false", "no"))
    sprite_interval: int = field(default_factory=lambda: int(os.getenv("REELVAULT_SPRITE_INTERVAL", "5")))
    plugins: list = field(default_factory=lambda: [p.strip() for p in os.getenv("REELVAULT_PLUGINS", "").split(",") if p.strip()])
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("REELVAULT_MAX_UPLOAD_MB", "4096")))

    def validate(self):
        if len(self.secret_key) < 32:
            raise RuntimeError("REELVAULT_SECRET_KEY must be set and at least 32 characters long")
        if len(self.api_key) < 16:
            raise RuntimeError("REELVAULT_API_KEY must be set and at least 16 characters long")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "uploads").mkdir(exist_ok=True)
        (self.data_dir / "videos").mkdir(exist_ok=True)

        return self
