FROM node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS node

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY --from=node /usr/local /usr/local
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    bubblewrap \
    ffmpeg \
    tini \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgbm1 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libx11-6 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/datareel
COPY apps/renderer/package.json apps/renderer/package-lock.json ./apps/renderer/
WORKDIR /opt/datareel/apps/renderer
RUN npm ci && ./node_modules/.bin/remotion browser ensure
COPY apps/renderer/src ./src
COPY apps/renderer/examples ./examples
COPY apps/renderer/remotion.config.ts apps/renderer/tsconfig.json ./
WORKDIR /opt/datareel
COPY pyproject.toml README.md requirements-ci.txt ./
COPY src ./src
RUN pip install -c requirements-ci.txt hatchling \
    && pip install --no-build-isolation -c requirements-ci.txt .

RUN useradd --create-home --uid 10001 datareel \
    && install -d -o datareel -g datareel /data
USER datareel
ENTRYPOINT ["/usr/bin/tini", "--"]

CMD ["python", "-m", "datareel.api.worker"]
