# The read-only devnet observer. Build it from the repository root:
#   docker build -f research/observer/Dockerfile -t crust-observer .
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
COPY research/observer/requirements.lock /tmp/requirements.lock
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.lock \
    && useradd --system --uid 10001 --shell /usr/sbin/nologin crust \
    && install -d -o crust /data

# The code belongs to root, so the observer cannot change it. It writes only to /data.
WORKDIR /app
COPY research/observer/observer.py research/observer/wire.py research/observer/observer.css /app/research/observer/
COPY site/tokens.css /app/site/
COPY site/fonts /app/site/fonts
COPY site/brand/crust-logo.svg site/brand/favicon.svg /app/site/brand/
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python3", "-c", "import os, urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.environ['PORT']}/health\", timeout=4)"]
CMD ["python3", "-m", "research.observer.observer", "--data", "/data", "--bind", "0.0.0.0"]
