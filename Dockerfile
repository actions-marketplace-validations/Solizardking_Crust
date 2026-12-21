FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CRUST_STUDIO_PUBLIC=1 \
    CRUST_STUDIO_HOST=0.0.0.0 \
    CRUST_E2B_TEMPLATE=crust-studio \
    PORT=8040

WORKDIR /app

# Install curl, git, bzip2, ca-certificates, and Node.js 22 (for LiteSVM replay) + Agave Solana CLI
RUN apt-get update && apt-get install -y --no-install-recommends \
      bzip2 ca-certificates curl git jq gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && curl -sSfL https://release.anza.xyz/v2.2.14/solana-release-x86_64-unknown-linux-gnu.tar.bz2 -o /tmp/solana.tar.bz2 \
    && mkdir -p /opt/solana \
    && tar -xjf /tmp/solana.tar.bz2 --strip-components=1 -C /opt/solana \
    && ln -sf /opt/solana/bin/solana /usr/local/bin/solana \
    && ln -sf /opt/solana/bin/solana-keygen /usr/local/bin/solana-keygen \
    && rm -rf /tmp/solana.tar.bz2 /var/lib/apt/lists/*

COPY e2b_runtime/requirements.txt /app/e2b_runtime/requirements.txt
RUN python3 -m pip install --no-cache-dir -r /app/e2b_runtime/requirements.txt

COPY . /app
RUN chmod +x /app/crust && ln -sf /app/crust /usr/local/bin/crust

EXPOSE 8040

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -fsS http://127.0.0.1:${PORT}/api/health || exit 1

CMD ["sh", "-c", "python3 -m studio --host 0.0.0.0 --port ${PORT:-8040} --public"]
