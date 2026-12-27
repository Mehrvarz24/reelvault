"""Authenticated, sequential chunk uploads. Staging and worker input share one file."""

import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

CHUNK = 4 * 1024 * 1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS transfers (
    id TEXT PRIMARY KEY, filename TEXT NOT NULL, title TEXT NOT NULL, size INTEGER NOT NULL,
    metadata TEXT NOT NULL, offset INTEGER NOT NULL DEFAULT 0, hashes TEXT NOT NULL DEFAULT '[]',
    updated_at REAL NOT NULL
)
"""


class Transfer(BaseModel):
    filename: str = Field(min_length=1, max_length=512)
    title: str = Field(default="", max_length=512)
    size: int = Field(gt=0)
    metadata: dict = Field(default_factory=dict)


def mount_uploads(app, require_key):
    state = app.state
    root = state.settings.data_dir / "uploads"
    api = APIRouter(prefix="/v1/uploads", dependencies=[Depends(require_key)])

    @contextmanager
    def transaction(write=False):
        conn = sqlite3.connect(state.db.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                if write:
                    conn.execute("BEGIN IMMEDIATE")
                yield conn
        finally:
            conn.close()

    with transaction(True) as conn:
        conn.execute(SCHEMA)

    def lookup(c, uid):
        row = c.execute("SELECT * FROM transfers WHERE id=?", (uid,)).fetchone()
        if row is None:
            raise HTTPException(404, "upload not found")
        return row

    def snapshot(row):
        return {k: row[k] for k in ("id", "filename", "title", "size", "offset", "updated_at")} | {"chunk_size": CHUNK}

    @api.post("", status_code=201)
    def create(data: Transfer):
        if data.size > state.settings.max_upload_mb * 1024**2:
            raise HTTPException(413, "file too large")
        uid = secrets.token_urlsafe(12)
        with transaction(True) as c:
            c.execute(
                "INSERT INTO transfers(id,filename,title,size,metadata,updated_at) VALUES(?,?,?,?,?,?)",
                (uid, data.filename, data.title or data.filename, data.size, json.dumps(data.metadata), time.time()),
            )
            return snapshot(lookup(c, uid))

    @api.get("")
    def pending():
        with transaction() as c:
            rows = c.execute("SELECT id,filename,title,size,offset,updated_at FROM transfers ORDER BY updated_at DESC")
            return {"data": [snapshot(row) for row in rows]}

    @api.get("/{uid}")
    def progress(uid: str):
        with transaction() as c:
            row = lookup(c, uid)
            return snapshot(row) | {"hashes": json.loads(row["hashes"])}

    def append(uid, offset, data):
        digest = hashlib.sha256(data).hexdigest()
        # Serialize only the local commit, never wait on a network read under a DB lock.
        with transaction(True) as c:
            row = lookup(c, uid)
            if offset != row["offset"]:
                raise HTTPException(409, "stale offset")
            if not data or len(data) != min(CHUNK, row["size"] - offset):
                raise HTTPException(422, "wrong chunk length")
            path = root / row["id"]
            with path.open("r+b" if offset else "wb") as stream:
                if stream.seek(0, 2) < offset:
                    raise HTTPException(409, "staging file truncated")
                # A crash before commit can leave an unacknowledged tail.
                stream.seek(offset)
                stream.write(data)
                stream.truncate()
                stream.flush()
                os.fsync(stream.fileno())
            hashes = json.loads(row["hashes"]) + [digest]
            c.execute(
                "UPDATE transfers SET offset=?, hashes=?, updated_at=? WHERE id=?",
                (offset + len(data), json.dumps(hashes), time.time(), uid),
            )
            return snapshot(lookup(c, uid))

    @api.patch("/{uid}")
    async def chunk(uid: str, request: Request, upload_offset: int = Header(ge=0)):
        data = bytearray()
        async for part in request.stream():
            if len(data) + len(part) > CHUNK:
                raise HTTPException(413, "chunk too large")
            data.extend(part)
        return await run_in_threadpool(append, uid, upload_offset, data)

    @api.delete("/{uid}", status_code=204)
    def discard(uid: str):
        with transaction(True) as c:
            row = lookup(c, uid)
            (root / row["id"]).unlink(missing_ok=True)
            c.execute("DELETE FROM transfers WHERE id=?", (uid,))
        return Response(status_code=204)

    @api.post("/{uid}/complete")
    def complete(uid: str):
        with transaction(True) as c:
            # A retried completion (e.g. lost response) must never enqueue twice.
            if c.execute("SELECT 1 FROM videos WHERE id=?", (uid,)).fetchone():
                return {"id": uid}
            row = lookup(c, uid)
            path = root / row["id"]
            if row["offset"] != row["size"] or not path.is_file() or path.stat().st_size != row["size"]:
                raise HTTPException(409, "upload incomplete")
            now = time.time()
            c.execute(
                "INSERT INTO videos(id,title,status,metadata,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                (uid, row["title"], "queued", row["metadata"], now, now),
            )
            c.execute("DELETE FROM transfers WHERE id=?", (uid,))
        state.events.emit("video.uploaded", {"id": uid, "title": row["title"], "size": row["size"]})
        state.worker.submit(uid)
        return {"id": uid}

    app.include_router(api)
