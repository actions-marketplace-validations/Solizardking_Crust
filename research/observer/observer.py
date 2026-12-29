"""Follow finalized Solana devnet blocks, check what can be checked from them, and keep a record.

    python -m research.observer.observer --data FOLDER

OBSERVER_RPC_URL may hold the address of another devnet server. It is treated as a secret.

It only reads. It holds no key, signs nothing, sends no transaction and does not vote. It is not a
validator: it trusts one RPC server for which blocks are final and what each transaction did.
"""
import argparse
import base64
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import signal
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .wire import Unreadable, parse

DEVNET = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"
MAINNET = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"
METHODS = frozenset({"getGenesisHash", "getSlot", "getBlocksWithLimit", "getBlock"})
MAX_AGE = 150           # blocks for which a blockhash may be used
RECENT = 2 * MAX_AGE    # blocks whose signatures are kept to notice a repeated one
KEEP = 500_000          # block rows kept, about 33 hours at devnet's current speed
BEHIND = 5_000          # further behind than this, about 20 minutes, it continues at the tip and counts a gap
PUBLIC = "https://api.devnet.solana.com"
TATUM_DEVNET_RPC = "https://solana-devnet.gateway.tatum.io"
RATE = 4                # most getBlock requests per second. A refusal lowers the rate for a while
QUIET = 15              # seconds without a new block before the page says that it waits
STALE = 120             # seconds without a new block before the status is unhealthy
NEAR = 150              # more slots behind than this, and the page says so
SITE = Path(__file__).resolve().parents[2] / "site"
ASSETS = {"/observer.css": (Path(__file__).with_name("observer.css"), "text/css"), "/tokens.css": (SITE / "tokens.css", "text/css"),
          "/fonts/inter.woff2": (SITE / "fonts/inter.woff2", "font/woff2"),
          "/fonts/jetbrains-mono.woff2": (SITE / "fonts/jetbrains-mono.woff2", "font/woff2"),
          "/brand/crust-logo.svg": (SITE / "brand/crust-logo.svg", "image/svg+xml"),
          "/brand/favicon.svg": (SITE / "brand/favicon.svg", "image/svg+xml")}
log = logging.getLogger("observer")
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


class Refused(Exception):
    """The server or the stored data is not what the observer is allowed to follow."""


class Broken(Exception):
    """A block that does not fit after the last one. It is asked for again and never skipped."""


def unbase58(text):
    n = 0
    for c in text:
        n = n * 58 + ALPHABET.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    raw = bytes(len(text) - len(text.lstrip("1"))) + raw
    if len(raw) != 32:
        raise ValueError(f"not a 32-byte value: {text}")
    return raw


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not forward provider credentials to redirected endpoints."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Rpc:
    """The few read methods the observer needs, at a limited rate."""

    def __init__(self, url, rate=RATE, tatum_key=None):
        where = urllib.parse.urlsplit(url)
        if tatum_key and url != TATUM_DEVNET_RPC:
            raise Refused("Tatum credential requires the official devnet endpoint")
        self.tatum_key = tatum_key
        self.opener = urllib.request.build_opener(NoRedirect()) if tatum_key else None
        self.local = where.hostname in ("127.0.0.1", "localhost", "::1")
        if where.scheme != "https" and not self.local:
            raise Refused("the RPC address must use https")
        # Another server's address can contain an access key, so it is never shown or logged.
        self.url, self.name = url, where.hostname if url == PUBLIC else "a server set by the operator"
        self.most = self.rate = rate
        self.lock, self.next, self.pause = threading.Lock(), {}, 0.0

    def _wait(self, method):
        """Each method has its own rate. A short pause between two rounds is made up."""
        with self.lock:
            now = time.monotonic()
            at = max(self.next.get(method, now), now - 0.3, self.pause)
            self.next[method] = at + 1 / self.rate
        if at > now:
            time.sleep(at - now)

    def __call__(self, method, *params):
        if method not in METHODS:
            raise ValueError(f"{method} is not allowed")
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        for attempt in range(6):
            self._wait(method)
            try:
                headers = {"Content-Type": "application/json", "User-Agent": "crust-observer"}
                if self.tatum_key:
                    headers["x-api-key"] = self.tatum_key
                request = urllib.request.Request(self.url, body, headers)
                open_request = self.opener.open if self.opener else urllib.request.urlopen
                with open_request(request, timeout=20) as reply:
                    answer = json.load(reply)
                if "error" not in answer:
                    with self.lock:
                        self.rate = min(self.rate * 1.0005, self.most)
                    return answer["result"]
                problem, wait = (f"{method}: provider RPC error" if self.tatum_key else f"{method}: {answer['error']}"), 1
            except urllib.error.HTTPError as e:
                after = e.headers.get("Retry-After", "")
                problem, wait = f"{method}: HTTP {e.code}", min(int(after), 60) if after.isdigit() else 2 ** attempt
                e.close()
                if e.code == 429:           # nobody asks again before the server's time is over
                    with self.lock:
                        if self.pause < time.monotonic():       # one refusal, not every request under way
                            self.rate = max(self.rate * 0.93, self.most / 4)
                        self.pause = max(self.pause, time.monotonic() + wait)
                        log.info("%s was refused; waiting %d s, then %.2f a second", method, wait, self.rate)
            except (OSError, ValueError) as e:      # includes a cut or malformed answer
                problem, wait = f"{method}: {type(e).__name__}", 2 ** attempt
            if attempt < 5:
                time.sleep(wait)
        raise OSError(problem)

    def block(self, slot):
        got = self("getBlock", slot, {"encoding": "base64", "transactionDetails": "full", "rewards": False,
                                      "commitment": "finalized", "maxSupportedTransactionVersion": 1})
        if got is None:
            raise OSError(f"block {slot} is not available")
        return got


