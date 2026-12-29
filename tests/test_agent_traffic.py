# ABOUTME: Runs the phase gates' trace tests against the smoke test's stand-in kubectl, so what the
# ABOUTME: agent_traffic fixture waits for and what the tests search are checked with no cluster.
import os
import subprocess
import sys

import pytest

import conftest
from conftest import REPO_ROOT
from test_smoke_test import CONTEXT, Cluster

# Loaded into the gate's own pytest. Waiting moves the gate's clock and takes no time, so a wait that
# runs out does so at once.
CLOCK = """import time

waited = 0
now, monotonic = time.time, time.monotonic


def sleep(seconds):
    global waited
    waited += seconds


time.sleep = sleep
time.time = lambda: now() + waited
time.monotonic = lambda: monotonic() + waited
"""

TRACE_TESTS = (
    "tests/test_phase_5_agent_runtime.py::test_gen_ai_spans_reach_collector",
    "tests/test_phase_5_agent_runtime.py::test_agent_and_tool_calls_are_separately_traced",
    "tests/test_phase_6_model_serving.py::test_inference_trace_has_model_and_tokens",
)


@pytest.fixture
def cluster(tmp_path):
    (tmp_path / "gate_clock.py").write_text(CLOCK, encoding="utf-8")
    return Cluster(tmp_path)


def _run_trace_tests(cluster):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "gate_clock", "-p", "no:cacheprovider",
         *TRACE_TESTS],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
        env={**os.environ, "PATH": f"{cluster.dir}{os.pathsep}{os.environ['PATH']}",
             "PYTHONPATH": str(cluster.dir), "STUB_DIR": str(cluster.dir),
             "KUBECONFIG_FILE": str(cluster.dir / "kubeconfig"), "EXPECTED_CONTEXT": CONTEXT},
    )


def _requests(cluster):
    """Each request's URL and its URL-encoded parameters, in the order they were sent."""
    requests = []
    for run in cluster.calls("run"):
        command = run[run.index("--") + 1:]
        requests.append((command[-1], dict(
            value.split("=", 1) for flag, value in zip(command, command[1:])
            if flag == "--data-urlencode")))
    return requests


def test_the_fixture_waits_for_the_turn_it_drove(cluster):
    """The first search comes before the turn's spans are searchable. An older turn and the guarded
    prompts' own spans are there already, and neither ends the wait.
    """
    result = _run_trace_tests(cluster)
    assert result.returncode == 0, result.stdout
    requests = _requests(cluster)
    assert [url for url, _ in requests].count(conftest.AGENT_A2A_URL) == 1
    assert requests[0][0] == conftest.AGENT_A2A_URL
    agent_span = '{ span.gen_ai.operation.name = "invoke_agent" }'
    asked = [query["q"] for _, query in requests[1:]]
    assert asked[:2] == [agent_span] * 2
    # The third is the first trace test's own, so the fixture stopped at the search that found it.
    assert asked[2] != agent_span and len(asked) == 6, asked


def test_every_trace_search_starts_at_the_turn(cluster):
    result = _run_trace_tests(cluster)
    assert result.returncode == 0, result.stdout
    starts = {query.get("start") for _, query in _requests(cluster)[1:]}
    assert len(starts) == 1 and None not in starts, starts


def test_a_turn_that_leaves_no_span_fails_the_fixture(cluster):
    (cluster.dir / "untraced").touch()
    result = _run_trace_tests(cluster)
    assert "3 errors" in result.stdout, result.stdout
    assert "no invoke_agent span from it reached Tempo within 120s" in result.stdout


def test_an_older_turns_tool_call_does_not_pass_the_phase_5_gate(cluster):
    (cluster.dir / "toolless").touch()
    result = _run_trace_tests(cluster)
    assert "1 failed, 2 passed" in result.stdout, result.stdout
    assert "no span with gen_ai.operation.name=execute_tool" in result.stdout
