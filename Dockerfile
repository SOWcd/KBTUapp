# syntax=docker/dockerfile:1
# KBTU App: one image — the built web app plus the Python server that serves it, the API and the bot
# (server/kbtu/app.py). Coolify builds it from the repository root.

# 1. the frontend
FROM node:26-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS web
WORKDIR /web
COPY web/package.json web/package-lock.json web/.npmrc ./
# the npm cache lives on the builder, not in a layer: a lockfile change re-downloads only what changed
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund --prefer-offline
COPY web/ ./
# The lazy map bundles the exact route graph served by the backend.
COPY server/kbtu/map_graph_kbtu.json /server/kbtu/map_graph_kbtu.json
# Public build settings only; the server reads BOT_USERNAME and DOMAIN separately at runtime.
ARG BRAND
ARG VITE_BOT_USERNAME
ARG VITE_PUBLIC_BASE_URL
# npm run build: vite, then the check that no bundle uses regex lookbehind (Safari < 16.4 fails at start on it)
RUN npm run build

# 2. the server
FROM python:3.14-slim@sha256:38252129834048ebaf378a26f982717f92dc6328708291e8638eb3d9c5940e58
# curl isn't for the app but for Coolify's healthcheck: the slim image has no curl or wget, and without one
# the container reads as unhealthy and the deploy rolls back. Tesseract reads Kaspi receipts (server/kbtu/receipt.py):
# Debian's rus and kaz models are the "fast" ones the reading was tested with (Oct 11). ffmpeg compresses event videos
# (server/kbtu/video.py; Debian's build has x264 and zimg for the HDR tone mapping). age encrypts the off-site backups
# (server/kbtu/offsite.py). DejaVu draws the names on certificates (server/kbtu/logic/certs.py: Cyrillic and Kazakh)
# Keep apt downloads on the builder and restore Debian's cleanup hooks for the runtime image.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    set -e; \
    docker_clean=/etc/apt/apt.conf.d/docker-clean; \
    if [ -f "$docker_clean" ]; then mv "$docker_clean" /tmp/docker-clean; fi; \
    apt-get update; \
    apt-get install -y --no-install-recommends -o APT::Keep-Downloaded-Packages=true \
        curl tesseract-ocr tesseract-ocr-rus tesseract-ocr-kaz ffmpeg age fonts-dejavu-core; \
    if [ -f /tmp/docker-clean ]; then mv /tmp/docker-clean "$docker_clean"; fi
WORKDIR /app/server
# Install Python dependencies before waiting for the frontend stage.
COPY server/requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip pip install --require-hashes -r requirements.txt
# yt-dlp uses Node to resolve YouTube's player challenges.
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY server/kbtu ./kbtu
COPY --from=web /web/dist /app/web/dist
# the map's room list: the assistant gives a room's floor only from it (logic/assistant_campus.py MAP_ROOMS)
COPY web/src/assets/map/uniq-rooms.json /app/web/src/assets/map/uniq-rooms.json
# the rooms never called free (logic/assistant_campus.py OFFICES)
COPY web/src/assets/map/office-rooms.json /app/web/src/assets/map/office-rooms.json
# the academic calendar: the assistant's current week and exam dates (logic/assistant_campus.py ACADEMIC)
COPY web/src/lib/academic.json /app/web/src/lib/academic.json

# the database is the only state; it must survive image updates (kbtu/offsite.py backs it up)
VOLUME /var/lib/kbtu
# DB_MUST_EXIST: refuse to start on a missing database (config.py); SQLite's temp files (big sorts) stay next to the
# data instead of the container's /tmp on the plain disk
ENV DB_PATH=/var/lib/kbtu/kbtu.db DB_MUST_EXIST=1 SQLITE_TMPDIR=/var/lib/kbtu WEB_DIST=/app/web/dist PYTHONUNBUFFERED=1
# the student forum open to every student (owner, Oct 30); the one policy covers it, no new consent.
# BOARD set on the server (Coolify) wins: BOARD=staff to try a change, BOARD=0 to close it
ENV BOARD=1
EXPOSE 8080
# --start-period: nothing listens until create() has run db.init, and a start that migrates first copies the whole
# database (VACUUM INTO) and then runs the migrations. Was: no grace, so three failed looks (~90 s) read as unhealthy
# and the deploy could be rolled back mid-start; now failures in the first 2 min don't count, the first "ok" is healthy
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s CMD curl -fs http://127.0.0.1:8080/healthz || exit 1
# secrets come from the environment (Coolify): BOT_TOKEN, TOKEN_KEY, ADMIN_TG_IDS, DOMAIN
# workers: WEB_CONCURRENCY if the host sets it, else one per core, the whole server (owner: use it to the max; the app is
# multi-worker safe; one was the bottleneck at 300 people opening at once). exec keeps uvicorn PID 1 for the stop signal.
# X-Forwarded-* only from a private peer (the tunnel and the proxy on the server's own networks), never '*': a request
# straight to the port must not pick its own address (Aldiyar's report; app.py _visitor_ip)
# kbtu.releases: this build's scripts beside the last ones', for the container it replaces; without them it still starts
CMD ["sh", "-c", "python -m kbtu.releases \"$DB_PATH\" \"$WEB_DIST\"; export WEB_CONCURRENCY=${WEB_CONCURRENCY:-$(nproc)}; exec uvicorn kbtu.app:create --factory --host 0.0.0.0 --port 8080 --proxy-headers --forwarded-allow-ips '127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7' --no-access-log"]
