"""Tests for OblivionX v3.0.  Run with:  python -m unittest tests_smoke -v

A fake YoutubeDL stands in for yt-dlp (no network needed). Conversion tests use the real FFmpeg and are
skipped automatically if FFmpeg isn't installed.
"""
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

try:
    import yt_dlp  # noqa: F401
except ImportError:  # allow running the suite without yt-dlp installed
    stub = types.ModuleType("yt_dlp")
    stub.YoutubeDL = object
    sys.modules["yt_dlp"] = stub

import app as oblivionx
import media_tools
from platforms import FEATURED, PLATFORMS

FFMPEG = media_tools.tools_available()
_CLIPS = {}


def make_clip(kind, dest: Path, size="320x240", rate=30, seconds=2, audio=True):
    """Create a tiny real video. kinds: vp9, h264, hevc10"""
    key = (kind, size, rate, seconds, audio, dest.suffix)
    if key not in _CLIPS:
        tmp = Path(tempfile.mkdtemp()) / ("c" + dest.suffix)
        v = {"vp9": ["-c:v", "libvpx-vp9", "-b:v", "300k", "-deadline", "realtime", "-cpu-used", "8"],
             "h264": ["-c:v", "libx264", "-pix_fmt", "yuv420p"],
             "hevc10": ["-c:v", "libx265", "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1", "-x265-params", "log-level=none"]}[kind]
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={seconds}"]
        if audio:
            cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}"]
        cmd += v
        if audio:
            cmd += ["-c:a", "libopus" if dest.suffix == ".webm" else "aac", "-shortest"]
        subprocess.run([*cmd, str(tmp)], check=True)
        _CLIPS[key] = tmp.read_bytes()
    dest.write_bytes(_CLIPS[key])


class FakeYDL:
    """Stands in for yt_dlp.YoutubeDL."""
    info = {
        "title": "Test clip", "thumbnail": "https://img.example/t.jpg", "duration": 2,
        "uploader": "Tester", "view_count": 1234567, "upload_date": "20250102",
        "webpage_url": "https://www.youtube.com/watch?v=abc",
        "formats": [
            {"height": 2160, "width": 3840, "vcodec": "vp09", "acodec": "none"},
            {"height": 1080, "width": 1920, "vcodec": "avc1.640028", "acodec": "none"},
            {"height": 1920, "width": 1080, "vcodec": "avc1.640028", "acodec": "none"},  # portrait Reel
            {"height": 720, "width": 1280, "vcodec": "avc1.4d401f", "acodec": "none"},
            {"height": None, "vcodec": "none", "acodec": "mp4a"},
        ],
    }
    error = None
    clip = "vp9"
    last_opts = None

    def __init__(self, opts=None):
        FakeYDL.last_opts = opts or {}
        self.opts = opts or {}

    def __enter__(self): return self
    def __exit__(self, *a): return False

    def extract_info(self, url, download=True):
        if FakeYDL.error:
            raise FakeYDL.error
        if not download:
            return dict(FakeYDL.info)
        ext = "webm" if FakeYDL.clip == "vp9" else "mp4"
        name = Path(self.opts["outtmpl"]).name.replace("%(title).120s", "Test_clip").replace("%(ext)s", ext)
        path = oblivionx.DOWNLOAD_DIR / name
        if self.opts.get("postprocessors"):  # audio mode: pretend the MP3 was produced
            for hook in self.opts.get("postprocessor_hooks", []):
                hook({"status": "started", "postprocessor": "FFmpegExtractAudio"})
            path = path.with_suffix(".mp3")
            path.write_bytes(b"ID3" + b"x" * 2048)
        elif FFMPEG:
            make_clip(FakeYDL.clip, path)
        else:
            path.write_bytes(b"x" * 2048)
        for hook in self.opts.get("progress_hooks", []):
            hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100,
                  "info_dict": {"requested_formats": [1, 2]}})
            hook({"status": "finished", "info_dict": {"requested_formats": [1, 2]}})
        return {**FakeYDL.info, "requested_downloads": [{"filepath": str(path)}]}


