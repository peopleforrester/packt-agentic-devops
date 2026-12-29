# ABOUTME: Checks the phase 8 audit-trail test asks Loki a question Loki will answer: a log query
# ABOUTME: over a time range, since an instant query for a log selector is refused with HTTP 400.
#
# On the 2026-11-15 cluster run the phase 8 Loki test sent {job="claude-audit"} to
# /loki/api/v1/query and Loki answered "log queries are not supported as an instant query type".
# The test then reported missing audit lines, which sent the reader to the shipper for a fault in
# the query. scripts/verify_audit_event.py already used /loki/api/v1/query_range.
import inspect
from urllib.parse import urlparse

import test_phase_8_governance as phase8


def _params(curl_args):
    params = {}
    for flag, value in zip(curl_args, curl_args[1:]):
        if flag == "--data-urlencode":
            key, _, val = value.partition("=")
            params[key] = val
    return params


def test_audit_query_uses_the_range_endpoint():
    url, curl_args = phase8.loki_audit_query_args(now=1_800_000_000)
    assert urlparse(url).path == "/loki/api/v1/query_range"
    assert "--get" in curl_args


def test_audit_query_names_the_shipper_stream_and_a_window():
    _url, curl_args = phase8.loki_audit_query_args(now=1_800_000_000)
    params = _params(curl_args)
    assert params["query"] == '{job="claude-audit"}'
    start, end = int(params["start"]), int(params["end"])
    assert end - start == phase8.AUDIT_WINDOW_SECONDS * 10**9


def test_audit_window_holds_lines_shipped_in_the_second_it_is_asked():
    """ship-audit-to-loki.sh stamps every line with the current second plus the line's index in ns.

    Loki leaves out a line at or after `end`. A window ending at the start of the current second
    therefore misses everything shipped in it, which failed the phase 8 test on the publisher's
    cluster on 2026-12-29.
    """
    _url, curl_args = phase8.loki_audit_query_args(now=1_800_000_000.25)
    last_line = 1_800_000_000 * 10**9 + 999_999_999
    assert int(_params(curl_args)["end"]) > last_line


def test_phase_8_loki_test_builds_its_query_from_the_helper():
    source = inspect.getsource(phase8.test_loki_has_attributable_agent_tool_invocations)
    assert "loki_audit_query_args(" in source
