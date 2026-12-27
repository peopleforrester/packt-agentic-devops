# ABOUTME: Asserts a gateway access-log line in Loki links to its Tempo trace in Grafana and back,
# ABOUTME: following the chain from the agentgateway policy through the collector to both datasources.
#
# Every link in this chain fails silently. A record without a trace ID, a derived field that
# matches nothing, or a trace-to-logs query that searches the wrong place all leave Grafana showing
# a log line with no way through to its trace, and every Application stays green.
import glob
import os
import re

import yaml

from conftest import REPO_ROOT

GRAFANA_APP = os.path.join(
    REPO_ROOT, "solution", "platform", "1-foundation", "kube-prometheus-stack", "application.yaml"
)
COLLECTOR_APP = os.path.join(
    REPO_ROOT, "solution", "platform", "1-foundation", "opentelemetry-collector", "application.yaml"
)
GATEWAY_MANIFESTS = os.path.join(
    REPO_ROOT, "solution", "platform", "2-ai-plane", "agentgateway-runtime", "manifests", "*.yaml"
)
TEMPO_OTLP_ENDPOINT = "tempo.observability.svc:4317"
# Loki's OTLP ingest stores LogRecord.TraceId under this structured metadata key.
LOKI_TRACE_ID_KEY = "trace_id"


def _datasources():
    app = yaml.safe_load(open(GRAFANA_APP))
    sources = app["spec"]["source"]["helm"]["valuesObject"]["grafana"]["additionalDataSources"]
    by_type = {}
    for source in sources:
        assert source["type"] not in by_type, f"two {source['type']} datasources; the link is ambiguous"
        by_type[source["type"]] = source
    assert {"loki", "tempo"} <= set(by_type), f"datasources are {sorted(by_type)}"
    return by_type["loki"], by_type["tempo"]


def _gateway_policies():
    for path in sorted(glob.glob(GATEWAY_MANIFESTS)):
        for doc in yaml.safe_load_all(open(path)):
            if doc and doc.get("kind") == "AgentgatewayPolicy":
                yield doc


def test_loki_access_log_lines_link_to_their_tempo_trace():
    loki, tempo = _datasources()
    fields = (loki.get("jsonData") or {}).get("derivedFields") or []
    links = [
        f for f in fields
        if f.get("matcherType") == "label"
        and re.fullmatch(f.get("matcherRegex", ""), LOKI_TRACE_ID_KEY)
    ]
    assert links, (
        f"no Loki derived field matches the {LOKI_TRACE_ID_KEY} label. Access-log records carry "
        "their trace ID as structured metadata, not in the line body, so a regex derived field "
        f"finds nothing. Fields are {fields}"
    )
    for link in links:
        assert link.get("datasourceUid") == tempo["uid"], (
            f"the trace link points at datasource {link.get('datasourceUid')!r}, not Tempo "
            f"({tempo['uid']!r})"
        )
        assert link.get("url") == "$${__value.raw}", (
            "the link must query Tempo for the matched value. The chart writes this into a Grafana "
            "provisioning file, where an unescaped ${...} is read as an environment variable and "
            f"becomes empty. url is {link.get('url')!r}"
        )


def test_tempo_traces_link_to_their_access_log_lines():
    loki, tempo = _datasources()
    to_logs = (tempo.get("jsonData") or {}).get("tracesToLogsV2")
    assert to_logs, "the Tempo datasource sets no tracesToLogsV2, so a trace cannot open its logs"
    assert to_logs.get("datasourceUid") == loki["uid"], (
        f"trace-to-logs points at {to_logs.get('datasourceUid')!r}, not Loki ({loki['uid']!r})"
    )
    # Without a custom query Grafana searches the line body for the trace ID, and the gateway's
    # access-log records have an empty body.
    assert to_logs.get("customQuery") is True, "trace-to-logs uses the default line-body search"
    query = to_logs.get("query", "")
    selector, _, pipeline = query.partition("}")
    assert LOKI_TRACE_ID_KEY not in selector, (
        f"{LOKI_TRACE_ID_KEY} is structured metadata, which Loki refuses in a stream selector: {query}"
    )
    assert f'| {LOKI_TRACE_ID_KEY}="$${{__trace.traceId}}"' in pipeline, (
        f"the query does not filter on {LOKI_TRACE_ID_KEY} with the escaped trace ID: {query}"
    )


def test_no_datasource_link_variable_is_read_as_an_environment_variable():
    text = yaml.safe_dump(_datasources())
    unescaped = re.findall(r"(?<!\$)\$\{[^}]*\}", text)
    assert not unescaped, (
        f"Grafana expands {unescaped} as environment variables when it provisions the datasource, "
        "so the link loses its value. Write them as $${...}."
    )


def test_gateway_access_logs_carry_the_trace_id_of_a_trace_tempo_stores():
    """agentgateway stamps a trace ID on an access-log record only when it samples the request.

    The demo agent sends no traceparent, so a request is sampled only when randomSampling is set on
    a frontend tracing block. The span that block exports has to reach Tempo, or the log line links
    to a trace that does not exist.
    """
    linked = []
    for policy in _gateway_policies():
        frontend = policy["spec"].get("frontend") or {}
        if (frontend.get("accessLog") or {}).get("otlp") and frontend.get("tracing"):
            linked.append(policy)
    assert linked, (
        "no AgentgatewayPolicy sets both frontend.accessLog.otlp and frontend.tracing, so access "
        "logs reach Loki with no trace ID and Grafana has nothing to link"
    )

    collector = yaml.safe_load(open(COLLECTOR_APP))
    release = collector["spec"]["source"]["helm"].get("releaseName", collector["metadata"]["name"])
    namespace = collector["spec"]["destination"]["namespace"]
    config = collector["spec"]["source"]["helm"]["valuesObject"]["config"]
    traces = config["service"]["pipelines"]["traces"]
    assert "otlp" in traces["receivers"], "the collector's traces pipeline does not receive OTLP"
    assert any(
        config["exporters"].get(name, {}).get("endpoint") == TEMPO_OTLP_ENDPOINT
        for name in traces["exporters"]
    ), f"the collector's traces pipeline does not export to {TEMPO_OTLP_ENDPOINT}"

    for policy in linked:
        tracing = policy["spec"]["frontend"]["tracing"]
        name = policy["metadata"]["name"]
        assert str(tracing.get("randomSampling", "")).strip() in {"true", "1", "1.0"}, (
            f"{name} samples requests without a traceparent at {tracing.get('randomSampling')!r}; "
            "every unsampled request's access-log line has no trace to link to"
        )
        ref = tracing.get("backendRef") or {}
        assert (ref.get("name"), ref.get("namespace")) == (release, namespace), (
            f"{name} exports spans to {ref.get('namespace')}/{ref.get('name')}, not the collector "
            f"Service {namespace}/{release} whose traces pipeline reaches Tempo"
        )
        assert ref.get("port") == 4317 and tracing.get("protocol", "GRPC") == "GRPC", (
            f"{name} exports spans to port {ref.get('port')} over {tracing.get('protocol')}; the "
            "collector's OTLP gRPC receiver is on 4317"
        )
