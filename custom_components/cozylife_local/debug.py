"""Safe-to-share summaries for CozyLife local diagnostics."""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
from collections.abc import Callable
from typing import Any


_LOG_LABEL_KEY = secrets.token_bytes(16)


def device_log_label(identity: str) -> str:
    """Correlate one process's messages without publishing local identity.

    A per-process key prevents labels derived from IPv4 addresses from being
    matched against a precomputed table. Labels intentionally change on restart.
    """
    return hashlib.blake2s(
        identity.encode("utf-8"), key=_LOG_LABEL_KEY, digest_size=6
    ).hexdigest()


class DeviceLogAdapter(logging.LoggerAdapter):
    """Prefix a safe, current device/address label to a normal HA log record."""

    def __init__(self, logger: logging.Logger, context: Callable[[], str]) -> None:
        super().__init__(logger, {})
        self._context = context

    def process(self, msg, kwargs):
        return f"[{self._context()}] {msg}", kwargs


def summarize_frame(raw_frame: bytes) -> dict[str, Any]:
    """Return protocol shape without local identity or values."""
    try:
        frame = json.loads(raw_frame.decode("utf8").strip())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {"invalid_frame_bytes": len(raw_frame)}

    summary: dict[str, Any] = {key: frame[key] for key in ("cmd", "res") if key in frame}
    message = frame.get("msg")
    if isinstance(message, dict):
        message_summary: dict[str, Any] = {}
        attributes = message.get("attr")
        if isinstance(attributes, list):
            message_summary["attr"] = attributes
        data = message.get("data")
        if isinstance(data, dict):
            message_summary["data_dpids"] = sorted(str(dpid) for dpid in data)
        summary["msg"] = message_summary
    return summary


def summarize_dpids(state_data: dict[str, Any]) -> list[str]:
    """Return a state payload's DPID keys without its values."""
    return sorted(str(dpid) for dpid in state_data)
