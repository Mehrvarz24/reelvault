import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reelvault.app import create_app
from reelvault.config import Settings, _ladder
from reelvault.signing import make_token, verify
from reelvault.transcode import pick_ladder

SECRET = "s" * 40
KEY = "k" * 24
AUTH = {"Authorization": f"Bearer {KEY}"}


def test_token_roundtrip_and_expiry():
    tok, exp = make_token(SECRET, "abcdefgh12", 60, now=1000)
    assert verify(SECRET, "abcdefgh12", tok, now=1000)
    assert not verify(SECRET, "abcdefgh12", tok, now=1061)          # expired
    assert not verify(SECRET, "otherVIDEO1", tok, now=1000)         # other video
    assert not verify("x" * 40, "abcdefgh12", tok, now=1000)        # other secret
    assert not verify(SECRET, "abcdefgh12", tok.replace(str(exp), str(exp + 999)), now=1000)  # tampered exp


def test_viewer_bound_token():
    tok, _ = make_token(SECRET, "abcdefgh12", 60, viewer="user-42", now=0)
    assert verify(SECRET, "abcdefgh12", tok, now=0)
    assert len(tok.split(".")) == 3


def test_watermark_label_is_signed():
    tok, _ = make_token(SECRET, "abcdefgh12", 60, viewer="u1", label="ali@example.com", now=0)
    assert verify(SECRET, "abcdefgh12", tok, now=0)
    parts = tok.split(".")
    forged = ".".join(parts[:3] + ["Zm9yZ2Vk"])  # swap label
    assert not verify(SECRET, "abcdefgh12", forged, now=0)


def test_ladder_never_upscales():
    ladder = _ladder("1080:5000,720:2800,480:1200,360:700")
    assert [h for h, _ in pick_ladder(720, ladder)] == [720, 480, 360]
    assert [h for h, _ in pick_ladder(240, ladder)] == [240]


@pytest.fixture()
def sample(tmp_path) -> Path:
    p = tmp_path / "sample.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "6", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-shortest", str(p)], check=True)
    return p


@pytest.fixture()
def client(tmp_path):
    s = Settings(data_dir=tmp_path / "data", secret_key=SECRET, api_key=KEY, base_url="http://testserver",
                 ladder=_ladder("720:2000,360:600"), segment_seconds=2, ffmpeg_preset="ultrafast")
    app = create_app(s)
    with TestClient(app) as c:
        yield c


