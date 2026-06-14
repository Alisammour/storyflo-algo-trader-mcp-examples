#!/usr/bin/env python3
"""daily_alpha_feed.py — cron-style daily alpha report from storyflo MCP.

Runs once per day (cron / launchd / systemd). Calls:

  - subscribe_topic(topic="finance")   # idempotent — safe to call daily
  - subscribe_topic(topic="crypto")
  - digest(verticals=["finance", "crypto"])

Outputs a markdown report listing every story from the last 24h that
matched a Kalshi or Polymarket event contract. Pipe it into Slack /
Discord / Telegram / email — wherever your trading team reads.

Run:
    python3 daily_alpha_feed.py > daily-alpha-$(date +%F).md

Environment:
    STORYFLO_MCP    — defaults to https://api.storyflo.com/mcp/v1
    STORYFLO_TOKEN  — optional
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

MCP_URL = os.environ.get("STORYFLO_MCP", "https://api.storyflo.com/mcp/v1")
STORYFLO_TOKEN = os.environ.get("STORYFLO_TOKEN", "").strip()


def _mcp_call(method: str, params: dict | None = None) -> dict:
    payload = {
        "jsonrpc": "2.0",
        "method": method,
        "id": int(time.time() * 1000),
        "params": params or {},
    }
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if STORYFLO_TOKEN:
        headers["Authorization"] = f"Bearer {STORYFLO_TOKEN}"
    req = urllib.request.Request(MCP_URL, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _structured(resp: dict) -> dict:
    content = resp.get("result", {}).get("content", [])
    if not content:
        return {}
    try:
        return json.loads(content[0].get("text", "{}"))
    except Exception:
        return {}


def subscribe_topic(topic: str) -> None:
    """Idempotent subscribe — safe to call daily."""
    resp = _mcp_call("tools/call", {
        "name": "subscribe_topic",
        "arguments": {"topic": topic},
    })
    if "error" in resp:
        print(f"  ! subscribe error for {topic}: {resp['error']}", file=sys.stderr)


def digest(verticals: list[str]) -> dict:
    resp = _mcp_call("tools/call", {
        "name": "digest",
        "arguments": {"verticals": verticals},
    })
    if "error" in resp:
        print(f"  ! digest error: {resp['error']}", file=sys.stderr)
        return {}
    return _structured(resp)


def format_markdown(d: dict) -> str:
    """Render the digest as a markdown alpha report."""
    today = datetime.now(timezone.utc).date().isoformat()
    lines = [f"# Storyflo alpha feed · {today}", ""]
    stories = d.get("stories", []) or d.get("results", []) or []
    if not stories:
        lines.append("_No matched stories in the digest window._")
        return "\n".join(lines)

    # Group by market_context.source if present
    with_markets: list[dict] = []
    without_markets: list[dict] = []
    for s in stories:
        mc = s.get("market_context") or {}
        if mc.get("source") or mc.get("matched_market"):
            with_markets.append(s)
        else:
            without_markets.append(s)

    if with_markets:
        lines.append(f"## {len(with_markets)} stories matched to a live market")
        lines.append("")
        for s in with_markets:
            mc = s.get("market_context") or {}
            src = (mc.get("source") or "market").title()
            matched = (mc.get("matched_market") or {}).get("title") or "—"
            url = mc.get("market_url") or (mc.get("matched_market") or {}).get("url")
            lines.append(f"- **{s.get('title')}**  ")
            lines.append(f"  _{s.get('publisher_name','')} · {s.get('vertical','')}_  ")
            lines.append(f"  Matched contract: _{matched}_ via {src}  ")
            if url:
                lines.append(f"  Contract page: {url}")
            lines.append("")
    if without_markets:
        lines.append(f"## {len(without_markets)} stories without a matched market (context only)")
        lines.append("")
        for s in without_markets[:10]:
            lines.append(f"- **{s.get('title')}** — {s.get('publisher_name','')} · {s.get('vertical','')}")
        if len(without_markets) > 10:
            lines.append(f"- _… + {len(without_markets) - 10} more_")
        lines.append("")

    lines.append("---")
    lines.append(f"_Generated at {datetime.now(timezone.utc).isoformat()} from `storyflo-mcp` via {MCP_URL}._")
    return "\n".join(lines)


def main() -> None:
    # Idempotent — safe to call every run
    for t in ("finance", "crypto"):
        subscribe_topic(t)
    d = digest(["finance", "crypto"])
    print(format_markdown(d))


if __name__ == "__main__":
    main()
