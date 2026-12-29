#!/usr/bin/env python3
# ABOUTME: Sends one request through agentgateway-proxy, then clicks from its Loki line to its Tempo
# ABOUTME: trace and back again in Grafana Explore, in a real browser, and reports each hop.
"""Prove that a gateway access-log line opens its trace, and that the trace links back to the line.

tests/test_grafana_trace_links.py checks the configuration of this chain. Each hop still fails
silently on a cluster, so this follows them the way a reader does:

  1. GET a unique path through agentgateway-proxy. The path is what ties every later hop to it.
  2. Find its access-log line in Loki, through Grafana, and read trace_id from the line's structured
     metadata.
  3. In Explore, open the line and click "View trace". The Tempo pane must show that trace ID.
  4. In the trace, open the span and click "Related logs". The Loki pane it opens must show the line.

Before the request it asks Grafana for the Loki and Tempo plugins. A data source outlives its plugin,
so without one every hop answers 404 while the pod is Ready and the data sources are listed.

The upstream does not have to answer. agentgateway logs and traces a request it refuses too, so the
status is reported and not judged.

Usage:
    export KUBECONFIG_FILE=<dir>/<cluster>.kubeconfig EXPECTED_CONTEXT=<cluster>
    uv run --with requests --with playwright==1.64.1 python scripts/trace_link_probe.py --evidence-dir <dir>

    --check-browser only launches Chromium, so a missing browser is found before a cluster is built.
    --grafana-url and --gateway-url skip the cluster and use a stack that is already reachable, with
    the Grafana admin password in GRAFANA_PASSWORD.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Iterator
from urllib.parse import parse_qs, quote, urljoin, urlparse

import requests

from _cluster import ClusterError, die, kubectl, port_forward

SERVICE = "agentgateway-proxy"
TRACE_ID = re.compile(r"(?!0{32})[0-9a-f]{32}")
# Loki returns structured metadata mixed into the stream labels unless it is asked to keep them apart.
CATEGORIZE = {"X-Loki-Response-Encoding-Flags": "categorize-labels"}
LOG_TIME = re.compile(r"\d\d:\d\d:\d\d\.\d{3}")
CLICK_TIMEOUT_MS = 30_000


class ProbeError(RuntimeError):
    """A hop of the chain does not hold."""


def log_query(path: str) -> str:
    # agentic_platform_route is the attribute the gateway-audit-log policy adds to each record.
    return '{service_name="%s"} | agentic_platform_route="%s"' % (SERVICE, path)


def record_of(answer: dict) -> dict[str, str] | None:
    """The structured metadata of the one line in a Loki answer, or None when it has no line yet."""
    streams = (answer.get("data") or {}).get("result") or []
    lines = [(s.get("stream") or {}, v) for s in streams for v in s.get("values") or []]
    if not lines:
        return None
    if len(lines) > 1:
        raise ProbeError(f"{len(lines)} lines in Loki for one request")
    labels, value = lines[0]
    metadata = (value[2] if len(value) > 2 else {}).get("structuredMetadata") or {}
    trace_id = metadata.get("trace_id")
    if trace_id is None and "trace_id" in labels:
        raise ProbeError("trace_id is a stream label, not structured metadata")
    if trace_id is None or not TRACE_ID.fullmatch(trace_id):
        raise ProbeError(
            f"the access-log line has trace_id {trace_id!r}. Check that the gateway-audit-log policy "
            "reports Accepted and that the collector's traces pipeline receives the gateway's spans. "
            f"The line's metadata is {metadata}"
        )
    return metadata


def explore_url(base: str, query: str) -> str:
    source = {"type": "loki", "uid": "loki"}
    pane = {
        "datasource": "loki",
        "queries": [{"refId": "A", "expr": query, "queryType": "range", "datasource": source}],
        "range": {"from": "now-1h", "to": "now"},
    }
    return f"{base}/explore?schemaVersion=1&orgId=1&panes=" + quote(json.dumps({"logs": pane}))


def linked_logs_query(href: str, trace_id: str) -> str:
    """The Loki query a trace's logs link opens; refused unless it asks Loki for this trace."""
    # Grafana 13.2.1 writes this link with its one pane in `left`.
    pane = json.loads(parse_qs(urlparse(href).query).get("left", ["{}"])[0])
    for query in pane.get("queries") or []:
        expr = query.get("expr", "")
        if pane.get("datasource") == "loki" and f'trace_id="{trace_id}"' in expr:
            return expr
    raise ProbeError(f"the trace's logs link does not ask Loki for trace {trace_id}: {href}")


def require_plugins(session: requests.Session, grafana: str) -> None:
    """Refuse to look for the link when Grafana cannot query the two data sources it joins."""
    for plugin in ("loki", "tempo"):
        status = session.get(urljoin(grafana, f"/api/plugins/{plugin}/settings"), timeout=30).status_code
        if status == 404:
            raise ProbeError(
                f"Grafana has no {plugin} plugin, so it cannot query {plugin}. Its log says why, under "
                "plugin.backgroundinstaller. An update at startup removes a bundled plugin when the root "
                "filesystem is read-only, unless grafana.ini sets plugins.preinstall_auto_update to false"
            )
        if status != 200:
            raise ProbeError(f"Grafana answered HTTP {status} for its {plugin} plugin")