def wait_ready(c, vid, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        v = c.get(f"/v1/videos/{vid}", headers=AUTH).json()
        if v["status"] in ("ready", "failed"):
            return v
        time.sleep(0.5)
    raise AssertionError("timeout")


def test_requires_api_key(client):
    assert client.get("/v1/videos").status_code == 401
    assert client.get("/v1/videos", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_full_flow(client, sample):
    r = client.post("/v1/videos", headers=AUTH, files={"file": ("sample.mp4", sample.read_bytes(), "video/mp4")},
                    data={"title": "Demo", "metadata": '{"course": 1}'})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    v = wait_ready(client, vid)
    assert v["status"] == "ready", v
    assert [x["name"] for x in v["renditions"]] == ["720p", "360p"]
    for r in v["renditions"]:
        directory = client.app.state.settings.data_dir / "videos" / vid / r["name"]
        assert r["bytes"] == sum(f.stat().st_size for f in directory.glob("*.ts")) > 0
    audio = client.post(f"/v1/videos/{vid}/playback?mode=audio", headers=AUTH).json()
    assert v["audio_bytes"] > 0
    assert audio["embed_url"].endswith("?mode=audio")
    assert "/audio/index.m3u8" in client.get(audio["embed_url"]).text
    assert "#EXTINF" in client.get(audio["hls_url"]).text
    first = audio["hls_url"].replace("index.m3u8", "seg_0000.ts")
    assert client.get(first).content[:1] == b"\x47"
    assert client.get(f"/hls/{vid}/invalid/audio/seg_0000.ts").status_code == 403
    assert v["metadata"] == {"course": 1}

    pb = client.post(f"/v1/videos/{vid}/playback?ttl=120", headers=AUTH).json()
    master = client.get(pb["hls_url"].replace("http://testserver", ""))
    assert master.status_code == 200
    assert "#EXT-X-STREAM-INF" in master.text and "720p/index.m3u8" in master.text
    base = pb["hls_url"].replace("http://testserver", "").rsplit("/", 1)[0]
    variant = client.get(f"{base}/720p/index.m3u8")
    assert variant.status_code == 200 and "seg_0000.ts" in variant.text
    seg = client.get(f"{base}/720p/seg_0000.ts")
    assert seg.status_code == 200 and seg.content[:1] == b"\x47"     # MPEG-TS sync byte
    assert client.get(f"{base}/thumb.jpg").status_code == 200
    vtt = client.get(f"{base}/thumbs.vtt")
    assert vtt.status_code == 200 and "sprite_1.jpg#xywh=" in vtt.text
    assert client.get(f"{base}/sprite_1.jpg").status_code == 200
    page = client.get(pb["embed_url"].replace("http://testserver", ""))
    assert page.status_code == 200 and "plyr" in page.text and "/session/" in page.text

    # tampering and traversal are rejected
    bad = base.replace(base.split("/")[3], "1." + "A" * 24)
    assert client.get(f"{bad}/master.m3u8").status_code == 403
    assert client.get(f"{base}/../../reelvault.db").status_code == 404
    assert client.get(f"{base}/720p/../../../reelvault.db").status_code in (403, 404)

    assert client.delete(f"/v1/videos/{vid}", headers=AUTH).status_code == 204
    assert client.get(f"/v1/videos/{vid}", headers=AUTH).status_code == 404


def test_bad_upload_fails_cleanly(client, tmp_path):
    r = client.post("/v1/videos", headers=AUTH, files={"file": ("x.mp4", b"not a video", "video/mp4")})
    vid = r.json()["id"]
    v = wait_ready(client, vid)
    assert v["status"] == "failed" and "ffprobe" in v["error"]
    assert client.post(f"/v1/videos/{vid}/playback", headers=AUTH).status_code == 409


def test_device_limit_watermark_and_stats(client, sample):
    vid = client.post("/v1/videos", headers=AUTH, files={"file": ("s.mp4", sample.read_bytes(), "video/mp4")}).json()["id"]
    assert wait_ready(client, vid)["status"] == "ready"
    pb = client.post(f"/v1/videos/{vid}/playback?viewer=user-7&watermark=ali%40example.com", headers=AUTH).json()
    path = pb["embed_url"].replace("http://testserver", "")
    page = client.get(path).text
    assert "ali@example.com" in page                       # watermark text reaches the player
    tok = path.rsplit("/", 1)[1]
    sess = f"/session/{vid}/{tok}"
    # max_sessions = 2: two devices fine, the third is refused
    assert client.post(sess, json={"sid": "device-aaaa", "position": 1, "watched": 0}).json()["ok"]
    assert client.post(sess, json={"sid": "device-bbbb", "position": 1, "watched": 0}).json()["ok"]
    r = client.post(sess, json={"sid": "device-cccc", "position": 0, "watched": 0}).json()
    assert r == {"ok": False, "reason": "device_limit"}
    # watch time accumulates on an allowed device
    client.post(sess, json={"sid": "device-aaaa", "position": 4.5, "watched": 3.5})
    st = client.get(f"/v1/videos/{vid}/stats", headers=AUTH).json()
    assert st["unique_viewers"] == 1 and st["blocked_sessions"] == 1 and st["watch_seconds"] >= 3.5
    assert st["viewers"][0]["viewer"] == "user-7"
    # resume position is handed to the next player page
    assert '"resume": 4.5' in client.get(path).text
    # bad heartbeat input
    assert client.post(sess, json={"sid": "x"}).status_code == 422


def test_admin_panel_served(client):
    r = client.get("/admin")
    assert r.status_code == 200 and "Reelvault" in r.text and "/v1/videos" in r.text
    assert client.get("/v1/config", headers=AUTH).json()["storage"] == "local"


def test_s3_storage_flow(tmp_path, sample):
    boto3 = pytest.importorskip("boto3")
    moto = pytest.importorskip("moto")
    from reelvault.storage import S3Storage
    with moto.mock_aws():
        c = boto3.client("s3", region_name="us-east-1")
        c.create_bucket(Bucket="vids")
        store = S3Storage("vids", "p", client=c)
        s = Settings(data_dir=tmp_path / "d3", secret_key=SECRET, api_key=KEY, base_url="http://testserver",
                     ladder=_ladder("360:600"), segment_seconds=2, ffmpeg_preset="ultrafast", storage="s3", s3_bucket="vids")
        with TestClient(create_app(s, storage=store)) as cl:
            vid = cl.post("/v1/videos", headers=AUTH, files={"file": ("s.mp4", sample.read_bytes(), "video/mp4")}).json()["id"]
            assert wait_ready(cl, vid)["status"] == "ready"
            keys = [o["Key"] for o in c.list_objects_v2(Bucket="vids")["Contents"]]
            assert f"p/{vid}/master.m3u8" in keys and f"p/{vid}/360p/seg_0000.ts" in keys
            assert not (tmp_path / "d3" / "work" / vid).exists()          # nothing left on the VPS
            pb = cl.post(f"/v1/videos/{vid}/playback", headers=AUTH).json()
            base = pb["hls_url"].replace("http://testserver", "").rsplit("/", 1)[0]
            m = cl.get(f"{base}/master.m3u8")
            assert m.status_code == 200 and "360p/index.m3u8" in m.text      # playlists proxied
            seg = cl.get(f"{base}/360p/seg_0000.ts", follow_redirects=False)
            assert seg.status_code == 302 and "Signature=" in seg.headers["location"]  # segments presigned
            assert cl.delete(f"/v1/videos/{vid}", headers=AUTH).status_code == 204
            assert "Contents" not in c.list_objects_v2(Bucket="vids")


def test_events_and_plugins(tmp_path, sample, monkeypatch):
    """A plugin can subscribe to events and add its own route without touching the core."""
    from reelvault import plugins

    seen = []

    def setup(ctx):
        ctx.events.on("video.ready", lambda e: seen.append(e))

        @ctx.app.get("/x/hello")
        def hello():
            return {"plugin": "ok", "storage": ctx.storage.kind}

    class EP:
        name = "demo"

        def load(self):
            return setup

    monkeypatch.setattr(plugins, "_eps", lambda group: {"demo": EP()} if group == "reelvault.plugins" else {})
    s = Settings(data_dir=tmp_path / "d4", secret_key=SECRET, api_key=KEY, base_url="http://testserver",
                 ladder=_ladder("360:600"), segment_seconds=2, ffmpeg_preset="ultrafast", plugins=["demo"])
    app = create_app(s)
    assert app.state.plugins == ["demo"]
    with TestClient(app) as cl:
        assert cl.get("/x/hello").json() == {"plugin": "ok", "storage": "local"}
        vid = cl.post("/v1/videos", headers=AUTH, files={"file": ("s.mp4", sample.read_bytes(), "video/mp4")}).json()["id"]
        assert wait_ready(cl, vid)["status"] == "ready"
        for _ in range(50):
            if seen:
                break
            time.sleep(0.05)
        assert seen and seen[0]["event"] == "video.ready" and seen[0]["id"] == vid


def test_unknown_storage_backend(tmp_path):
    s = Settings(data_dir=tmp_path / "d5", secret_key=SECRET, api_key=KEY, storage="nope")
    with pytest.raises(RuntimeError, match="unknown storage backend"):
        create_app(s)
