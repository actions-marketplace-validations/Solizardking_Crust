#!/usr/bin/env python3
"""Crust Net P0 deterministic local fixture service (test-only).

Binds ONLY to 127.0.0.1 on an ephemeral port, serves TLS 1.3 only, HTTP/1.1
only, and a fixed set of ordinary fixture responses. Prints one JSON line with
the chosen port, then serves until stdin closes or SIGTERM.
"""
import hashlib
import json
import socket
import ssl
import sys
import threading
import time

MAX_BODY = 4096
SLOW_SECONDS = 2.0

FIXTURES = {
    "/health": (200, b"crust-net p0 ok\n", "text/plain"),
    "/empty": (200, b"", "application/octet-stream"),
    "/small.json": (200, b'{"fixture":"crust-net-p0","ok":true,"n":3}\n', "application/json"),
    "/max.bin": (200, bytes((i * 31 + 7) % 256 for i in range(MAX_BODY)), "application/octet-stream"),
    "/over.bin": (200, bytes((i * 17 + 3) % 256 for i in range(MAX_BODY + 1)), "application/octet-stream"),
    "/slow": (200, b"slow fixture\n", "text/plain"),
}


def response(path):
    if path not in FIXTURES:
        body = b"not found\n"
        return (b"HTTP/1.1 404 Not Found\r\nContent-Type: text/plain\r\nContent-Length: %d\r\n"
                b"Connection: close\r\n\r\n" % len(body)) + body
    status, body, ctype = FIXTURES[path]
    head = ("HTTP/1.1 %d OK\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n"
            % (status, ctype, len(body))).encode()
    return head + body


def handle(conn, ctx):
    try:
        tls = ctx.wrap_socket(conn, server_side=True)
    except (ssl.SSLError, OSError):
        conn.close()
        return
    try:
        tls.settimeout(10)
        data = b""
        while b"\r\n\r\n" not in data and len(data) < 16384:
            chunk = tls.recv(4096)
            if not chunk:
                break
            data += chunk
        line = data.split(b"\r\n", 1)[0].decode("latin-1")
        parts = line.split(" ")
        path = parts[1] if len(parts) == 3 and parts[0] == "GET" and parts[2] == "HTTP/1.1" else ""
        if path == "/slow":
            time.sleep(SLOW_SECONDS)
        tls.sendall(response(path))
    except (ssl.SSLError, OSError):
        pass
    finally:
        try:
            tls.close()
        except OSError:
            pass


def main():
    cert, key = sys.argv[1], sys.argv[2]
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.set_alpn_protocols(["http/1.1"])
    ctx.load_cert_chain(cert, key)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(64)
    print(json.dumps({"port": srv.getsockname()[1],
                      "fixtures": {p: {"status": v[0], "bytes": len(v[1]),
                                       "sha256": hashlib.sha256(v[1]).hexdigest()}
                                   for p, v in FIXTURES.items()}}), flush=True)
    while True:
        conn, addr = srv.accept()
        if addr[0] != "127.0.0.1":
            conn.close()
            continue
        threading.Thread(target=handle, args=(conn, ctx), daemon=True).start()


if __name__ == "__main__":
    main()
