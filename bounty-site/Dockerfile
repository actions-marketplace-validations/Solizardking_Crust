# bounty.crust.trade — live Crust bounty board (backend + frontend).
# Works with either build context:
#   repo root:    docker build -f bounty-site/Dockerfile .
#   bounty-site:  docker build -f Dockerfile .      (Railway root directory = bounty-site)
FROM node:20-alpine

ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=3000

WORKDIR /srv
COPY . /tmp/ctx
RUN set -eu; \
    if [ -f /tmp/ctx/bounty-site/server.mjs ]; then SRC=/tmp/ctx/bounty-site; else SRC=/tmp/ctx; fi; \
    mkdir -p /srv/app /srv/bounties; \
    cp -R "$SRC/server.mjs" "$SRC/claims.mjs" "$SRC/claim-window.mjs" "$SRC/verify-claim.mjs" "$SRC/contributors.mjs" "$SRC/package.json" "$SRC/public" "$SRC/data" /srv/app/; \
    if [ -f /tmp/ctx/bounties/ledger.json ]; then cp /tmp/ctx/bounties/ledger.json /srv/bounties/ledger.json; \
    else cp "$SRC/data/ledger.json" /srv/bounties/ledger.json; fi; \
    rm -rf /tmp/ctx; \
    addgroup -S -g 10001 bounty && adduser -S -u 10001 -G bounty bounty && chown -R bounty:bounty /srv

WORKDIR /srv/app
USER 10001:10001
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||3000)+'/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

CMD ["node", "server.mjs"]