def ed25519(key, message, signature):
    from solders.pubkey import Pubkey
    from solders.signature import Signature
    return Signature.from_bytes(signature).verify(Pubkey(key), message)


def check(block, recent, known):
    """Check one block's transactions. ``recent`` holds the last blockhashes, or None if too few are known.

    Returns counters, the first signature of each transaction, and what is wrong in words.
    """
    seen, first, problems = Counter(), [], []
    for n, row in enumerate(block["transactions"]):
        def wrong(what):
            problems.append(f"transaction {n}: {what}")
        seen["transactions"] += 1
        meta = row["meta"]
        seen["failed_transactions"] += meta["err"] is not None
        try:
            tx = parse(base64.b64decode(row["transaction"][0], validate=True))
        except (Unreadable, ValueError) as e:
            seen["unreadable"] += 1
            wrong(f"cannot be read: {e}")
            continue
        seen[f"version_{tx.version}"] += 1
        for key, signature in zip(tx.signers, tx.signatures, strict=True):
            ok = ed25519(key, tx.message, signature)
            seen["signatures_valid" if ok else "signatures_invalid"] += 1
            if not ok:
                wrong("a signature is not valid")
        if tx.signatures[0] in known or tx.signatures[0] in first:
            seen["repeated"] += 1
            wrong("was already in a recent block")
        first.append(tx.signatures[0])
        if tx.nonce:
            seen["durable_nonces"] += 1
        elif recent is None:
            seen["blockhash_not_checked"] += 1
        elif tx.blockhash in recent:
            seen["blockhash_recent"] += 1
        else:
            seen["blockhash_old"] += 1
            wrong("its blockhash is not recent")
        if sum(meta["preBalances"]) - sum(meta["postBalances"]) == meta["fee"]:
            seen["balances_add_up"] += 1
        else:
            seen["balances_wrong"] += 1
            wrong("its balances and fee do not add up")
    return seen, first, problems


