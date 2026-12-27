"""ffmpeg based HLS packaging: one pass, several renditions, one master playlist."""
import json
import shutil
import subprocess
from pathlib import Path


class TranscodeError(RuntimeError):
    pass


def probe(src: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(src)],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise TranscodeError(f"ffprobe failed: {out.stderr.strip()[-400:]}")
    info = json.loads(out.stdout or "{}")
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise TranscodeError("no video stream found")
    audio = any(s.get("codec_type") == "audio" for s in info.get("streams", []))
    duration = float(info.get("format", {}).get("duration") or video.get("duration") or 0)
    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    # respect rotation metadata (phones)
    rot = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"]))
    if rot in (90, 270):
        width, height = height, width
    return {"duration": duration, "width": width, "height": height, "has_audio": audio}


def pick_ladder(src_height: int, ladder: list[tuple[int, int]]) -> list[tuple[int, int]]:
    rungs = [r for r in ladder if r[0] <= max(src_height, 1)]
    if not rungs:  # source smaller than every rung: keep the smallest rung at source size
        h, kbps = ladder[-1]
        rungs = [(src_height - src_height % 2 or h, kbps)]
    return rungs


def build_command(src: Path, out: Path, rungs, has_audio: bool, segment_seconds: int, preset: str) -> list[str]:
    n = len(rungs)
    split = f"[0:v]split={n}" + "".join(f"[v{i}]" for i in range(n))
    scales = [f"[v{i}]scale=-2:{h}:flags=bicubic[v{i}o]" for i, (h, _) in enumerate(rungs)]
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-filter_complex", ";".join([split] + scales)]
    stream_map = []
    for i, (h, kbps) in enumerate(rungs):
        cmd += ["-map", f"[v{i}o]",
                f"-c:v:{i}", "libx264", f"-b:v:{i}", f"{kbps}k",
                f"-maxrate:v:{i}", f"{int(kbps * 1.07)}k", f"-bufsize:v:{i}", f"{int(kbps * 1.5)}k"]
        if has_audio:
            cmd += ["-map", "0:a:0", f"-c:a:{i}", "aac", f"-b:a:{i}", "128k" if h >= 480 else "96k", f"-ac:a:{i}", "2"]
            stream_map.append(f"v:{i},a:{i},name:{h}p")
        else:
            stream_map.append(f"v:{i},name:{h}p")
    gop = segment_seconds * 30
    cmd += ["-preset", preset, "-profile:v", "high", "-pix_fmt", "yuv420p",
            "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0",
            "-force_key_frames", f"expr:gte(t,n_forced*{segment_seconds})",
            "-f", "hls", "-hls_time", str(segment_seconds), "-hls_playlist_type", "vod",
            "-hls_flags", "independent_segments",
            "-hls_segment_filename", str(out / "%v" / "seg_%04d.ts"),
            "-master_pl_name", "master.m3u8",
            "-var_stream_map", " ".join(stream_map),
            str(out / "%v" / "index.m3u8")]
    if has_audio:
        # Keep audio out of the adaptive video master so players never switch to a black screen.
        cmd += ["-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "48k", "-ac", "1",
                "-f", "hls", "-hls_time", str(segment_seconds), "-hls_playlist_type", "vod",
                "-hls_segment_filename", str(out / "audio" / "seg_%04d.ts"), str(out / "audio" / "index.m3u8")]
    return cmd


def thumbnail(src: Path, out: Path, at: float):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{at:.2f}", "-i", str(src),
                    "-frames:v", "1", "-vf", "scale=-2:360", str(out / "thumb.jpg")], capture_output=True)


def sprites(src: Path, out: Path, duration: float, width: int, height: int, interval: int = 5,
            cols: int = 10, rows: int = 10, tw: int = 160):
    """Seek-bar preview thumbnails: tiled JPEG sheets + a WebVTT index (works with Plyr, Video.js, Vidstack)."""
    if duration <= 0 or interval <= 0:
        return 0
    th = max(2, int(round(tw * height / max(width, 1) / 2)) * 2)
    res = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                          "-vf", f"fps=1/{interval},scale={tw}:{th},tile={cols}x{rows}", "-q:v", "5",
                          str(out / "sprite_%d.jpg")], capture_output=True)
    if res.returncode != 0:
        return 0
    sheets = len(list(out.glob("sprite_*.jpg")))
    n = min(int(-(-duration // interval)), sheets * cols * rows)

    def ts(x):
        x = min(x, duration)
        return f"{int(x // 3600):02d}:{int(x % 3600 // 60):02d}:{x % 60:06.3f}"
    lines = ["WEBVTT", ""]
    per = cols * rows
    for i in range(n):
        sheet, idx = i // per + 1, i % per
        x, y = (idx % cols) * tw, (idx // cols) * th
        lines += [f"{ts(i * interval)} --> {ts((i + 1) * interval)}", f"sprite_{sheet}.jpg#xywh={x},{y},{tw},{th}", ""]
    (out / "thumbs.vtt").write_text("\n".join(lines))
    return n


def package(src: Path, out: Path, ladder, segment_seconds: int = 4, preset: str = "veryfast",
            sprite_interval: int = 5) -> dict:
    info = probe(src)
    rungs = pick_ladder(info["height"], ladder)
    tmp = out.with_name(out.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for h, _ in rungs:
        (tmp / f"{h}p").mkdir()
    if info["has_audio"]:
        (tmp / "audio").mkdir()
    cmd = build_command(src, tmp, rungs, info["has_audio"], segment_seconds, preset)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not (tmp / "master.m3u8").exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise TranscodeError(f"ffmpeg failed: {res.stderr.strip()[-600:]}")
    thumbnail(src, tmp, info["duration"] * 0.1 if info["duration"] > 1 else 0)
    info["previews"] = sprites(src, tmp, info["duration"], info["width"], info["height"], sprite_interval)
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)
    info["renditions"] = [{"name": f"{h}p", "height": h, "bitrate_kbps": k} for h, k in rungs]
    def payload(directory):
        return sum(f.stat().st_size for f in directory.glob("seg_*.ts"))

    for variant in info["renditions"]:
        variant["bytes"] = payload(out / variant["name"])
    info["audio_bytes"] = payload(out / "audio") or None
    return info
