#!/usr/bin/env python3
"""polymarket_signal_bot.py — turn storyflo-mcp into a counter-consensus
signal layer for a Polymarket bot.

Loop shape:

    Polymarket market  ─►  get_market_linked_stories(slug)
                              │
                              ▼
                       storyflo signal layer
                       (cited articles + persona brief)
                              │
                              ▼
                       counter-consensus score
                              │
                              ▼
                       gate your entry / exit logic

The bot's job: when the consensus (Polymarket implied probability) and
the storyflo cited journalism disagree, flag the position as a
*counter-consensus* trade. Use that flag however you like — increase
position size, tighten stops, send a Telegram alert, or just log it.

Run:
    python3 polymarket_signal_bot.py

Environment:
    STORYFLO_MCP    — defaults to https://api.storyflo.com/v1/mcp/sse
    STORYFLO_TOKEN  — optional; only needed for premium tools
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

MCP_URL = os.environ.get("STORYFLO_MCP", "https://api.storyflo.com/mcp/v1")
STORYFLO_TOKEN = os.environ.get("STORYFLO_TOKEN", "").strip()

# Replace these with the markets you actually trade. The slug is the
# trailing path component of the Polymarket URL.
EXAMPLE_MARKETS = [
    "us-recession-in-2026",
    "fed-cut-by-june-2026-fomc",
    "openai-ipo-before-2027",
]


def _mcp_call(method: str, params: dict | None = None) -> dict:
    """One-shot JSON-RPC over HTTP to the storyflo MCP endpoint."""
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
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def get_market_linked_stories(market_slug: str) -> list[dict]:
    """Call the storyflo MCP tool that pairs stories to a market.

    The tool returns a list of stories with the matched-market metadata
    attached — counsel-cleared markets-as-INPUT posture, so no raw odds
    in the response (you've already got those from Polymarket directly).
    """
    resp = _mcp_call(
        "tools/call",
        {
            "name": "get_market_linked_stories",
            "arguments": {"market_slug": market_slug, "limit": 5},
        },
    )
    if "error" in resp:
        print(f"  ! mcp error: {resp['error']}", file=sys.stderr)
        return []
    # MCP responses wrap structured payload in `content[].text` (JSON string)
    content = resp.get("result", {}).get("content", [])
    if not content:
        return []
    try:
        payload = json.loads(content[0].get("text", "{}"))
        return payload.get("stories", []) or payload.get("results", []) or []
    except Exception:
        return []


def counter_consensus_score(
    stories: list[dict], polymarket_implied_prob: float
) -> tuple[float, str]:
    """Score how much the storyflo cited journalism disagrees with the
    Polymarket implied probability.

    Heuristic (intentionally simple — replace with your model):

      - If the cited stories overwhelmingly carry signal-tags like
        `genuine_uncertainty` or `consensus_shifting`, the market may
        be slow to update → counter-consensus opportunity.
      - If `high_velocity` tag dominates, the market is already moving
        with the news → not counter-consensus, but a momentum signal.

    Returns (score in [-1, 1], rationale_label).

      score > 0.3  → fade the market (long the under-priced side)
      score < -0.3 → ride the market (the news is already in the price)
      |score| ≤ 0.3 → no edge, sit out
    """
    if not stories:
        return 0.0, "no_signal"
    tags: list[str] = []
    for s in stories:
        tags.extend(s.get("signal_tags") or [])
    tags_l = [t.lower() for t in tags]
    high_vel = sum(1 for t in tags_l if "high_velocity" in t)
    uncertainty = sum(1 for t in tags_l if "genuine_uncertainty" in t)
    shifting = sum(1 for t in tags_l if "consensus_shifting" in t)
    score = (uncertainty + shifting - high_vel) / max(len(stories), 1)
    if score > 0.3:
        return score, "fade_consensus"
    if score < -0.3:
        return score, "ride_momentum"
    return score, "no_edge"


def main() -> None:
    for market_slug in EXAMPLE_MARKETS:
        # In a real bot, fetch the implied probability from Polymarket
        # via their REST API + the same slug. For the example we use a
        # placeholder.
        polymarket_implied = 0.50  # ← replace with real Polymarket call

        stories = get_market_linked_stories(market_slug)
        score, label = counter_consensus_score(stories, polymarket_implied)

        print(f"market={market_slug}")
        print(f"  polymarket_implied={polymarket_implied:.2f}")
        print(f"  storyflo_stories={len(stories)}")
        print(f"  counter_consensus={score:+.2f} ({label})")
        print()


if __name__ == "__main__":
    main()
