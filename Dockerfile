# OBLIVIONX Media Terminal — production container
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl unzip git \
    && rm -rf /var/lib/apt/lists/*

# yt-dlp needs a JavaScript runtime and EJS scripts for current YouTube extraction.
RUN DENO_INSTALL=/usr/local sh -c 'curl -fsSL https://deno.land/install.sh | sh'


# Build the matching BgUtils PO-token HTTP provider (loopback-only at runtime).
RUN git clone --depth 1 --branch 1.3.1 https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil-ytdlp-pot-provider \
    && cd /opt/bgutil-ytdlp-pot-provider/server \
    && deno install --allow-scripts=npm:canvas --frozen

WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/downloads \
    && chown -R appuser:appuser /app

COPY --chown=appuser:appuser . .

USER appuser

EXPOSE 10000

# Render supplies PORT. One worker keeps in-memory job state consistent;
# threaded requests allow status polling while download workers run.
COPY --chown=appuser:appuser --chmod=755 start.sh /app/start.sh
CMD ["/app/start.sh"]