class Ledger:
    """What was observed. Every block is stored in one database transaction."""

    def __init__(self, folder, genesis):
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(Path(folder) / "observer.db", isolation_level=None)
        self.db.executescript("""
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS meta (one INTEGER PRIMARY KEY CHECK (one = 1), genesis TEXT NOT NULL, since INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS blocks (slot INTEGER PRIMARY KEY, parent INTEGER NOT NULL, height INTEGER NOT NULL,
                time INTEGER, hash TEXT NOT NULL, segment INTEGER NOT NULL, transactions INTEGER NOT NULL, content TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS signatures (slot INTEGER NOT NULL, signature BLOB NOT NULL);
            CREATE INDEX IF NOT EXISTS signature_slots ON signatures (slot);
            CREATE TABLE IF NOT EXISTS totals (name TEXT PRIMARY KEY, value INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS problems (slot INTEGER NOT NULL, what TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS unresolved (slot INTEGER PRIMARY KEY);
        """)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES (1, ?, ?)", (genesis, int(time.time())))
        stored, self.since = self.db.execute("SELECT genesis, since FROM meta").fetchone()
        if stored != genesis:
            self.close()
            raise Refused(f"this folder holds another chain, {stored}")
        self.last = self.db.execute("SELECT slot, height, hash, segment, time FROM blocks ORDER BY slot DESC LIMIT 1").fetchone()
        segment = self.last[3] if self.last else 1
        self.hashes = deque((unbase58(h) for h, in reversed(self.db.execute(
            "SELECT hash FROM blocks WHERE segment = ? ORDER BY slot DESC LIMIT ?", (segment, MAX_AGE + 1)).fetchall())), MAX_AGE + 1)
        self.known = {s for s, in self.db.execute("SELECT signature FROM signatures")}

    def close(self):
        self.db.close()

    def unresolved(self):
        """Whether the next block was refused because it did not fit. Kept until a block fits."""
        return self.db.execute("SELECT 1 FROM unresolved").fetchone() is not None

    def _broken(self, slot, why):
        self.db.execute("INSERT OR IGNORE INTO unresolved VALUES (?)", (slot,))
        return Broken(f"block {slot} {why}")

    def add(self, slot, block, new_segment=False):
        height, parent = block["blockHeight"], block["parentSlot"]
        blockhash = unbase58(block["blockhash"])        # checked before anything is stored
        if type(height) is not int or type(parent) is not int:
            raise ValueError(f"block {slot} has a malformed height or parent")
        segment = self.last[3] if self.last else 1
        if self.last and new_segment:
            segment += 1
        elif self.last and (parent, block["previousBlockhash"], height) != (self.last[0], self.last[2], self.last[1] + 1):
            raise self._broken(slot, f"does not follow block {self.last[0]}")
        if not parent < slot:
            raise self._broken(slot, f"has parent {parent}")
        # Known hashes reach back 150 blocks only after that many blocks in a row.
        recent = set(self.hashes) if len(self.hashes) == MAX_AGE + 1 and not new_segment else None
        seen, first, problems = check(block, recent, self.known)
        seen["blocks"] += 1
        content = hashlib.sha256(b"".join(hashlib.sha256(row["transaction"][0].encode()).digest() for row in block["transactions"])).hexdigest()
        old = self.db.execute("SELECT slot FROM blocks ORDER BY slot DESC LIMIT 1 OFFSET ?", (RECENT - 1,)).fetchone()
        gone = {s for s, in self.db.execute("SELECT signature FROM signatures WHERE slot <= ?", old)} if old else set()
        row = (slot, parent, height, block["blockTime"], block["blockhash"], segment, len(block["transactions"]), content)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT INTO blocks VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)
            self.db.executemany("INSERT INTO signatures VALUES (?, ?)", ((slot, s) for s in first))
            self.db.executemany("INSERT INTO problems VALUES (?, ?)", ((slot, p) for p in problems))
            self.db.executemany("INSERT INTO totals VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = value + excluded.value", seen.items())
            if old:
                self.db.execute("DELETE FROM signatures WHERE slot <= ?", old)
            self.db.execute("DELETE FROM blocks WHERE slot <= (SELECT slot FROM blocks ORDER BY slot DESC LIMIT 1 OFFSET ?)", (KEEP,))
            self.db.execute("DELETE FROM unresolved")
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise
        self.last = (slot, height, block["blockhash"], segment, block["blockTime"])
        if new_segment:
            self.hashes.clear()
        self.hashes.append(blockhash)
        self.known = (self.known - gone) | set(first)
        for p in problems:
            log.warning("block %d: %s", slot, p)
        return problems

    def summary(self):
        totals = dict(self.db.execute("SELECT name, value FROM totals ORDER BY name"))
        return {"observing_since": self.since, "totals": totals, "gaps": self.last[3] - 1 if self.last else 0,
                "problems": self.db.execute("SELECT count(*) FROM problems").fetchone()[0],
                "latest_problems": [{"slot": s, "what": w} for s, w in self.db.execute("SELECT slot, what FROM problems ORDER BY rowid DESC LIMIT 10")]}


class StartupUnavailable(OSError):
    """Temporary RPC unavailability during startup."""