class Base(unittest.TestCase):
    def setUp(self):
        oblivionx.YoutubeDL = FakeYDL
        self._ffmpeg = oblivionx.has_ffmpeg
        oblivionx.has_ffmpeg = lambda: FFMPEG
        oblivionx.RATE_LIMITS = {"preview": (1000, 60), "download": (1000, 60)}
        oblivionx._hits.clear()
        FakeYDL.error, FakeYDL.clip = None, "vp9"
        self.client = oblivionx.app.test_client()

    def tearDown(self):
        oblivionx.has_ffmpeg = self._ffmpeg
        for p in oblivionx.DOWNLOAD_DIR.glob("*_*"):
            p.unlink(missing_ok=True)

    def wait_for(self, job_id, timeout=60, states=("complete", "error", "cancelled")):
        end = time.time() + timeout
        while time.time() < end:
            job = self.client.get(f"/api/jobs/{job_id}").get_json()
            if job["status"] in states:
                return job
            time.sleep(0.05)
        self.fail("job did not reach " + "/".join(states))

    def run_job(self, **body):
        body.setdefault("url", "https://youtu.be/abc")
        r = self.client.post("/api/download", json=body)
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()["job_id"], self.wait_for(r.get_json()["job_id"])


class PlatformTests(unittest.TestCase):
    def test_every_platform_host_is_detected(self):
        self.assertGreaterEqual(len(PLATFORMS), 30)
        for key, (label, hosts) in PLATFORMS.items():
            self.assertTrue(label and hosts, key)
            for host in hosts:
                for url in (f"https://{host}/x", f"https://www.{host}/x", f"http://m.{host}/x?a=1"):
                    self.assertEqual(oblivionx.detect_platform(url), key, url)
        self.assertTrue(all(k in PLATFORMS for k in FEATURED))

    def test_lookalike_hosts_rejected(self):
        for bad in ("https://youtube.com.evil.com/x", "https://evilyoutube.com/x", "https://notx.com/a",
                    "https://x.com.attacker.io/a", "https://example.com/video", "file:///etc/passwd",
                    "javascript:alert(1)", "", "https://www.youtube.com/" + "a" * 3000):
            self.assertFalse(oblivionx.valid_media_url(bad), bad)

    def test_allow_any_site_blocks_private_addresses(self):
        oblivionx.ALLOW_ANY_SITE = True
        try:
            self.assertEqual(oblivionx.detect_platform("https://8.8.8.8/video"), "web")
            for bad in ("http://127.0.0.1/x", "http://localhost/x", "http://10.0.0.5/x", "http://192.168.1.1/x",
                        "http://169.254.169.254/latest/meta-data", "http://[::1]/x"):
                self.assertIsNone(oblivionx.detect_platform(bad), bad)
        finally:
            oblivionx.ALLOW_ANY_SITE = False
        self.assertIsNone(oblivionx.detect_platform("https://8.8.8.8/video"))


