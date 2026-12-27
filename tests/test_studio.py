import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from reelvault.app import create_app
from reelvault.config import Settings
from reelvault.uploads import CHUNK

KEY = "studio-test-key-123456"
AUTH = {"Authorization": f"Bearer {KEY}"}
BASE = "/v1/uploads"


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, api_key=KEY, secret_key="s" * 40, max_upload_mb=8)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings, start_worker=False), headers=AUTH) as c:
        yield c


def start(c, size):
    r = c.post(BASE, json={"filename": "lesson.mp4", "size": size, "title": "درس", "metadata": {"lesson": 1}})
    assert r.status_code == 201
    return BASE + "/" + r.json()["id"]


def send(c, url, data, offset=0):
    return c.patch(url, headers={"Upload-Offset": str(offset)}, content=data)


def test_resume_after_restart(client, settings):
    url = start(client, CHUNK + 3)
    uid = url.split("/")[-1]
    data = b"x" * CHUNK
    assert send(client, url, data).json()["offset"] == CHUNK
    assert client.post(url + "/complete").status_code == 409
    assert client.get("/v1/videos").json()["total"] == 0
    # Simulate a process crash after a write but before the offset committed.
    path = settings.data_dir / "uploads" / uid
    with path.open("ab") as f:
        f.write(b"stale")
    with TestClient(create_app(settings, start_worker=False), headers=AUTH) as c:
        assert c.get(BASE).json()["data"][0]["id"] == uid
        assert c.get(url).json()["hashes"] == [hashlib.sha256(data).hexdigest()]
        assert send(c, url, b"end", CHUNK).status_code == 200
        assert path.read_bytes() == data + b"end"
        assert c.post(url + "/complete").json() == {"id": uid}
        assert c.post(url + "/complete").json() == {"id": uid}
        assert c.app.state.worker.q.qsize() == 1
        assert c.get(BASE).json()["data"] == []
        assert c.delete(url).status_code == 404
        assert path.exists()
        v = c.get("/v1/videos/" + uid).json()
        assert (v["status"], v["title"], v["metadata"]) == ("queued", "درس", {"lesson": 1})


def test_upload_limits_and_cancel(client, settings):
    for size, code in [(0, 422), (-1, 422), (8 * 1024**2 + 1, 413)]:
        assert client.post(BASE, json={"size": size, "filename": "file"}).status_code == code
    url = start(client, 3)
    for payload in (b"", b"12", b"1234"):
        assert send(client, url, payload).status_code == 422
    assert send(client, url, b"x" * (CHUNK + 1)).status_code == 413
    assert send(client, url, b"abc", 1).status_code == 409
    assert send(client, url, b"abc").status_code == 200
    assert client.delete(url).status_code == 204
    assert not list((settings.data_dir / "uploads").iterdir())
    assert client.post(url + "/complete").status_code == 404


def test_concurrent_append(client):
    url = start(client, 3)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda chunk: send(client, url, chunk).status_code, [b"one", b"two"]))
    assert sorted(results) == [200, 409]
    assert client.get(url).json()["offset"] == 3


def test_authentication(client):
    url = start(client, 10)
    client.headers.clear()
    for method, path in [
        ("POST", BASE),
        ("GET", BASE),
        ("GET", url),
        ("PATCH", url),
        ("POST", url + "/complete"),
        ("DELETE", url),
        ("GET", "/v1/videos/abcdefgh/thumbnail"),
        ("GET", "/v1/videos/abcdefgh/reports/demo"),
        ("POST", "/v1/videos/abcdefgh/retry"),
    ]:
        assert client.request(method, path).status_code == 401


