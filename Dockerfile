# OBLIVIONX Media Terminal — production container
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl unzip git \
       build-essential python3 pkg-config libcairo2-dev libpango1.0-dev libjpeg-dev libgif-dev librsvg2-dev \
       libcairo2 libpango-1.0-0 libjpeg62-turbo libgif7 librsvg2-2 \
    && rm -rf /var/lib/apt/lists/*

# Deno is yt-dlp's JavaScript runtime; Node.js runs the BgUtils provider server.
RUN DENO_INSTALL=/usr/local sh -c 'curl -fsSL https://deno.land/install.sh | sh' \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get update \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Build the matching BgUtils PO-token HTTP provider using its documented Node setup.
# Pin its listener to loopback because this provider release has no --host option.
RUN git clone --depth 1 --branch 1.3.1 https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git /opt/bgutil-ytdlp-pot-provider \
    && cd /opt/bgutil-ytdlp-pot-provider/server \
    && sed -i 's/host: "::"/host: "127.0.0.1"/; s/host: "0.0.0.0"/host: "127.0.0.1"/' src/main.ts \
    && npm ci --no-audit --no-fund \
    && npx tsc \
    && npm prune --omit=dev --no-audit --no-fund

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
