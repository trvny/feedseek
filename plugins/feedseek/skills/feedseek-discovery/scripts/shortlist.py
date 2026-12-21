#!/usr/bin/env python3
"""Shortlist public Feedseek entries before sending them to the model."""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
import json
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINT = "https://rss.bartek.lol/mcp"
PROTOCOL = "2026-07-28"
TEXT_LIMIT = 1200
RESPONSE_LIMIT = 4 * 1024 * 1024


class FeedseekError(Exception):
    """Public MCP response was unavailable or invalid."""


class NoRedirect(HTTPRedirectHandler):
    """Keep requests on the canonical HTTPS endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def call_tool(name, arguments):
    """Call a known tool on Feedseek's stateless MCP endpoint."""
    method = "tools/call"
    request = Request(
        ENDPOINT,
        data=json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": method,
            "params": {
                "_meta": {"io.modelcontextprotocol/protocolVersion": PROTOCOL},
                "name": name, "arguments": arguments,
            },
        }).encode(),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL,
            "Mcp-Method": method,
            "Mcp-Name": name,
            "User-Agent": "Feedseek-Shortlist/1.0",
        },
    )
    try:
        opener = build_opener(NoRedirect)
        with opener.open(request, timeout=15) as response:
            body = response.read(RESPONSE_LIMIT + 1)
        if len(body) > RESPONSE_LIMIT:
            raise FeedseekError(f"{name}: response too large")
        message = json.loads(body)
    except (HTTPException, OSError, ValueError) as error:
        raise FeedseekError(f"{name}: request failed") from error
    result = message.get("result") if isinstance(message, dict) else None
    if not isinstance(result, dict) or result.get("isError"):
        raise FeedseekError(f"{name}: tool failed")
    data = result.get("structuredContent")
    if not isinstance(data, dict):
        raise FeedseekError(f"{name}: invalid result")
    return data


def select_entries(batches, limit):
    """Interleave ranked results so one topic cannot occupy the whole shortlist."""
    selected, ids, urls = [], set(), set()
    topics = deque(map(iter, batches))
    while topics:
        batch = topics.popleft()
        for item in batch:
            if item["id"] in ids or item["url"] in urls:
                continue
            selected.append(item)
            ids.add(item["id"])
            urls.add(item["url"])
            if len(selected) == limit:
                return selected
            topics.append(batch)
            break
    return selected


def shortlist(queries, sources, since, limit, call=call_tool):
    """Gather candidates, deduplicate, then read only the selected entries."""
    def recent(query):
        try:
            return call("recent", {"query": query, "sources": sources, "since": since, "limit": 20})
        except FeedseekError:
            return None

    def fetch(item):
        brief = {key: item[key] for key in ("id", "url", "title", "source", "source_key", "published_at", "modified_at")}
        try:
            entry = call("fetch", {"id": item["id"]})
            text = entry["text"]
            kind = entry["metadata"].get("text_kind")
            status = "fetched"
        except FeedseekError:
            text, kind, status = item["summary"], "summary", "summary_fallback"
        return {
            **brief, "text": text[:TEXT_LIMIT], "text_kind": kind,
            "text_truncated": len(text) > TEXT_LIMIT, "fetch_status": status,
        }

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(recent, queries))
        available = [result for result in results if result is not None]
        if not available:
            raise FeedseekError("All Feedseek candidate queries failed")
        selected = select_entries([result["entries"] for result in available], limit)
        entries = list(pool.map(fetch, selected))
    return {
        "since": since,
        "coverage": [
            {"query": query, **{key: result[key] for key in ("count", "indexed_from", "truncated", "skipped_sources")}}
            if result is not None else {"query": query, "status": "unavailable"}
            for query, result in zip(queries, results)
        ],
        "entries": entries,
    }


def main():
    """Run the local workflow with no credentials or dependencies."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", action="append", help="Topic, repeat for up to five topics")
    parser.add_argument("--source", action="append", help="Feedseek source key, repeat to filter")
    parser.add_argument("--hours", type=int, default=48, help="Lookback in hours (1–336, default 48)")
    parser.add_argument("--limit", type=int, default=5, choices=range(1, 11), help="Shortlist size (default 5)")
    options = parser.parse_args()
    queries = list(dict.fromkeys(query.strip() for query in options.query or [""]))
    sources = list(dict.fromkeys(options.source or []))
    if not 1 <= options.hours <= 336 or len(queries) > 5 or len(sources) > 20:
        parser.error("Use 1–336 hours, up to 5 topics and up to 20 source keys")
    since = (datetime.now(timezone.utc) - timedelta(hours=options.hours)).isoformat(timespec="seconds")
    try:
        print(json.dumps(shortlist(queries, sources, since, options.limit), ensure_ascii=False))
    except (FeedseekError, KeyError, TypeError) as error:
        print(f"Feedseek shortlist failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