def test_retry_and_query(client, settings):
    db = client.app.state.db
    for i in range(205):
        db.create(f"lesson{i:04}", f"درس {i} - Demo", {})
    vid = "lesson0000"
    db.update(vid, status="failed", error="test")
    r = client.get("/v1/videos", params={"q": "درس 0 - demo", "status": "failed"}).json()
    assert r["total"] == 1 and r["data"][0]["id"] == vid
    assert client.get("/v1/videos?q=%25").json()["total"] == 0
    assert client.get("/v1/videos?offset=200&limit=10").json()["data"][-1]["id"] == vid
    assert client.get("/v1/videos?status=failed").json()["counts"] == {"queued": 204, "failed": 1}
    url = "/v1/videos/" + vid + "/retry"
    assert client.post(url).status_code == 409
    (settings.data_dir / "uploads" / vid).write_bytes(b"abc")
    assert client.post(url).status_code == 202
    assert client.post(url).status_code == 409
    assert db.get(vid)["error"] is None
    assert client.app.state.worker.q.qsize() == 1


def test_report_and_thumbnail(client, settings):
    from reelvault.plugins import Context

    ctx = Context(settings, client.app.state.db, None, client.app.state.storage, client.app)
    vid = "lesson1234"
    ctx.db.create(vid, "One", {})
    ctx.db.update(vid, status="ready")
    folder = settings.data_dir / "videos" / vid
    folder.mkdir()
    (folder / "thumb.jpg").write_bytes(b"image")
    ctx.report("demo", "Demo", "نمونه")(lambda v: {"title": v["title"]})
    with pytest.raises(ValueError):
        ctx.report("demo", "Duplicate")(dict)
    assert client.get("/v1/config").json()["reports"][0]["fa"] == "نمونه"
    base = "/v1/videos/" + vid
    assert client.get(base + "/reports/demo").json() == {"title": "One"}
    assert client.get(base + "/reports/missing").status_code == 404
    assert client.get(base + "/thumbnail").content == b"image"


def test_private_notes_public_chapters(client):
    db = client.app.state.db
    vid = "testreview01"
    db.create(vid, "Title", {})
    db.update(vid, duration=10, status="ready")
    video = "/v1/videos/" + vid
    url = video + "/markers"
    private = client.post(url, json={"at": 4.12, "text": "PRIVATE_NOTES"}).json()["id"]
    chapter = {"at": 0, "text": "Intro </script> and __TITLE__", "kind": "chapter"}
    mid = client.post(url, json=chapter).json()["id"]
    assert client.post(url, json=chapter).status_code == 409
    assert client.patch(f"{url}/{mid}", json={"done": True}).status_code == 404
    assert client.patch(f"{url}/{private}", json={"done": True}).status_code == 204
    assert client.delete(f"/v1/videos/different1/markers/{private}").status_code == 404
    data = client.get(url).json()["data"]
    assert [r["id"] for r in data] == [mid, private]
    assert data[1]["done"] == 1
    link = client.post(video + "/playback").json()["embed_url"]
    client.headers.clear()
    assert client.get(url).status_code == 401
    assert client.post(url, json=chapter).status_code == 401
    assert client.delete(f"{url}/{private}").status_code == 401
    page = client.get(link).text
    assert "PRIVATE_NOTES" not in page
    assert "Intro </script>" not in page
    assert "Intro " in page and "__TITLE__" in page
    assert client.delete(f"{url}/{mid}", headers=AUTH).status_code == 204
    assert "Intro " not in client.get(link).text
    assert client.delete(video, headers=AUTH).status_code == 204
    assert db.markers(vid) == []


def test_marker_bounds_and_modes(client):
    db = client.app.state.db
    db.create("testmovie01", "Title", {})
    root = "/v1/videos/testmovie01"
    url = root + "/markers"
    assert client.post(url, json={"at": 1, "text": "hello"}).status_code == 409
    db.update("testmovie01", duration=10, status="ready", renditions=[{"name": "360p", "height": 360}])
    for at, text in [(-1, "Hi"), (10, "Hi"), (1, "  "), (1, "a" * 401)]:
        assert client.post(url, json={"at": at, "text": text}).status_code == 422
    for mode in ("audio", "480p", "../other", "auto?other"):
        assert client.post(root + "/playback", params={"mode": mode}).status_code == 422
    link = client.post(root + "/playback?mode=360p").json()
    assert link["hls_url"].endswith("/360p/index.m3u8")
    assert client.get(link["embed_url"]).status_code == 200
    assert client.get(link["embed_url"].replace("360p", "audio")).status_code == 422