class Observer:
    def __init__(self, rpc, folder):
        self.rpc = rpc
        try:
            genesis = rpc("getGenesisHash")
        except OSError as exc:
            raise StartupUnavailable("RPC initialization unavailable") from exc
        if genesis == MAINNET:
            raise Refused("this observer does not follow mainnet")
        if genesis != DEVNET and not rpc.local:
            raise Refused(f"not devnet: {genesis}")
        self.cluster = "devnet" if genesis == DEVNET else "a local test chain"
        self.ledger = Ledger(folder, genesis)
        self.stop, self.error, self.stored_at, self.tip = threading.Event(), None, 0.0, None
        self.status = self._status()

    def step(self, pool):
        """Fetch and store the next blocks. Returns how many."""
        last = self.ledger.last
        self.tip = self.rpc("getSlot", {"commitment": "finalized"})
        # Only a lag may be skipped, never a block that did not fit.
        jump = last is None or (self.tip - last[0] > BEHIND and not self.ledger.unresolved())
        start = self.tip - 1 if jump else last[0] + 1
        if start > self.tip:
            return 0
        slots = self.rpc("getBlocksWithLimit", start, 25, {"commitment": "finalized"})
        stored = 0
        for slot, block in zip(slots, pool.map(self.rpc.block, slots)):
            if self.stop.is_set():
                break
            self.ledger.add(slot, block, new_segment=jump and stored == 0)
            stored, self.stored_at, self.error = stored + 1, time.time(), None
            self.status = self._status()
        return stored

    def run(self):
        delay = 1
        with ThreadPoolExecutor(3) as pool:
            while not self.stop.is_set():
                try:
                    if not self.step(pool):
                        self.stop.wait(1)
                    delay = 1
                except (OSError, Broken, KeyError, TypeError, ValueError) as e:
                    # Nothing was stored for this block, so the next round asks for it again.
                    self.error = str(e) or type(e).__name__
                    log.warning("%s; trying again in %d s", self.error, delay)
                    self.status = self._status()
                    self.stop.wait(delay)
                    delay = min(2 * delay, 60)
        self.ledger.close()

    def _status(self):
        last = self.ledger.last
        return {"schema": "crust/observer-status/v1", "cluster": self.cluster, "server": self.rpc.name,
                "slot": last and last[0], "height": last and last[1], "blockhash": last and last[2], "block_time": last and last[4],
                "slots_behind": last and self.tip and max(self.tip - last[0], 0), "last_error": self.error, **self.ledger.summary(),
                "not_checked": ["which blocks are final", "proof of history", "leader and vote signatures", "what transactions did"],
                "scope": "Read-only observer. Not a validator: it does not vote, and it trusts one RPC server."}

    def health(self):
        since = time.time() - self.stored_at
        return {"healthy": since < STALE, "seconds_since_block": round(since) if self.stored_at else None, **self.status}



class StartupStatus:
    """Keep serving a truthful status while an unavailable RPC recovers."""

    def __init__(self, rpc):
        self.rpc = rpc
        self.stop = threading.Event()
        self.observer = None
        self.status = self.waiting_status("waiting for RPC initialization")

    def waiting_status(self, message):
        return {"schema": "crust/observer-status/v1", "cluster": "unconfirmed", "server": self.rpc.name,
                "slot": None, "height": None, "blockhash": None, "block_time": None, "slots_behind": None,
                "last_error": message, "observing_since": None, "totals": {}, "gaps": 0, "problems": 0,
                "latest_problems": [], "not_checked": ["RPC identity and chain data not yet established"],
                "scope": "Read-only observer. Not a validator; startup waiting.",
                "healthy": False, "seconds_since_block": None}

    def health(self):
        observer = self.observer
        return observer.health() if observer is not None else self.status.copy()

    def initialize(self, folder):
        delay = 15
        while not self.stop.is_set():
            try:
                observer = Observer(self.rpc, folder)
            except StartupUnavailable:
                # Do not log credentials or mark unavailable chain observations healthy.
                self.status = self.waiting_status("RPC unavailable; waiting")
                log.warning("observer initialization unavailable; retrying in %d s", delay)
                self.stop.wait(delay)
                delay = min(delay * 2, 120)
            else:
                observer.stop = self.stop
                self.observer = observer
                return observer
        return None


def page(status):
    totals, behind = status["totals"], status["slots_behind"]
    state = "not following" if not status["healthy"] else "waiting" if status["seconds_since_block"] > QUIET else "behind" if behind is None or behind > NEAR else "following"

    def cards(*items):
        return "<dl>" + "".join(
            f"<div><dt>{name}</dt><dd{' class=bad' if bad and value else ''}>{'-' if value is None else format(value, ',')}</dd></div>"
            for name, value, bad in items) + "</dl>"
    count = totals.get
    bad = "".join(f"<li>Slot {p['slot']}: {html.escape(p['what'])}</li>" for p in status["latest_problems"])
    error = f'<p class="fine">Last error: {html.escape(status["last_error"])}</p>' if status["last_error"] else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><meta name="theme-color" content="#000000"><meta http-equiv="refresh" content="10">
