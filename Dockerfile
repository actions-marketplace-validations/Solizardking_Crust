# Crust Studio, hosted. Every download is pinned: the base image by digest, the Solana
# tools by SHA-256 and the Python packages by hash. It runs as an unprivileged user.
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS tools

COPY scripts/fetch_solana.py /tmp/fetch_solana.py
RUN python3 /tmp/fetch_solana.py /opt/solana
COPY e2b_runtime/requirements.lock /tmp/requirements.lock
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.lock

FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CRUST_STUDIO_PUBLIC=1 \
    CRUST_STUDIO_HOST=0.0.0.0 \
    CRUST_E2B_TEMPLATE=crust-studio \
    PORT=8040

RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin crust
COPY --from=tools /opt/solana/solana /opt/solana/solana-keygen /usr/local/bin/
COPY --from=tools /opt/venv /opt/venv

# The app belongs to root, so the server cannot change its own code.
WORKDIR /app
COPY . /app
RUN chmod 755 /app/crust && ln -s /app/crust /usr/local/bin/crust

USER 10001:10001
EXPOSE 8040

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python3", "-c", "import os, urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.environ['PORT']}/api/health\", timeout=4)"]

CMD ["sh", "-c", "exec python3 -m studio --host 0.0.0.0 --port \"${PORT:-8040}\" --public"]
