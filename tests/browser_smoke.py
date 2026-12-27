"""Optional end-to-end Studio check. Run explicitly with pytest tests/browser_smoke.py."""

import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def studio(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    origin = "http://127.0.0.1:" + port
    key = secrets.token_urlsafe(24)
    env = {k: v for k, v in os.environ.items() if not k.startswith("REELVAULT_")}
    env.update(
        REELVAULT_API_KEY=key,
        REELVAULT_SECRET_KEY=secrets.token_urlsafe(48),
        REELVAULT_DATA_DIR=str(tmp_path / "data"),
        REELVAULT_HOST="127.0.0.1",
        REELVAULT_PORT=port,
        REELVAULT_BASE_URL=origin,
        REELVAULT_LADDER="360:600",
        REELVAULT_FFMPEG_PRESET="ultrafast",
    )
    proc = subprocess.Popen([sys.executable, "-m", "reelvault"], env=env)
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen(origin + "/healthz", timeout=1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("Test server did not start")
        yield origin, key
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_interrupted_studio_upload(studio, tmp_path):
    origin, key = studio
    file = tmp_path / "درس.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=30",
            "-t",
            "8",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            str(file),
        ],
        check=True,
    )
    wrong = tmp_path / "wrong.mp4"
    wrong.write_bytes(bytes(file.stat().st_size))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(locale="fa-IR")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin + "/admin")
        page.fill("#key", key)
        page.click("#login button")

        def disconnect(route):
            if route.request.headers.get("upload-offset") == "4194304":
                route.abort()
            else:
                route.continue_()

        pattern = "**/v1/uploads/*"
        page.route(pattern, disconnect)
        page.set_input_files("#files", file)
        page.wait_for_selector('progress[value="4194304"]')
        page.reload()
        page.unroute(pattern, disconnect)
        page.wait_for_selector('progress[value="4194304"]')
        for path in (wrong, file):
            with page.expect_file_chooser() as picker:
                page.click(".job .outline")
            picker.value.set_files(path)
            if path == wrong:
                expect(page.locator(".job")).to_contain_text("محتوا متفاوت است")
        page.wait_for_selector(".ready", timeout=60000)
        page.click('[data-action="preview"]')
        frame = page.frame_locator("iframe")
        frame.locator(".plyr__control--overlaid").click()
        page.frames[-1].wait_for_function("document.querySelector('video').currentTime > 0.1")
        page.fill("#message", "cut here")
        page.click("#marker button")
        expect(page.locator(".marker")).to_have_count(1)
        page.click(".resolve")
        expect(page.locator(".marker.resolved")).to_have_count(1)
        page.click("#loop")
        expect(page.locator("#loop")).to_have_attribute("aria-pressed", "true")
        page.click("#loop")
        page.click(".share-here")
        assert float(page.input_value("#start")) > 0
        page.fill("#budget", "0.001")
        expect(page.locator("#share button")).to_be_disabled()
        page.fill("#budget", "500")
        expect(page.locator("#mode")).to_have_value("360p")
        page.fill("#start", "3")
        page.click("#share button")
        expect(page.locator("#output input")).to_have_count(3)
        page.click("#close")
        page.set_viewport_size({"width": 375, "height": 812})
        page.select_option("#lang", "en")
        expect(page.locator("html")).to_have_attribute("lang", "en")
        page.click("#colors")
        page.click('[data-choice="Midnight"]')
        page.reload()
        expect(page.locator("html")).to_have_attribute("data-theme", "Midnight")
        for code in ["es", "fr", "ar", "tr", "en", "fa"]:
            page.select_option("#lang", code)
            expect(page.locator("html")).to_have_attribute("lang", code)
            expect(page.locator("html")).to_have_attribute("dir", "rtl" if code in ("fa", "ar") else "ltr")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#list")
        expect(page.locator("#cards article")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
        browser.close()
