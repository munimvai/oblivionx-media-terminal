# OblivionX Media Terminal v3.0.1

A personal media downloading site. Paste a public link, preview it, and save it in high quality, or as a Messenger-compatible MP4. Flask + yt-dlp + FFmpeg.

## Quick start (Windows cmd)

```bat
py -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
winget install Gyan.FFmpeg
python app.py
```

Open http://127.0.0.1:5000. Reopen cmd after installing FFmpeg so it is on PATH. The badge in the top-right shows **Engine ready** when FFmpeg is found. Next time: activate the venv and run `python app.py`. If a site stops working, update the extractor: `pip install -U yt-dlp`.

## Download modes

| Mode | What you get |
| --- | --- |
| **Video** | The highest resolution available (or the one you choose), original streams, saved as MP4. No re-encoding. |
| **Audio** | MP3 at 128 / 192 / 256 / 320 kbps. |
| **Messenger** | Your v1.2 Messenger Compatible recipe, now its own mode: download, then convert with `libx264` (CRF 23, `veryfast`), even dimensions, `yuv420p`, original frame timing, AAC 128 kbps and `+faststart`. The output is verified with ffprobe (H.264, yuv420p, AAC) and only published if it passes; the source is deleted afterwards. Choose a max resolution (default 1080p, which is much faster than 4K) and an optional size limit (16 / 25 / 50 / 100 MB, fitted with two-pass encoding). Files are named `…_messenger.mp4`. |

The v1.2 API call `{"mode": "video", "quality": "messenger"}` still works. Conversion failures are reported as errors rather than delivering a file that might not play.

## Supported platforms (31)

YouTube, Instagram, TikTok, Facebook, X/Twitter, Reddit, Threads, Snapchat, Pinterest, Bluesky, LinkedIn, Tumblr, Weibo, Douyin, Likee, VK, OK.ru, 9GAG, Imgur, Vimeo, Twitch, Kick, Dailymotion, Bilibili, Rumble, Odysee, BitChute, Streamable, Loom, Medal, SoundCloud. Edit `platforms.py` to add more. yt-dlp decides what is actually downloadable on each site, and some (for example Douyin) sometimes require a login, which OblivionX does not support. Public media only: no logins, DRM bypass or paywall bypass.

To let yt-dlp try *any* public website: `set OBLIVIONX_ALLOW_ANY_SITE=1`. Private and internal addresses (localhost, 10.x, 192.168.x, cloud metadata) stay blocked.

## The site

Dashboard with live platform detection, one-click Paste, preview, three-mode selector and a Download → Convert → Ready tracker. Below it: platform grid, mode explainer, how-it-works, local library (search, save again, analyze again) and FAQ. Crimson is the default accent; the two dots in the header switch to Violet (remembered in your browser). Installable as an app (PWA).

## Settings (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `OBLIVIONX_HOST` | `0.0.0.0` | Use `127.0.0.1` to allow only this PC |
| `OBLIVIONX_PORT` | `5000` | Port |
| `OBLIVIONX_MAX_JOBS` | `2` | Concurrent downloads |
| `OBLIVIONX_FILE_TTL_MINUTES` | `60` | Server-side file lifetime |
| `OBLIVIONX_ALLOW_ANY_SITE` | `0` | `1` = try any public site |

## API

| Method | Path | Body / notes |
| --- | --- | --- |
| GET | `/api/health` | versions, FFmpeg status, platform table |
| POST | `/api/preview` | `{url}` |
| POST | `/api/download` | `{url, mode: "video"\|"audio"\|"messenger", quality: "best"\|"720"…, bitrate, size_cap: "0"\|"16"\|"25"\|"50"\|"100"}` |
| GET | `/api/jobs/<id>` | status (`queued`, `downloading`, `converting`, `complete`, `error`, `cancelled`), progress, stage, details, warning |
| POST | `/api/jobs/<id>/cancel` | cancels a queued, downloading or converting job |
| GET | `/api/jobs/<id>/file` | the finished file |

Resolutions are measured on the short side, so a 1080×1920 Reel counts as 1080p. Errors return `{"error": "...", "code": "private|unavailable|rate|ffmpeg|convert|..."}`.

## Project layout

- `app.py`: Flask routes, job queue, yt-dlp integration
- `platforms.py`: supported sites
- `media_tools.py`: ffprobe/FFmpeg Messenger conversion, verification and size fitting
- `templates/`, `static/`: the site (crimson/violet themes), PWA manifest and icons, service worker
- `tests_smoke.py`: 28 tests (`python -m unittest tests_smoke -v`). Conversion tests use real FFmpeg and skip if it is missing.

## Notes

- Only download media you own or have permission to save, and respect each platform's terms.
- Files and job records are deleted after the TTL; history lives in your browser only.
- Messenger's size and format acceptance can change between app versions; this aims for broad compatibility but cannot guarantee it.
- Anything exposed beyond your own network needs its own authentication and a production server (for example waitress).


## Deploy publicly with Render (Docker)

This repository includes a `Dockerfile` and `render.yaml` for a first public deployment.

1. Push the project to a **private GitHub repository**. Do not commit `.env`, cookies, browser profiles, or personal download files.
2. In Render, choose **New → Blueprint** and connect the GitHub repository. Render reads `render.yaml` and builds the Docker image.
3. Wait for the deploy to finish. The container installs FFmpeg/FFprobe and Python dependencies, including Gunicorn.
4. Open the `onrender.com` URL assigned by Render. Check that the status badge says **Engine ready**, then test preview, ordinary video, Messenger conversion, and file delivery.

The Blueprint selects Render's free web-service plan and the Singapore region as an initial low-cost test configuration. Availability and plan rules can change; check Render's current dashboard before confirming deployment. A free web service may sleep after inactivity, so the first request after sleeping can be slow.

### Important hosting limitations

- This app keeps job state in process memory and downloaded files in the container's local `downloads/` directory. A restart or redeploy loses active jobs and temporary/download files.
- Render's free service uses an ephemeral filesystem. Treat downloads as short-lived and do not rely on server-side history or permanent file storage.
- The service is configured for one concurrent download job to reduce resource pressure. Public traffic, large files, long conversions, and platform throttling may exceed free-tier CPU, memory, bandwidth, or execution limits.
- Start with private testing. Do not advertise it as a high-volume public service until you have monitoring, abuse controls, and a hosting plan sized for actual use.
- Keep `OBLIVIONX_ALLOW_ANY_SITE=0` unless you have a specific reason to enable broader yt-dlp extraction. Only download content you own or have permission to save, and follow platform terms and applicable law.

### Local Docker test

```bash
docker build -t oblivionx .
docker run --rm -p 10000:10000 -e PORT=10000 oblivionx
```

Open `http://localhost:10000`.
