#!/usr/bin/env python3
"""kalshi_macro_bot.py — gate Kalshi macro positions on Mason's daily brief.

On a Fed / CPI / jobs / GDP print, your bot has to decide: is the
event-contract movement genuine signal, or is the consensus going to
catch up and reverse?

Storyflo's `get_vertical_briefing(vertical="finance")` returns Mason's
daily macro brief — Fed/CPI/jobs framing with the persona's locked
voice register (warm + present + magnetic) and signal-tags that
indicate journalism-side conviction.

Loop shape:

    Kalshi event contract  ─►  get_vertical_briefing("finance")
                                  │
                                  ▼
                           Mason brief + signal_tags
                                  │
                                  ▼
                            trade gate decision
                                  │
                                  ▼
                            buy / hold / skip

Run:
    python3 kalshi_macro_bot.py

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
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def get_vertical_briefing(vertical: str = "finance") -> dict:
    """Pull Mason's (finance) daily brief. Returns the structured
    payload — title, body, signal_tags, market_context refs."""
    resp = _mcp_call(
        "tools/call",
        {"name": "get_vertical_briefing", "arguments": {"vertical": vertical}},
    )
    if "error" in resp:
        print(f"  ! mcp error: {resp['error']}", file=sys.stderr)
        return {}
    content = resp.get("result", {}).get("content", [])
    if not content:
        return {}
    try:
        return json.loads(content[0].get("text", "{}"))
    except Exception:
        return {}


def gate_decision(brief: dict, my_position_bias: str) -> tuple[str, str]:
    """Decide whether to buy / hold / skip based on Mason's brief.

    ``my_position_bias`` is the side YOUR model currently leans toward,
    e.g. "yes" or "no" on a Kalshi binary contract.

    Heuristic — replace with your real model:

      - Brief tags include 'high_velocity' AND your bias aligns with
        the brief's direction → BUY (momentum trade).
      - Brief tags include 'genuine_uncertainty' → HOLD (let the
        market settle; uncertainty rewards waiting).
      - Brief tags include 'consensus_shifting' AND your bias is on
        the new-consensus side → BUY (early on the rotation).
      - Otherwise → SKIP.

    Returns (action, rationale).
    """
    tags = [t.lower() for t in (brief.get("signal_tags") or [])]
    title = (brief.get("title") or "").lower()
    body = (brief.get("body_text") or brief.get("synthesis_text") or "").lower()

    if not tags and not title:
        return "skip", "no_brief"

    if "genuine_uncertainty" in tags:
        return "hold", "mason_flagged_uncertainty"
    if "high_velocity" in tags:
        # Look at the body for directional cues — very rough heuristic
        if my_position_bias == "yes" and ("hike" in body or "hot" in body):
            return "buy", "momentum_aligned_with_my_bias"
        if my_position_bias == "no" and ("soft" in body or "cool" in body):
            return "buy", "momentum_aligned_with_my_bias"
    if "consensus_shifting" in tags:
        return "buy", "consensus_rotation_in_progress"

    return "skip", "no_edge"


def main() -> None:
    brief = get_vertical_briefing("finance")
    if not brief:
        print("No Mason brief available right now.")
        return

    print("=== Mason's macro brief ===")
    print(f"title: {brief.get('title')}")
    print(f"signal_tags: {brief.get('signal_tags', [])}")
    print(f"market_context: {len(brief.get('market_context_refs', []))}")
    print()

    for bias in ("yes", "no"):
        action, why = gate_decision(brief, bias)
        print(f"  my_bias={bias} → action={action} (why: {why})")


if __name__ == "__main__":
    main()
