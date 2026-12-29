# ABOUTME: Cluster-free tests for trace_link_probe.py: where it accepts a trace ID from, the query it
# ABOUTME: opens in Grafana Explore, and which trace a Grafana link points at.
#
# The browser half needs Grafana, Loki and Tempo, so it is exercised by the live check itself. These
# cover the parts that could report a working link when there is none.
import http.server
import json
import os
import sys
import threading
from urllib.parse import parse_qs, quote, urlparse

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from trace_link_probe import ProbeError, explore_url, linked_logs_query, log_query, main, record_of

TRACE_ID = "cb4edd8a8b5a63c6ac4bb8a9d4c52d3d"
PATH = "/mcp/trace-link-0a1b"


def _loki(stream=None, metadata=None, count=1):
    """A query_range answer in Loki's categorize-labels encoding."""
    entry = ["1798437703705439735", "", {"structuredMetadata": metadata or {}}]
    return {"data": {"resultType": "streams", "result": [
        {"stream": {"service_name": "agentgateway-proxy", **(stream or {})}, "values": [entry] * count}
    ]}}


def test_record_of_returns_the_trace_id_from_structured_metadata():
    record = record_of(_loki(metadata={"trace_id": TRACE_ID, "http_status": "406"}))
    assert record["trace_id"] == TRACE_ID
    assert record["http_status"] == "406"


def test_record_of_is_none_until_loki_has_the_line():
    assert record_of({"data": {"result": []}}) is None


def test_a_line_without_a_trace_id_names_what_to_check():
    with pytest.raises(ProbeError, match="gateway-audit-log.*Accepted"):
        record_of(_loki(metadata={"http_status": "406"}))


def test_a_trace_id_that_is_a_stream_label_does_not_count_as_structured_metadata():
    with pytest.raises(ProbeError, match="structured metadata"):
        record_of(_loki(stream={"trace_id": TRACE_ID}))


@pytest.mark.parametrize("bad", ["", "0" * 32, "not-a-trace"])
def test_an_unusable_trace_id_is_refused(bad):
    with pytest.raises(ProbeError):
        record_of(_loki(metadata={"trace_id": bad}))


def test_more_than_one_line_for_the_request_is_refused():
    with pytest.raises(ProbeError, match="2 lines"):
        record_of(_loki(metadata={"trace_id": TRACE_ID}, count=2))


def test_explore_opens_the_gateway_query_for_this_request():
    query = log_query(PATH)
    assert query.startswith('{service_name="agentgateway-proxy"}')
    panes = json.loads(parse_qs(urlparse(explore_url("http://g", query)).query)["panes"][0])
    (pane,) = panes.values()
    assert pane["datasource"] == "loki"
    assert pane["queries"][0]["expr"] == query


def _link(expr, datasource="loki"):
    # The shape Grafana 13.2.1 gives the Related logs link: one pane, in `left`.
    pane = {"range": {"from": "1798437675181", "to": "1798437795181"}, "datasource": datasource,
            "queries": [{"expr": expr, "refId": "", "datasource": {"uid": datasource}}]}
    return "/explore?left=" + quote(json.dumps(pane))


def test_the_logs_link_yields_its_query():
    expr = '{service_name=~".+"} | trace_id="%s"' % TRACE_ID
    assert linked_logs_query(_link(expr), TRACE_ID) == expr


def test_a_logs_link_for_another_trace_or_datasource_is_refused():
    with pytest.raises(ProbeError):
        linked_logs_query(_link('{service_name=~".+"} | trace_id=""'), TRACE_ID)
    with pytest.raises(ProbeError):
        linked_logs_query(_link('trace_id="%s"' % TRACE_ID, datasource="tempo"), TRACE_ID)


@pytest.mark.parametrize("plugins, said", [
    ({"loki": 404, "tempo": 404}, "Grafana has no loki plugin"),
    ({"loki": 200, "tempo": 404}, "Grafana has no tempo plugin"),
    ({"loki": 401, "tempo": 401}, "Grafana answered HTTP 401 for its loki plugin"),
])
def test_a_missing_grafana_plugin_is_named_before_any_request_is_sent(plugins, said, tmp_path, monkeypatch, capsys):
    # On 2026-12-29 this cost a cluster run: the data sources were listed and the pod was Ready, and
    # the only sign was a 404 on a Loki query. One server stands in for Grafana and for the gateway.
    asked = []

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(plugins.get(self.path.split("/")[3], 500))
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("GRAFANA_PASSWORD", "unused")
    try:
        code = main(["--grafana-url", url, "--gateway-url", url, "--evidence-dir", str(tmp_path)])
    finally:
        server.shutdown()
        server.server_close()
    assert code != 0
    assert said in capsys.readouterr().err
    assert asked and all(path.startswith("/api/plugins/") for path in asked), asked
