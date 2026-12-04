"""OBLIVIONX Media Terminal v3.0 — Flask + yt-dlp backend."""
import ipaddress
import logging
import os
import re
import socket
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, abort, jsonify, render_template, request, send_from_directory
from yt_dlp import YoutubeDL

import media_tools
from platforms import FEATURED, PLATFORMS

try:
    from yt_dlp.version import __version__ as YTDLP_VERSION
except Exception:  # pragma: no cover
    YTDLP_VERSION = "unknown"

APP_NAME = "OblivionX"
APP_VERSION = "3.0.3"

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = BASE_DIR / "downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)

log = logging.getLogger("oblivionx")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

# ---------------------------------------------------------------- configuration
# Set OBLIVIONX_ALLOW_ANY_SITE=1 to let yt-dlp try any public website (private/internal addresses stay blocked).
ALLOW_ANY_SITE = os.environ.get("OBLIVIONX_ALLOW_ANY_SITE", "0") == "1"
SIZE_CAPS = {"0", "16", "25", "50", "100"}  # MB; "0" = no limit
MAX_URL_LENGTH = 2048
MAX_CONCURRENT_DOWNLOADS = int(os.environ.get("OBLIVIONX_MAX_JOBS", "2"))
FILE_TTL_SECONDS = int(os.environ.get("OBLIVIONX_FILE_TTL_MINUTES", "60")) * 60
MAX_FILESIZE = 2 * 1024 * 1024 * 1024
AUDIO_BITRATES = {"128", "192", "256", "320"}
RATE_LIMITS = {"preview": (20, 60), "download": (8, 60)}  # (requests, seconds) per IP

JOBS = {}
JOBS_LOCK = threading.Lock()
SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_DOWNLOADS)
JOB_ID_RE = re.compile(r"[a-f0-9]{32}")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class DownloadCancelled(Exception):
    pass