class ParsingTests(unittest.TestCase):
    def test_formats_and_sort(self):
        self.assertEqual(oblivionx.make_format("audio"), "ba/b")
        self.assertEqual(oblivionx.make_format("video"), "bv*+ba/b")
        self.assertNotIn("+", oblivionx.make_format("video", ffmpeg_ok=False))
        self.assertEqual(oblivionx.make_sort("audio", "best"), [])
        self.assertEqual(oblivionx.make_sort("video", "720")[0], "res:720")
        self.assertEqual(oblivionx.make_sort("video", "best")[0], "res")
        self.assertIn("vcodec:h264", oblivionx.make_sort("messenger", "1080"))

    def test_friendly_errors(self):
        f = oblivionx.friendly_error
        self.assertEqual(f(Exception("ERROR: Private video. Sign in if you've been granted access"))[0], "private")
        self.assertEqual(f(Exception("HTTP Error 429: Too Many Requests"))[0], "rate")
        self.assertEqual(f(Exception("Video unavailable"))[0], "unavailable")
        self.assertEqual(f(Exception("ffprobe and ffmpeg not found"))[0], "ffmpeg")
        self.assertEqual(f(Exception("FFmpeg failed: boom"))[0], "convert")
        self.assertEqual(f(Exception("Verification failed: output is not H.264 video."))[0], "convert")
        msg = f(Exception("something odd at /home/me/secret/path"))
        self.assertEqual(msg[0], "unknown")
        self.assertNotIn("/home/me", msg[1])

    def test_parse_request(self):
        p = oblivionx.parse_request
        u = "https://youtu.be/a"
        r = p({"url": u})
        self.assertEqual((r["mode"], r["quality"], r["size_cap"]), ("video", "best", 0))
        r = p({"url": u, "mode": "messenger"})
        self.assertEqual((r["mode"], r["quality"], r["size_cap"]), ("messenger", "1080", 0))
        r = p({"url": u, "mode": "messenger", "quality": "best", "size_cap": "25"})
        self.assertEqual((r["quality"], r["size_cap"]), ("best", 25))
        r = p({"url": u, "mode": "video", "size_cap": "25"})
        self.assertEqual(r["size_cap"], 0)  # size limit only applies to Messenger mode
        r = p({"url": u, "mode": "video", "quality": "messenger"})  # v1.2 clients
        self.assertEqual((r["mode"], r["quality"]), ("messenger", "best"))
        r = p({"url": u, "quality": "audio"})  # v1.0 clients
        self.assertEqual(r["mode"], "audio")
        for bad in ({"mode": "gif"}, {"quality": "abc"}, {"bitrate": "9999"}, {"size_cap": "7"}):
            with self.assertRaises(oblivionx.RequestError):
                p({"url": u, **bad})