def poll(what: str, seconds: int, attempt):
    """Call attempt() until it returns something, for at most `seconds`."""
    deadline = time.monotonic() + seconds
    while True:
        found = attempt()
        if found is not None:
            return found
        left = deadline - time.monotonic()
        if left <= 0:
            raise ProbeError(f"{what} did not appear within {seconds}s")
        print(f"waiting for {what}, {left:.0f}s left", file=sys.stderr)
        time.sleep(3)


@contextlib.contextmanager
def browser() -> Iterator:
    # Imported here so the tests of the functions above need no browser package.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        try:
            yield chromium
        finally:
            chromium.close()


def click_through(grafana: str, password: str, path: str, trace_id: str, evidence: Path) -> str:
    """Line to trace to line, by clicking. Returns the query the trace's logs link ran."""
    from playwright.sync_api import Error

    with browser() as chromium:
        context = chromium.new_context(viewport={"width": 2000, "height": 1400})
        context.set_default_timeout(CLICK_TIMEOUT_MS)
        page = context.new_page()
        try:
            login = page.request.post(f"{grafana}/login", data={"user": "admin", "password": password})
            if not login.ok:
                raise ProbeError(f"Grafana refused the admin login with HTTP {login.status}")

            page.goto(explore_url(grafana, log_query(path)))
            page.get_by_test_id("logRows").get_by_text(LOG_TIME).first.click()
            link = page.get_by_role("button", name="View trace")
            link.wait_for()
            page.screenshot(path=evidence / "1-access-log-line.png")

            link.click()
            page.get_by_role("button", name=trace_id).wait_for()
            spans = page.get_by_test_id("ListView")
            spans.get_by_text(SERVICE).first.click()
            logs = page.get_by_role("link", name="Related logs")
            logs.first.wait_for()
            page.screenshot(path=evidence / "2-trace-in-tempo.png")

            query = linked_logs_query(logs.first.get_attribute("href") or "", trace_id)
            logs.first.click()
            # The logs replace the trace in the right-hand pane; the left still has the first query.
            line = page.get_by_test_id("logRows").nth(1)
            line.get_by_text(LOG_TIME).first.click()
            line.get_by_text(path, exact=True).first.wait_for()
            page.screenshot(path=evidence / "3-line-from-trace.png")
            return query
        except Error as exc:
            page.screenshot(path=evidence / "failed.png")
            raise ProbeError(f"Grafana did not show the next hop, see failed.png: {exc}") from exc


def probe(grafana: str, gateway: str, password: str, evidence: Path, wait: int) -> dict:
    session = requests.Session()
    session.auth = ("admin", password)
    require_plugins(session, grafana)

    path = f"/mcp/trace-link-{uuid.uuid4().hex[:12]}"
    status = requests.get(f"{gateway}{path}", timeout=60).status_code
    print(f"GET {path} through {SERVICE}: HTTP {status}", file=sys.stderr)

    def line():
        answer = session.get(
            urljoin(grafana, "/api/datasources/proxy/uid/loki/loki/api/v1/query_range"),
            params={"query": log_query(path)}, headers=CATEGORIZE, timeout=30,
        )
        answer.raise_for_status()
        return record_of(answer.json())

    record = poll("the access-log line in Loki", wait, line)
    trace_id = record["trace_id"]

    def trace():
        answer = session.get(
            urljoin(grafana, f"/api/datasources/proxy/uid/tempo/api/traces/{trace_id}"), timeout=30)
        if answer.status_code == 404:
            return None
        answer.raise_for_status()
        return answer

    poll(f"trace {trace_id} in Tempo", wait, trace)
    query = click_through(grafana, password, path, trace_id, evidence)
    return {"path": path, "http_status": status, "trace_id": trace_id,
            "structured_metadata": record, "trace_to_logs_query": query}


def grafana_password() -> str:
    encoded = kubectl(
        "get", "secret", "-n", "observability", "-l", "app.kubernetes.io/name=grafana",
        "-o", "jsonpath={.items[0].data.admin-password}",
    ).stdout
    return base64.b64decode(encoded).decode()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--check-browser", action="store_true")
    ap.add_argument("--grafana-url")
    ap.add_argument("--gateway-url")
    ap.add_argument("--evidence-dir", type=Path)
    ap.add_argument("--wait", type=int, default=180, help="seconds to wait for the line, and the trace")
    args = ap.parse_args(argv)

    if args.check_browser:
        with browser() as chromium:
            print(f"Chromium {chromium.version} launches")
        return 0
    if args.evidence_dir is None:
        ap.error("--evidence-dir is required")
    if bool(args.grafana_url) != bool(args.gateway_url):
        ap.error("--grafana-url and --gateway-url go together")
    args.evidence_dir.mkdir(parents=True, exist_ok=True)

    try:
        if args.grafana_url:
            result = probe(args.grafana_url, args.gateway_url, os.environ["GRAFANA_PASSWORD"],
                           args.evidence_dir, args.wait)
        else:
            with port_forward("kube-prometheus-stack-grafana", "observability", 80) as grafana, \
                    port_forward(SERVICE, "agentgateway", 8080) as gateway:
                result = probe(grafana, gateway, grafana_password(), args.evidence_dir, args.wait)
    except (ClusterError, ProbeError, requests.RequestException) as exc:
        return die(str(exc))

    (args.evidence_dir / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    print("OK: the access-log line opened its Tempo trace, and the trace opened the line")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
