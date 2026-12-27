import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    title TEXT,
    status TEXT NOT NULL,
    error TEXT,
    duration REAL,
    width INTEGER,
    height INTEGER,
    renditions TEXT,
    metadata TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS videos_recent ON videos(created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS videos_status ON videos(status, created_at DESC, id DESC);
CREATE TABLE IF NOT EXISTS markers (
    id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT NOT NULL, at REAL NOT NULL,
    text TEXT NOT NULL, kind TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS marker_order ON markers(video_id,at);
CREATE UNIQUE INDEX IF NOT EXISTS unique_chapters ON markers(video_id,at) WHERE kind='chapter';
CREATE TABLE IF NOT EXISTS sessions (
    sid TEXT PRIMARY KEY,
    video_id TEXT NOT NULL,
    viewer TEXT NOT NULL,
    ip TEXT,
    started_at REAL NOT NULL,
    last_seen REAL NOT NULL,
    watched REAL NOT NULL DEFAULT 0,
    position REAL NOT NULL DEFAULT 0,
    blocked INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sessions_viewer ON sessions(viewer, last_seen);
CREATE INDEX IF NOT EXISTS sessions_video ON sessions(video_id);
"""

ACTIVE_WINDOW = 45  # seconds without a heartbeat before a session counts as closed


class DB:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        if "audio_bytes" not in {row["name"] for row in self._conn.execute("PRAGMA table_info(videos)")}:
            self._conn.execute("ALTER TABLE videos ADD COLUMN audio_bytes INTEGER")

    def _row(self, r):
        if r is None:
            return None
        d = dict(r)
        d["renditions"] = json.loads(d["renditions"] or "[]")
        d["metadata"] = json.loads(d["metadata"] or "{}")
        return d

    def create(self, vid: str, title: str, metadata: dict):
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO videos (id,title,status,metadata,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                (vid, title, "queued", json.dumps(metadata), now, now),
            )
            self._conn.commit()

    def update(self, vid: str, **fields):
        if "renditions" in fields:
            fields["renditions"] = json.dumps(fields["renditions"])
        fields["updated_at"] = time.time()
        cols = ",".join(f"{k}=?" for k in fields)
        with self._lock:
            self._conn.execute(f"UPDATE videos SET {cols} WHERE id=?", (*fields.values(), vid))
            self._conn.commit()

    def get(self, vid: str):
        with self._lock:
            return self._row(self._conn.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone())

    def list(self, limit=50, offset=0):
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM videos ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()
        return [self._row(r) for r in rows]

    def delete(self, vid: str):
        with self._lock:
            self._conn.execute("DELETE FROM markers WHERE video_id=?", (vid,))
            self._conn.execute("DELETE FROM videos WHERE id=?", (vid,))
            self._conn.commit()

    def heartbeat(self, sid: str, vid: str, viewer: str, ip: str, position: float, watched: float,
                  max_sessions: int) -> bool:
        """Record a player heartbeat. Returns False when the viewer already has too many live devices."""
        now = time.time()
        watched = max(0.0, min(watched, 60.0))
        with self._lock:
            c = self._conn
            row = c.execute("SELECT blocked FROM sessions WHERE sid=?", (sid,)).fetchone()
            if row is None:
                blocked = 0
                if viewer and max_sessions > 0:
                    live = c.execute("SELECT COUNT(*) FROM sessions WHERE viewer=? AND last_seen>? AND blocked=0",
                                     (viewer, now - ACTIVE_WINDOW)).fetchone()[0]
                    blocked = 1 if live >= max_sessions else 0
                c.execute("INSERT INTO sessions (sid,video_id,viewer,ip,started_at,last_seen,watched,position,blocked)"
                          " VALUES (?,?,?,?,?,?,?,?,?)", (sid, vid, viewer, ip, now, now, 0, position, blocked))
            else:
                blocked = row["blocked"]
                if not blocked:
                    c.execute("UPDATE sessions SET last_seen=?, watched=watched+?, position=? WHERE sid=?",
                              (now, watched, position, sid))
            c.commit()
        return not blocked

    def stats(self, vid: str) -> dict:
        with self._lock:
            c = self._conn
            agg = c.execute("SELECT COUNT(*) n, COUNT(DISTINCT CASE WHEN viewer!='' THEN viewer END) u, "
                            "COALESCE(SUM(watched),0) w, COALESCE(SUM(blocked),0) b FROM sessions WHERE video_id=?",
                            (vid,)).fetchone()
            live = c.execute("SELECT COUNT(*) FROM sessions WHERE video_id=? AND last_seen>? AND blocked=0",
                             (vid, time.time() - ACTIVE_WINDOW)).fetchone()[0]
            viewers = c.execute("SELECT viewer, SUM(watched) watched, MAX(position) furthest, MAX(last_seen) last_seen, "
                                "COUNT(DISTINCT ip) ips FROM sessions WHERE video_id=? AND viewer!='' "
                                "GROUP BY viewer ORDER BY watched DESC LIMIT 200", (vid,)).fetchall()
        return {"plays": agg["n"], "unique_viewers": agg["u"], "watch_seconds": round(agg["w"], 1),
                "blocked_sessions": agg["b"], "live_now": live, "viewers": [dict(r) for r in viewers]}

    def resume_position(self, vid: str, viewer: str) -> float:
        if not viewer:
            return 0.0
        with self._lock:
            r = self._conn.execute("SELECT position FROM sessions WHERE video_id=? AND viewer=? "
                                   "ORDER BY last_seen DESC LIMIT 1", (vid, viewer)).fetchone()
        return float(r["position"]) if r else 0.0

    def delete_sessions(self, vid: str):
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE video_id=?", (vid,))
            self._conn.commit()

    def pending(self):
        with self._lock:
            rows = self._conn.execute("SELECT id FROM videos WHERE status IN ('queued','processing')").fetchall()
        return [r["id"] for r in rows]

    def library(self, q: str, status: str, limit: int, offset: int):
        """Counts reflect the whole search, independent of status tab and page."""
        condition = "1"
        args = ()
        if q:
            condition = "(instr(lower(title),lower(?)) OR instr(lower(id),lower(?)))"
            args = (q, q)
        with self._lock:
            counts = dict(self._conn.execute(
                f"SELECT status, COUNT(*) FROM videos WHERE {condition} GROUP BY status", args
            ).fetchall())
            if status:
                condition += " AND status=?"
                args += (status,)
            rows = self._conn.execute(
                f"SELECT * FROM videos WHERE {condition} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (*args, limit, offset)
            ).fetchall()
        return [self._row(row) for row in rows], counts

    def retry(self, vid):
        with self._lock, self._conn:
            return self._conn.execute(
                "UPDATE videos SET status='queued', error=NULL, updated_at=? WHERE id=? AND status='failed'",
                (time.time(), vid)
            ).rowcount == 1

    def markers(self, vid, public=False):
        with self._lock:
            if public:
                rows = self._conn.execute("SELECT at,text FROM markers WHERE video_id=? AND kind='chapter' ORDER BY at",
                                          (vid,)).fetchall()
            else:
                rows = self._conn.execute("SELECT id,at,text,kind,done FROM markers WHERE video_id=? ORDER BY at,id",
                                          (vid,)).fetchall()
        return [dict(row) for row in rows]

    def add_marker(self, vid, at, text, kind):
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO markers(video_id,at,text,kind) SELECT id,?,?,? FROM videos WHERE id=?",
                (at, text, kind, vid))
            return cur.lastrowid if cur.rowcount else None

    def resolve_marker(self, vid, mid, done):
        with self._lock, self._conn:
            return self._conn.execute("UPDATE markers SET done=? WHERE video_id=? AND id=? AND kind='note'",
                                      (done, vid, mid)).rowcount

    def delete_marker(self, vid, mid):
        with self._lock, self._conn:
            return self._conn.execute("DELETE FROM markers WHERE video_id=? AND id=?", (vid, mid)).rowcount
