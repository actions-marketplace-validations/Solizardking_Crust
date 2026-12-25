"""Best-effort bounded telemetry for the landing MCP. No bodies or user identifiers."""
import os
import queue
import threading
import time
from studio.axiom_stream import MCP_METHODS, mcp_event, send

_QUEUE = queue.Queue(maxsize=128)
_LOCK = threading.Lock()
_STARTED = False
_LAST_WINDOW = 0
_COUNT = 0

def _worker():
    while True:
        batch = [_QUEUE.get()]
        while len(batch) < 32:
            try:
                batch.append(_QUEUE.get_nowait())
            except queue.Empty:
                break
        try:
            send(batch)
        except (ValueError, RuntimeError):
            pass
        time.sleep(1)

def record(method, elapsed_ms, failed):
    global _STARTED, _LAST_WINDOW, _COUNT
    if os.environ.get("CRUST_AXIOM_ENABLED") != "1":
        return
    method = method if isinstance(method, str) and method in MCP_METHODS else "other"
    try:
        event = mcp_event(method, round(elapsed_ms, 2), "error" if failed else "ok")
        with _LOCK:
            window = int(time.monotonic() // 60)
            if window != _LAST_WINDOW:
                _LAST_WINDOW, _COUNT = window, 0
            if _COUNT >= 60:
                return
            _COUNT += 1
            if not _STARTED:
                threading.Thread(target=_worker, daemon=True, name="crust-axiom").start()
                _STARTED = True
        _QUEUE.put_nowait(event)
    except (ValueError, queue.Full, RuntimeError):
        pass
