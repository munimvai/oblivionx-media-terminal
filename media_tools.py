"""OBLIVIONX — FFmpeg helpers.

Messenger Compatible output uses the recipe verified in v1.2: libx264 (CRF 23, veryfast), even
dimensions, yuv420p, AAC 128 kbps, original frame timing, faststart. The result is checked with
ffprobe and only published after it passes. An optional size limit fits the video under a chosen
number of megabytes with two-pass encoding.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

CODEC_NAMES = {"h264": "H.264", "hevc": "HEVC", "vp9": "VP9", "vp8": "VP8", "av1": "AV1", "mpeg4": "MPEG-4",
               "aac": "AAC", "opus": "Opus", "mp3": "MP3", "vorbis": "Vorbis", "ac3": "AC-3", "eac3": "E-AC-3"}
AUDIO_BPS_CAPPED = 128_000


class ConvertCancelled(Exception):
    pass


class ConvertError(RuntimeError):
    pass


def tools_available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def probe(path) -> dict:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise ConvertError("Could not read the downloaded file.")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    try:
        duration = float(fmt.get("duration") or (video or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return {"video": video, "audio": audio, "duration": duration, "size": Path(path).stat().st_size}


def describe(path) -> dict:
    """Short human-readable summary of a finished file."""
    try:
        info = probe(path)
    except Exception:
        return {}
    v, a = info["video"], info["audio"]
    out = {}
    if v:
        out["video"] = CODEC_NAMES.get(v.get("codec_name"), (v.get("codec_name") or "").upper())
        out["resolution"] = f"{v.get('width')}×{v.get('height')}"
    if a:
        out["audio"] = CODEC_NAMES.get(a.get("codec_name"), (a.get("codec_name") or "").upper())
    return out


def validate_messenger(path):
    """Raise ConvertError unless the file is H.264 (yuv420p) with AAC audio only."""
    info = probe(path)
    v, a = info["video"], info["audio"]
    if not v or v.get("codec_name") != "h264":
        raise ConvertError("Verification failed: output is not H.264 video.")
    if v.get("pix_fmt") != "yuv420p":
        raise ConvertError("Verification failed: output is not yuv420p.")
    if a and a.get("codec_name") != "aac":
        raise ConvertError("Verification failed: audio is not AAC.")


def _run_ffmpeg(args, duration, on_progress, should_cancel, lo=0.0, hi=1.0):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-progress", "pipe:1", "-nostats", *args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    tail = []
    try:
        for line in proc.stdout:
            line = line.strip()
            if should_cancel and should_cancel():
                proc.kill()
                raise ConvertCancelled()
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    secs = int(line.split("=", 1)[1]) / 1_000_000
                except ValueError:
                    continue
                if duration > 0 and on_progress:
                    on_progress(lo + (hi - lo) * min(1.0, secs / duration))
            elif line and "=" not in line:
                tail.append(line)
                tail = tail[-8:]
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.wait()
    if proc.returncode != 0:
        raise ConvertError("FFmpeg failed: " + " | ".join(tail)[:300])


def _run_with_fps_fallback(args, *a, **kw):
    """-fps_mode needs FFmpeg 5.1+; older builds use -vsync."""
    try:
        _run_ffmpeg(args, *a, **kw)
    except ConvertError as exc:
        if "fps_mode" not in str(exc):
            raise
        i = args.index("-fps_mode")
        _run_ffmpeg(args[:i] + ["-vsync", "0"] + args[i + 2:], *a, **kw)


def _height_for_bitrate(video_bps: float) -> int:
    for floor, height in ((3_000_000, 1080), (1_500_000, 720), (700_000, 480), (350_000, 360)):
        if video_bps >= floor:
            return height
    return 240


def _short_side_scale(short_side: int) -> str:
    """Limit the short side (so portrait videos keep their quality) and keep even dimensions."""
    s = int(short_side)
    return (f"scale=w='if(lt(iw,ih),trunc(min(iw,{s})/2)*2,-2)':"
            f"h='if(lt(iw,ih),-2,trunc(min(ih,{s})/2)*2)'")


def _safe_unlink(*paths):
    for p in paths:
        try:
            Path(p).unlink()
        except FileNotFoundError:
            pass


def messenger_convert(src, duration_hint=0.0, size_cap_mb=0, on_progress=None, should_cancel=None):
    """Return (final_path, warning). The source is removed only after the new file is validated."""
    src = Path(src)
    info = probe(src)
    if not info["video"]:
        return src, None  # audio-only source: nothing to convert
    duration = info["duration"] or float(duration_hint or 0)
    cap_bytes = int(size_cap_mb) * 1024 * 1024
    has_audio = bool(info["audio"])
    target = src.with_name(src.stem + "_messenger.mp4")
    partial = target.with_name(target.stem + ".partial.mp4")
    _safe_unlink(target, partial)
    warning = None

    maps = ["-map", "0:v:0", "-map", "0:a:0?"]
    even = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    audio = ["-c:a", "aac", "-b:a", "128k"]

    def standard():
        _run_with_fps_fallback(
            ["-i", str(src), *maps, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-vf", even,
             "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", *audio, "-movflags", "+faststart", str(partial)],
            duration, on_progress, should_cancel)

    def fit():
        nonlocal warning
        video_bps = cap_bytes * 8 * 0.92 / duration - (AUDIO_BPS_CAPPED if has_audio else 0)
        if video_bps < 120_000:
            warning = (f"This video is too long to fit under {size_cap_mb} MB at watchable quality, "
                       "so the size limit was skipped.")
            return standard()
        kbps = max(100, int(video_bps / 1000))
        log = str(src.with_name(src.stem + ".pass"))
        common = ["-i", str(src), "-vf", _short_side_scale(_height_for_bitrate(video_bps)), "-c:v", "libx264",
                  "-preset", "veryfast", "-profile:v", "high", "-pix_fmt", "yuv420p", "-b:v", f"{kbps}k",
                  "-passlogfile", log]
        try:
            _run_ffmpeg([*common, "-map", "0:v:0", "-an", "-pass", "1", "-f", "null", os.devnull],
                        duration, on_progress, should_cancel, 0.0, 0.5)
            _run_ffmpeg([*common, "-maxrate", f"{int(kbps * 1.3)}k", "-bufsize", f"{kbps * 2}k", *maps,
                         *audio, "-ac", "2", "-pass", "2", "-movflags", "+faststart", str(partial)],
                        duration, on_progress, should_cancel, 0.5, 1.0)
        finally:
            for p in src.parent.glob(src.stem + ".pass*"):
                _safe_unlink(p)

    try:
        if cap_bytes and duration > 0 and info["size"] > cap_bytes * 0.9:
            fit()  # the source is already too big: go straight to a size-targeted encode
        else:
            standard()
            if cap_bytes and duration > 0 and partial.is_file() and partial.stat().st_size > cap_bytes:
                _safe_unlink(partial)
                fit()
        if not partial.is_file() or partial.stat().st_size == 0:
            raise ConvertError("FFmpeg produced an empty output file.")
        validate_messenger(partial)
        os.replace(partial, target)
    except BaseException:
        _safe_unlink(partial, target)
        raise
    _safe_unlink(src)
    if cap_bytes and target.stat().st_size > cap_bytes * 1.05 and not warning:
        warning = f"The result is slightly above {size_cap_mb} MB."
    return target, warning