class RequestError(ValueError):
    def __init__(self, message, code="bad_request", status=400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


# ---------------------------------------------------------------- helpers
def youtube_extractor_args():
    """Use the mweb client with a local BgUtils PO-token provider for YouTube."""
    return {
        "youtube": {"player_client": ["mweb"]},
        "youtubepot-bgutilhttp": {"base_url": ["http://127.0.0.1:4416"]},
    }


def has_ffmpeg() -> bool:
    return media_tools.tools_available()


def is_public_host(host: str) -> bool:
    """True only if every address the host resolves to is a public internet address."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            return False
    return bool(infos)


def detect_platform(raw_url: str):
    """Return a platform key for a supported URL (or 'web' in allow-any mode), otherwise None."""
    try:
        p = urlparse((raw_url or "").strip())
        if p.scheme not in ("http", "https") or not p.hostname:
            return None
        host = p.hostname.lower().rstrip(".")
        for key, (_label, hosts) in PLATFORMS.items():
            if any(host == h or host.endswith("." + h) for h in hosts):
                return key
        if ALLOW_ANY_SITE and "." in host and is_public_host(host):
            return "web"
    except Exception:
        pass
    return None


def valid_media_url(raw_url: str) -> bool:
    raw_url = (raw_url or "").strip()
    return 0 < len(raw_url) <= MAX_URL_LENGTH and detect_platform(raw_url) is not None


def clean_text(value, limit=500):
    return ANSI_RE.sub("", str(value or "")).strip()[:limit]


def friendly_error(exc, platform=None) -> tuple:
    """Translate yt-dlp / system errors into (code, message) safe to show users."""
    raw = clean_text(exc, 800).lower()
    rules = [
        ("convert", ("ffmpeg failed", "could not read the downloaded file", "verification failed", "empty output"),
         "The video downloaded but couldn't be converted for Messenger. Try a lower resolution."),
        ("ffmpeg", ("ffmpeg", "ffprobe"),
         "FFmpeg is required for this option but was not found. Install FFmpeg and add it to PATH."),
        ("rate", ("sign in to confirm you're not a bot", "confirm you're not a bot",
                   "http error 403", "403 forbidden", "po token", "nsig extraction failed",
                   "javascript challenge", "rate-limit reached", "too many requests"),
         "YouTube is temporarily blocking requests from this server. Try again later."),
        ("private", ("private video", "this video is private", "private account", "login required",
                     "members-only", "restricted video", "requires authentication"),
         "This media is private or requires authentication. OBLIVIONX only handles public media."),
        ("age", ("age-restricted", "age restricted", "confirm your age"),
         "This media is age-restricted and can't be fetched without signing in."),
        ("geo", ("not available in your country", "geo restrict", "geo-restrict", "blocked it in your country"),
         "This media isn't available in your region."),
        ("live", ("is live", "live event", "premieres in", "will begin in"),
         "Live streams and premieres can't be downloaded until they have ended."),
        ("unavailable", ("video unavailable", "has been removed", "no longer available", "does not exist",
                         "not available", "404", "deleted", "terminated"),
         "This media is unavailable. It may have been removed or the link may be wrong."),
        ("rate", ("429", "too many requests"),
         "The platform is rate-limiting requests. Wait a few minutes and try again."),
        ("unsupported", ("unsupported url", "no video formats", "no video could be found",
                         "no suitable", "no media found"),
         "No downloadable media was found at this link. Open a single video, Reel or post."),
        ("network", ("timed out", "timeout", "name or service not known", "urlopen error",
                     "connection", "network is unreachable", "temporary failure"),
         "Couldn't reach the platform. Check your internet connection and try again."),
        ("size", ("larger than max-filesize", "file is larger"),
         "This file is larger than the 2 GB limit."),
    ]
    if any(term in raw for term in ("botguard", "pot provider", "not a bot", "sign in to confirm", "nsig extraction failed")):
        return "rate", ("YouTube is rejecting requests from this server (bot check or PO-token issue). "
                        "Wait a while and try again; this can be caused by the hosting server IP.")
    for code, needles, message in rules:
        if any(n in raw for n in needles):
            return code, message
    if platform == "youtube":
        return "youtube_unknown", ("YouTube returned an extraction error OBLIVIONX couldn't identify. "
                                   "Try another public video. If every video fails, YouTube may be restricting the server IP.")
    return "unknown", ("The source couldn't be read. It may be temporarily blocked or unavailable. "
                       "Try again later; if it keeps failing, contact the site administrator.")


def error_response(message, code, status):
    return jsonify(error=message, code=code), status


def parse_request(data) -> dict:
    """Validate a preview/download request body. Raises RequestError."""
    url = (data.get("url") or "").strip()
    if not url:
        raise RequestError("Paste a link first.", "empty")
    if not valid_media_url(url):
        raise RequestError("That isn't a supported link. Use a public link from a supported platform.", "unsupported")

    mode = str(data.get("mode") or "video").strip().lower()
    raw_quality = data.get("quality")
    quality = str(raw_quality or "best").strip().lower()
    bitrate = str(data.get("bitrate") or "192").strip()

    if quality == "audio":  # v1.0 clients
        mode, quality = "audio", "best"
    if mode == "video" and quality == "messenger":  # v1.2 clients
        mode, quality = "messenger", "best"
    elif mode == "messenger" and raw_quality is None:
        quality = "1080"
    if mode not in ("video", "audio", "messenger"):
        raise RequestError("Unsupported download mode.", "bad_mode")
    if quality != "best" and not (quality.isdigit() and 1 <= int(quality) <= 10000):
        raise RequestError("Unsupported quality option.", "bad_quality")
    if bitrate not in AUDIO_BITRATES:
        raise RequestError("Unsupported audio bitrate.", "bad_bitrate")
    size_cap = str(data.get("size_cap") or "0")
    if size_cap not in SIZE_CAPS:
        raise RequestError("Unsupported size limit.", "bad_size")
    return {"url": url, "mode": mode, "quality": quality, "bitrate": bitrate,
            "size_cap": int(size_cap) if mode == "messenger" else 0, "platform": detect_platform(url)}


def make_format(mode, ffmpeg_ok=True):
    if mode == "audio":
        return "ba/b"
    # Without FFmpeg only single-file (progressive) formats can be saved.
    return "bv*+ba/b" if ffmpeg_ok else "b[ext=mp4]/b"


def make_sort(mode, quality):
    """yt-dlp format sorting. 'res' is the short side, so portrait Reels are handled correctly."""
    if mode == "audio":
        return []
    res = "res" if quality == "best" else f"res:{int(quality)}"
    if mode == "messenger":  # H.264/AAC sources make the Messenger conversion faster
        return [res, "vcodec:h264", "acodec:aac", "ext:mp4:m4a"]
    return [res, "ext:mp4:m4a"]


def display_name(filename: str) -> str:
    return re.sub(r"^[a-f0-9]{32}_", "", filename or "") or "download"


# ---------------------------------------------------------------- rate limiting
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def rate_limited(bucket: str) -> bool:
    limit, window = RATE_LIMITS[bucket]
    now = time.monotonic()
    key = (bucket, request.remote_addr or "?")
    with _hits_lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
    return False


# ---------------------------------------------------------------- jobs
def public_job(job: dict) -> dict:
    return {k: v for k, v in job.items() if not k.startswith("_") and k not in ("path", "url")}


def remove_job_files(job_id: str):
    for p in DOWNLOAD_DIR.glob(f"{job_id}_*"):
        try:
            p.unlink()
        except OSError:
            pass


def cleanup_expired():
    """Delete finished jobs and their files after the TTL, plus orphaned files."""
    now = time.time()
    with JOBS_LOCK:
        stale = [jid for jid, j in JOBS.items()
                 if j.get("_finished") and now - j["_finished"] > FILE_TTL_SECONDS]
        for jid in stale:
            JOBS.pop(jid, None)
        known = set(JOBS)
    for jid in stale:
        remove_job_files(jid)
    for p in DOWNLOAD_DIR.iterdir():
        m = re.match(r"([a-f0-9]{32})_", p.name)
        if m and m.group(1) not in known:
            try:
                if p.is_file() and now - p.stat().st_mtime > FILE_TTL_SECONDS:
                    p.unlink()
            except OSError:
                pass


def _cleanup_loop():  # pragma: no cover
    while True:
        time.sleep(600)
        try:
            cleanup_expired()
        except Exception:
            log.exception("cleanup failed")


def update_job(job_id, **fields):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(fields)


def finish_job(job_id, **fields):
    update_job(job_id, _finished=time.time(), indeterminate=False, **fields)


def progress_hook(job_id):
    def hook(d):
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if not job:
                return
            if job.get("_cancel"):
                raise DownloadCancelled()
            info = d.get("info_dict") or {}
            streams = max(1, len(info.get("requested_formats") or []))
            done_streams = job.get("_streams_done", 0)
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                frac = (done / total) if total else 0
                job["progress"] = round(min(99.0, (done_streams + frac) / streams * 100), 1)
                job["speed"] = clean_text(d.get("_speed_str"), 40)
                job["eta"] = clean_text(d.get("_eta_str"), 40)
                job["message"] = "Downloading…"
                job["indeterminate"] = False
            elif d.get("status") == "finished":
                job["_streams_done"] = done_streams + 1
                job["progress"] = round(min(99.0, (done_streams + 1) / streams * 100), 1)
                job["speed"] = job["eta"] = ""
                job["message"] = "Processing…"
    return hook


def postprocessor_hook(job_id):
    def hook(d):
        if d.get("status") == "started":
            name = d.get("postprocessor", "")
            msg = {"FFmpegExtractAudio": "Converting to MP3…", "Merger": "Merging video and audio…"}.get(
                name, "Finalizing…")
            fields = {"message": msg, "indeterminate": True, "speed": "", "eta": ""}
            if name == "FFmpegExtractAudio":
                fields["stage"] = "convert"
            update_job(job_id, **fields)
    return hook


def locate_output(info, job_id):
    for r in info.get("requested_downloads") or []:
        fp = r.get("filepath") or r.get("_filename")
        if fp and Path(fp).is_file():
            return Path(fp)
    skip = (".part", ".ytdl", ".temp")
    files = [p for p in DOWNLOAD_DIR.glob(f"{job_id}_*")
             if p.is_file() and not p.name.endswith(skip) and not re.search(r"\.f\d+\.", p.name)]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def is_cancelled(job_id) -> bool:
    with JOBS_LOCK:
        return bool(JOBS.get(job_id, {}).get("_cancel"))


def messenger_stage(job_id, path, duration, size_cap):
    """Convert to Messenger Compatible MP4. Raises on failure; never hands back an unverified file."""
    update_job(job_id, status="converting", stage="convert", progress=0, speed="", eta="",
               message=f"Converting for Messenger (under {size_cap} MB)…" if size_cap
               else "Converting for Messenger…")

    def on_progress(frac):
        update_job(job_id, progress=round(min(99.0, frac * 100), 1))

    try:
        return media_tools.messenger_convert(path, duration_hint=duration or 0, size_cap_mb=size_cap,
                                             on_progress=on_progress, should_cancel=lambda: is_cancelled(job_id))
    except media_tools.ConvertCancelled:
        raise DownloadCancelled()


def worker(job_id, req):
    # Wait for a free slot without spinning; stay responsive to cancellation.
    update_job(job_id, status="queued", message="Waiting for a download slot…")
    acquired = False
    while True:
        if SLOTS.acquire(timeout=0.5):
            acquired = True
            break
        if is_cancelled(job_id):
            break
    try:
        if is_cancelled(job_id):
            raise DownloadCancelled()
        update_job(job_id, status="downloading", stage="download", message="Starting…")

        mode, quality = req["mode"], req["quality"]
        ffmpeg_ok = has_ffmpeg()
        if mode in ("audio", "messenger") and not ffmpeg_ok:
            raise RuntimeError("ffmpeg not found")

        opts = {
            "format": make_format(mode, ffmpeg_ok),
            "format_sort": make_sort(mode, quality),
            "outtmpl": str(DOWNLOAD_DIR / f"{job_id}_%(title).120s.%(ext)s"),
            "noplaylist": True,
            "playlist_items": "1",
            "restrictfilenames": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "progress_hooks": [progress_hook(job_id)],
            "postprocessor_hooks": [postprocessor_hook(job_id)],
            "merge_output_format": "mp4/mkv",
            "retries": 2,
            "fragment_retries": 2,
            "socket_timeout": 25,
            "extractor_retries": 3,
            "max_filesize": MAX_FILESIZE,
            "extractor_args": youtube_extractor_args(),
        }
        if mode == "audio":
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": req["bitrate"],
            }]

        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(req["url"], download=True)
        if info and info.get("_type") == "playlist":
            entries = [e for e in (info.get("entries") or []) if e]
            info = entries[0] if entries else info

        final_path = locate_output(info or {}, job_id)
        if not final_path:
            raise RuntimeError("Download completed but the output file was not found.")
        warning = None
        if mode == "messenger":
            final_path, warning = messenger_stage(job_id, final_path, (info or {}).get("duration"), req["size_cap"])
        finish_job(
            job_id, status="complete", progress=100, speed="", eta="", stage="done",
            message="Download ready.",
            title=(info or {}).get("title") or final_path.stem,
            filename=final_path.name, size=final_path.stat().st_size,
            details=media_tools.describe(final_path) if ffmpeg_ok else {}, warning=warning,
        )
    except Exception as exc:
        remove_job_files(job_id)
        if isinstance(exc, DownloadCancelled) or is_cancelled(job_id) or "DownloadCancelled" in repr(exc):
            finish_job(job_id, status="cancelled", message="Download cancelled.", speed="", eta="")
        else:
            code, message = friendly_error(exc, req.get('platform'))
            log.warning("job %s failed [%s]: %s", job_id, code, clean_text(exc, 300))
            finish_job(job_id, status="error", message=message, code=code, speed="", eta="")
    finally:
        if acquired:
            SLOTS.release()


# ---------------------------------------------------------------- routes
@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' https: data:; "
        "style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
        "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
    )
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/")
def index():
    return render_template("index.html", version=APP_VERSION, ttl=FILE_TTL_SECONDS // 60)


@app.get("/manifest.webmanifest")
def manifest():
    return app.send_static_file("manifest.webmanifest")


@app.get("/sw.js")
def service_worker():
    resp = app.send_static_file("sw.js")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/api/health")
def health():
    with JOBS_LOCK:
        active = sum(1 for j in JOBS.values() if j.get("status") == "downloading")
    return jsonify(name=APP_NAME, version=APP_VERSION, yt_dlp=YTDLP_VERSION,
                   ffmpeg=has_ffmpeg(), active=active, max_jobs=MAX_CONCURRENT_DOWNLOADS,
                   any_site=ALLOW_ANY_SITE, featured=FEATURED,
                   platforms={k: {"label": lbl, "hosts": sorted(h)} for k, (lbl, h) in PLATFORMS.items()})


@app.post("/api/preview")
def preview():
    if rate_limited("preview"):
        return error_response("Too many requests. Wait a moment and try again.", "rate", 429)
    try:
        req = parse_request(request.get_json(silent=True) or {})
    except RequestError as e:
        return error_response(e.message, e.code, e.status)

    opts = {"quiet": True, "no_warnings": True, "skip_download": True,
            "noplaylist": True, "playlist_items": "1", "socket_timeout": 20, "extractor_retries": 3,
            "extractor_args": youtube_extractor_args()}
    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(req["url"], download=False)
    except Exception as exc:
        code, message = friendly_error(exc)
        log.info("preview failed [%s]: %s", code, clean_text(exc, 300))
        return error_response(message, code, 422)

    if not info:
        return error_response("No media was found at this link.", "unsupported", 422)

    multi_item = 0
    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        multi_item = info.get("playlist_count") or len(entries)
        if not entries:
            return error_response("No downloadable media was found at this link.", "unsupported", 422)
        info = {**{k: v for k, v in info.items() if k != "entries"}, **entries[0]}

    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        return error_response("Live streams and premieres can't be downloaded until they have ended.", "live", 422)

    formats = info.get("formats") or []
    resolutions = set()
    for f in formats:
        h, w, vc = f.get("height"), f.get("width"), f.get("vcodec")
        if h and h > 0 and vc not in (None, "none"):
            resolutions.add(int(min(w, h)) if w else int(h))  # short side: 1080x1920 Reels count as 1080p
    heights = sorted(resolutions, reverse=True)
    has_audio = bool(info.get("acodec") not in (None, "none") and info.get("acodec")) or any(
        f.get("acodec") not in (None, "none") for f in formats)

    return jsonify({
        "platform": req["platform"],
        "platform_label": PLATFORMS.get(req["platform"], ("Web",))[0],
        "title": info.get("title") or "Untitled media",
        "thumbnail": info.get("thumbnail"),
        "duration": info.get("duration"),
        "uploader": info.get("uploader") or info.get("channel") or info.get("uploader_id"),
        "view_count": info.get("view_count"),
        "upload_date": info.get("upload_date"),
        "webpage_url": info.get("webpage_url") or req["url"],
        "formats": [{"res": h} for h in heights],
        "audio": has_audio,
        "ffmpeg": has_ffmpeg(),
        "multi_item": multi_item if multi_item and multi_item > 1 else 0,
    })


@app.post("/api/download")
def download():
    if rate_limited("download"):
        return error_response("Too many downloads started. Wait a moment and try again.", "rate", 429)
    try:
        req = parse_request(request.get_json(silent=True) or {})
    except RequestError as e:
        return error_response(e.message, e.code, e.status)
    if req["mode"] in ("audio", "messenger") and not has_ffmpeg():
        return error_response("This option needs FFmpeg, which wasn't found on this machine.", "ffmpeg", 503)

    cleanup_expired()
    job_id = uuid.uuid4().hex
    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "queued", "progress": 0, "message": "Queued…",
            "mode": req["mode"], "platform": req["platform"], "stage": "download",
            "created": datetime.now(timezone.utc).isoformat(),
        }
    threading.Thread(target=worker, args=(job_id, req), daemon=True).start()
    return jsonify(job_id=job_id)


def _job_or_404(job_id):
    if not JOB_ID_RE.fullmatch(job_id):
        abort(404)
    return job_id


@app.get("/api/jobs/<job_id>")
def job_status(job_id):
    _job_or_404(job_id)
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            abort(404)
        data = public_job(job)
    if data.get("filename"):
        data["download_name"] = display_name(data["filename"])
    return jsonify(data)


@app.post("/api/jobs/<job_id>/cancel")
def job_cancel(job_id):
    _job_or_404(job_id)
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            abort(404)
        if job["status"] in ("queued", "downloading", "converting"):
            job["_cancel"] = True
            job["message"] = "Cancelling…"
    return jsonify(ok=True)


@app.get("/api/jobs/<job_id>/file")
def job_file(job_id):
    _job_or_404(job_id)
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job or job.get("status") != "complete":
            abort(404)
        filename = job.get("filename")
    if not filename or not (DOWNLOAD_DIR / filename).is_file():
        abort(404)
    return send_from_directory(DOWNLOAD_DIR, filename, as_attachment=True,
                               download_name=display_name(filename))


@app.errorhandler(404)
def not_found(_e):
    if request.path.startswith("/api/"):
        return error_response("Not found. The file may have expired.", "not_found", 404)
    return "Not found", 404


@app.errorhandler(413)
def too_large(_e):
    return error_response("Request too large.", "too_large", 413)


def start_background_tasks():
    cleanup_expired()
    threading.Thread(target=_cleanup_loop, daemon=True).start()


if __name__ == "__main__":
    host = os.environ.get("OBLIVIONX_HOST", "0.0.0.0")
    port = int(os.environ.get("OBLIVIONX_PORT", "5000"))
    start_background_tasks()
    log.info("%s Media Terminal v%s on http://%s:%s", APP_NAME, APP_VERSION, host, port)
    app.run(host=host, port=port, debug=False, threaded=True)