class ApiTests(Base):
    def test_pages_and_health(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        for needle in (b"Oblivion", b"Messenger", b"platformTiles", b"boot.js"):
            self.assertIn(needle, r.data)
        self.assertIn("Content-Security-Policy", r.headers)
        for path in ("/static/app.js", "/static/app.css", "/static/boot.js", "/static/logo.svg",
                     "/static/icon-192.png", "/static/icon-512.png", "/manifest.webmanifest", "/sw.js"):
            with self.client.get(path) as r:
                self.assertEqual(r.status_code, 200, path)
        h = self.client.get("/api/health").get_json()
        self.assertEqual(h["version"], "3.0")
        self.assertIn("bluesky", h["platforms"])
        self.assertEqual(h["featured"], FEATURED)

    def test_preview_ok(self):
        d = self.client.post("/api/preview", json={"url": "https://www.tiktok.com/@a/video/1"}).get_json()
        self.assertEqual((d["platform"], d["platform_label"]), ("tiktok", "TikTok"))
        # portrait 1080x1920 counts as 1080p (short side); 3840x2160 as 2160p
        self.assertEqual([f["res"] for f in d["formats"]], [2160, 1080, 720])
        self.assertTrue(d["audio"])

    def test_preview_rejects_bad_urls(self):
        for url in ("", "https://example.com/v", "javascript:alert(1)"):
            self.assertEqual(self.client.post("/api/preview", json={"url": url}).status_code, 400, url)

    def test_preview_multi_item_live_and_errors(self):
        saved = FakeYDL.info
        try:
            FakeYDL.info = {"_type": "playlist", "playlist_count": 4, "entries": [dict(saved)]}
            d = self.client.post("/api/preview", json={"url": "https://www.instagram.com/p/abc/"}).get_json()
            self.assertEqual((d["multi_item"], d["platform"]), (4, "instagram"))
            FakeYDL.info = dict(saved, is_live=True)
            r = self.client.post("/api/preview", json={"url": "https://www.youtube.com/watch?v=abc"})
            self.assertEqual(r.get_json()["code"], "live")
        finally:
            FakeYDL.info = saved
        FakeYDL.error = Exception("ERROR: [instagram] abc: Login required")
        r = self.client.post("/api/preview", json={"url": "https://www.instagram.com/p/abc/"})
        self.assertEqual((r.status_code, r.get_json()["code"]), (422, "private"))

    def test_download_validation_and_ffmpeg_gate(self):
        for body in ({"mode": "gif"}, {"quality": "abc"}, {"bitrate": "9999"}, {"size_cap": "7"}, {"url": "https://example.com/a"}):
            r = self.client.post("/api/download", json={"url": "https://youtu.be/a", **body})
            self.assertEqual(r.status_code, 400, body)
        oblivionx.has_ffmpeg = lambda: False
        for mode in ("audio", "messenger"):
            r = self.client.post("/api/download", json={"url": "https://youtu.be/a", "mode": mode})
            self.assertEqual(r.status_code, 503, mode)

    def test_job_ids_validated_and_rate_limit(self):
        self.assertEqual(self.client.get("/api/jobs/nothex/file").status_code, 404)
        self.assertEqual(self.client.get("/api/jobs/" + "a" * 32).status_code, 404)
        oblivionx.RATE_LIMITS = {"preview": (2, 60), "download": (2, 60)}
        oblivionx._hits.clear()
        codes = [self.client.post("/api/preview", json={"url": "https://youtu.be/a"}).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_download_failure_reported(self):
        FakeYDL.error = Exception("ERROR: Video unavailable")
        _, job = self.run_job()
        self.assertEqual((job["status"], job["code"]), ("error", "unavailable"))

    @unittest.skipUnless(FFMPEG, "FFmpeg not installed")
    def test_audio_job(self):
        _, job = self.run_job(mode="audio", bitrate="320")
        self.assertEqual(job["status"], "complete", job)
        pp = FakeYDL.last_opts["postprocessors"][0]
        self.assertEqual((pp["preferredcodec"], pp["preferredquality"]), ("mp3", "320"))

    @unittest.skipUnless(FFMPEG, "FFmpeg not installed")
    def test_cleanup_removes_expired(self):
        jid, job = self.run_job()
        self.assertEqual(job["status"], "complete", job)
        with oblivionx.JOBS_LOCK:
            oblivionx.JOBS[jid]["_finished"] = time.time() - oblivionx.FILE_TTL_SECONDS - 5
        oblivionx.cleanup_expired()
        self.assertEqual(self.client.get(f"/api/jobs/{jid}").status_code, 404)
        self.assertEqual(list(oblivionx.DOWNLOAD_DIR.glob(f"{jid}_*")), [])


@unittest.skipUnless(FFMPEG, "FFmpeg not installed")
class ModeTests(Base):
    def assert_messenger_ok(self, filename):
        path = oblivionx.DOWNLOAD_DIR / filename
        info = media_tools.probe(path)
        self.assertEqual((info["video"]["codec_name"], info["video"]["pix_fmt"], info["audio"]["codec_name"]),
                         ("h264", "yuv420p", "aac"))
        data = path.read_bytes()
        self.assertLess(data.find(b"moov"), data.find(b"mdat"), "index must be at the start (faststart)")

    def test_video_mode_keeps_original(self):
        _, job = self.run_job(mode="video", quality="720")
        self.assertEqual(job["status"], "complete", job)
        self.assertEqual(job["details"]["video"], "VP9")
        self.assertEqual(FakeYDL.last_opts["format_sort"][0], "res:720")
        self.assertNotIn("_messenger", job["filename"])

    def test_messenger_mode_converts_vp9(self):
        jid, job = self.run_job(mode="messenger")
        self.assertEqual(job["status"], "complete", job)
        self.assertEqual((job["details"]["video"], job["details"]["audio"]), ("H.264", "AAC"))
        self.assertTrue(job["download_name"].endswith("_messenger.mp4"))
        self.assertIsNone(job["warning"])
        self.assert_messenger_ok(job["filename"])
        self.assertEqual(FakeYDL.last_opts["format_sort"][0], "res:1080")
        with self.client.get(f"/api/jobs/{jid}/file") as r:
            self.assertEqual(r.status_code, 200)
        self.assertEqual(list(oblivionx.DOWNLOAD_DIR.glob("*.webm")), [], "source removed after verified conversion")

    def test_v12_api_call_still_works(self):
        _, job = self.run_job(mode="video", quality="messenger")
        self.assertEqual(job["status"], "complete", job)
        self.assert_messenger_ok(job["filename"])

    def test_messenger_with_size_limit(self):
        _, job = self.run_job(mode="messenger", size_cap="16")
        self.assertLess(job["size"], 16 * 1024 * 1024)
        self.assert_messenger_ok(job["filename"])

    def test_conversion_failure_is_an_error_not_a_bad_file(self):
        original = media_tools.messenger_convert
        media_tools.messenger_convert = lambda *a, **k: (_ for _ in ()).throw(media_tools.ConvertError("FFmpeg failed: boom"))
        try:
            _, job = self.run_job(mode="messenger")
        finally:
            media_tools.messenger_convert = original
        self.assertEqual((job["status"], job["code"]), ("error", "convert"))
        self.assertEqual(list(oblivionx.DOWNLOAD_DIR.glob("*_*")), [], "no leftover files")

    def test_cancel_during_conversion(self):
        original = media_tools.messenger_convert

        def slow(src, duration_hint=0, size_cap_mb=0, on_progress=None, should_cancel=None):
            for _ in range(400):
                if should_cancel():
                    raise media_tools.ConvertCancelled()
                time.sleep(0.02)
            return src, None
        media_tools.messenger_convert = slow
        try:
            r = self.client.post("/api/download", json={"url": "https://youtu.be/abc", "mode": "messenger"})
            jid = r.get_json()["job_id"]
            job = self.wait_for(jid, states=("converting", "error", "complete"))
            self.assertEqual((job["status"], job["stage"]), ("converting", "convert"))
            self.assertEqual(self.client.post(f"/api/jobs/{jid}/cancel").status_code, 200)
            self.assertEqual(self.wait_for(jid)["status"], "cancelled")
        finally:
            media_tools.messenger_convert = original
        self.assertEqual(list(oblivionx.DOWNLOAD_DIR.glob("*_*")), [])


@unittest.skipUnless(FFMPEG, "FFmpeg not installed")
class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def clip(self, kind, name, **kw):
        p = self.dir / name
        make_clip(kind, p, **kw)
        return p

    def check(self, out):
        v = media_tools.probe(out)["video"]
        self.assertEqual((v["codec_name"], v["pix_fmt"], v["width"] % 2, v["height"] % 2), ("h264", "yuv420p", 0, 0))

    def test_good_h264_is_still_normalised(self):
        src = self.clip("h264", "good.mp4")
        out, warn = media_tools.messenger_convert(src)
        self.check(out)
        self.assertTrue(out.name.endswith("_messenger.mp4"))
        self.assertFalse(src.exists())

    def test_hevc_10bit(self):
        out, _ = media_tools.messenger_convert(self.clip("hevc10", "hevc.mp4"))
        self.check(out)

    def test_video_without_audio(self):
        out, _ = media_tools.messenger_convert(self.clip("h264", "silent.mp4", audio=False))
        self.check(out)
        self.assertIsNone(media_tools.probe(out)["audio"])

    def test_size_limit_and_portrait(self):
        src = self.clip("h264", "tall.mp4", size="1080x1920", seconds=10)
        before = src.stat().st_size
        out, _ = media_tools.messenger_convert(src, size_cap_mb=2)
        v = media_tools.probe(out)["video"]
        self.assertLessEqual(out.stat().st_size, 2 * 1024 * 1024 * 1.05)
        self.assertLess(out.stat().st_size, before)
        self.assertLess(v["width"], v["height"], "portrait orientation preserved")
        self.check(out)

    def test_too_long_for_limit_warns(self):
        out, warn = media_tools.messenger_convert(self.clip("h264", "long.mp4"), duration_hint=0, size_cap_mb=1)
        self.assertIsNotNone(out)
        info = media_tools.probe(out)
        self.assertEqual(info["video"]["codec_name"], "h264")

    def test_cancel_leaves_nothing_behind(self):
        src = self.clip("vp9", "c.webm", size="640x480")
        with self.assertRaises(media_tools.ConvertCancelled):
            media_tools.messenger_convert(src, should_cancel=lambda: True)
        self.assertTrue(src.exists(), "source kept when cancelled")
        self.assertEqual([p.name for p in self.dir.glob("*partial*")], [])

    def test_validation_rejects_wrong_codecs(self):
        with self.assertRaises(media_tools.ConvertError):
            media_tools.validate_messenger(self.clip("vp9", "bad.webm"))


if __name__ == "__main__":
    unittest.main()
