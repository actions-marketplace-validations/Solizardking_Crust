"""Trigger.dev REST API integration for durable background Crust E2B & Solana jobs."""
from __future__ import annotations

import json
import os
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen

TRIGGER_API_BASE = os.environ.get("TRIGGER_API_URL", "https://api.trigger.dev").rstrip("/")


def trigger_status() -> dict:
    key = os.environ.get("TRIGGER_API_KEY", "").strip()
    return {
        "configured": bool(key),
        "mode": "prod" if key.startswith("tr_prod_") else ("dev" if key.startswith("tr_dev_") else ("set" if key else "unconfigured")),
        "api_url": TRIGGER_API_BASE,
    }


def _trigger_request(method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    key = os.environ.get("TRIGGER_API_KEY", "").strip()
    if not key:
        raise ValueError("TRIGGER_API_KEY is not configured.")
    headers = {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
        "User-Agent": "crust-studio/1.0",
    }
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(f"{TRIGGER_API_BASE}{path}", data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=20) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw.decode("utf-8")) if raw else {}
    except HTTPError as exc:
        raw = exc.read()
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {"error": raw.decode("utf-8", errors="replace")}
        return exc.code, body


def dispatch_task(task_id: str, payload: dict, idempotency_key: str | None = None) -> dict:
    if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", task_id):
        raise ValueError("Invalid Trigger.dev task_id.")
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object.")
    body = {"payload": payload}
    if idempotency_key:
        body["options"] = {"idempotencyKey": idempotency_key}
    code, data = _trigger_request("POST", f"/api/v1/tasks/{task_id}/trigger", body)
    if code not in (200, 201):
        raise RuntimeError(f"Trigger.dev dispatch failed ({code}): {data}")
    return {"status": "triggered", "task_id": task_id, "run": data}


def get_run(run_id: str) -> dict:
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,128}", run_id):
        raise ValueError("Invalid Trigger.dev run_id.")
    code, data = _trigger_request("GET", f"/api/v3/runs/{run_id}")
    if code != 200:
        raise RuntimeError(f"Trigger.dev run lookup failed ({code}): {data}")
    return data