<title>Crust observer</title><link rel="icon" href="/brand/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/tokens.css"><link rel="stylesheet" href="/observer.css"></head><body>
<header><a href="https://crust.trade/"><img src="/brand/crust-logo.svg" alt="Crust" width="119" height="22"></a><a href="/status.json">Status as JSON</a></header>
<main><div class="top"><p class="pill" data-state="{state}"><i aria-hidden="true"></i>{state}</p>
<h1>Watching <span>{html.escape(status['cluster'])}</span></h1>
<p class="lede">Reads Solana blocks and checks what their own data allows. It holds no key, sends nothing and does not vote.</p></div>
<section><h2>Where it is</h2>{cards(("Slot", status["slot"], 0), ("Block height", status["height"], 0), ("Slots behind", behind, 0), ("Seconds since a block", status["seconds_since_block"], 0), ("Gaps", status["gaps"], 0), ("Problems", status["problems"], 1))}
<p class="hash">Last block {html.escape(status["blockhash"] or "-")}</p>{error}{"<ul class=fine>" + bad + "</ul>" if bad else ""}</section>
<section><h2>Checked so far</h2>{cards(("Blocks linked", count("blocks", 0), 0), ("Transactions", count("transactions", 0), 0), ("Signatures valid", count("signatures_valid", 0), 0), ("Signatures invalid", count("signatures_invalid", 0), 1), ("Blockhash recent", count("blockhash_recent", 0), 0), ("Blockhash not checked", count("blockhash_not_checked", 0), 0), ("Lamports add up", count("balances_add_up", 0), 0))}
<p class="fine scope">{html.escape(status["scope"])} Not checked: {html.escape(", ".join(status["not_checked"]))}.</p>
<p class="fine">Server: {html.escape(status["server"])}</p></section></main>
<footer><p>© 2026 Solana Clawd. This site, Crust and the Crust logo are not licensed for reuse. Crust is independent of the Solana Foundation and Solana Labs.</p></footer></body></html>"""


def serve(observer, bind, port):
    files = {path: (kind, source.read_bytes()) for path, (source, kind) in ASSETS.items()}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status = observer.health()
            if self.path == "/":
                kind, body, code = "text/html; charset=utf-8", page(status), 200
            elif self.path == "/status.json":
                kind, body, code = "application/json", json.dumps(status, indent=2), 200
            elif self.path == "/live":
                kind, body, code = "text/plain", "ok", 200
            elif self.path == "/health":
                kind, body, code = "text/plain", "ok" if status["healthy"] else "stale", 200 if status["healthy"] else 503
            else:
                kind, body, code = "text/plain", "not found", 404
            if self.path in files:
                kind, body, code = *files[self.path], 200
            body = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            for name, value in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "max-age=3600" if self.path in files else "no-store",
                                "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'self'; font-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}.items():
                self.send_header(name, str(value))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass            # visitors are not recorded
        timeout = 10
    server = ThreadingHTTPServer((bind, port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True, type=Path, help="folder for the record; use the same one to continue")
    parser.add_argument("--rate", type=float, default=RATE, help="getBlock requests per second (default %(default)s)")
    parser.add_argument("--bind", default="127.0.0.1", help="address of the status page; 0.0.0.0 makes it public")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8080)))
    parser.add_argument("--seconds", type=float, help="stop after this time")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    provider_key = os.environ.get("OBSERVER_TATUM_API_KEY")
    url = TATUM_DEVNET_RPC if provider_key else os.environ.get("OBSERVER_RPC_URL", PUBLIC)
    startup = StartupStatus(Rpc(url, args.rate, tatum_key=provider_key))
    server = serve(startup, args.bind, args.port)
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: startup.stop.set())
    if args.seconds:
        threading.Timer(args.seconds, startup.stop.set).start()
    try:
        observer = startup.initialize(args.data)
        if observer is not None:
            log.info("following %s; status on http://%s:%d/", observer.cluster, args.bind, args.port)
            observer.run()
            print(json.dumps(observer.status, indent=2))
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
