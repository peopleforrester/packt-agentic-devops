# ABOUTME: Unit tests for the shared phase-gate helpers in conftest, which need no cluster.
# ABOUTME: A helper that mangles output turns a working endpoint into a failing test.
import json
import os

import pytest

import conftest

# Stands in for the kubectl binary, so the helper's own subprocess calls run. It answers as a
# cluster does when curl finishes before anything can attach: the pod's phase moves on, and the
# output is in its log.
KUBECTL = """#!/bin/sh
printf '%s\\n' "$*" >>"$STUB_DIR/calls"
case " $* " in
    *" run "*) echo 'pod/created' ;;
    *" get pod "*)
        if [ -f "$STUB_DIR/asked" ]; then cat "$STUB_DIR/phase"; else echo Pending; fi
        touch "$STUB_DIR/asked" ;;
    *" logs "*) cat "$STUB_DIR/log" ;;
    *" delete pod "*) echo 'pod "x" deleted from kserve namespace' ;;
esac
"""


@pytest.fixture
def cluster(tmp_path, monkeypatch):
    """Point the helper at the stub, and return its directory."""
    kubectl = tmp_path / "kubectl"
    kubectl.write_text(KUBECTL)
    kubectl.chmod(0o755)
    (tmp_path / "phase").write_text("Succeeded")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STUB_DIR", str(tmp_path))
    monkeypatch.setattr(conftest, "KUBECONFIG_FILE", str(tmp_path / "kubeconfig"))
    return tmp_path


def _calls(cluster):
    return (cluster / "calls").read_text().splitlines()


def test_the_body_and_status_come_from_the_finished_pods_log(cluster):
    (cluster / "log").write_text('{"model": "qwen3-1.7b"}\n200')
    out = conftest.incluster_curl("http://predictor.kserve.svc/v1/models", ns="kserve")
    body, status = out.rsplit("\n", 1)
    assert json.loads(body)["model"] == "qwen3-1.7b"
    assert status == "200"
    # Attaching is what loses the output of a curl that finishes first.
    (run,) = [c for c in _calls(cluster) if " run " in c]
    assert " -i " not in run and "--rm" not in run and "--attach" not in run


def test_a_body_mentioning_a_deleted_pod_is_not_eaten(cluster):
    body = '{"msg": "pod \\"api-7\\" deleted from prod namespace"}\n200'
    (cluster / "log").write_text(body)
    assert conftest.incluster_curl("http://loki.observability.svc/") == body


def test_two_calls_to_one_url_use_two_pods_and_leave_none(cluster):
    """A name derived from the URL collided with the previous call's pod while it was going away."""
    (cluster / "log").write_text("ok\n200")
    for _ in range(2):
        conftest.incluster_curl("http://tempo.observability.svc/", ns="observability")
    created = [c.split(" run ")[1].split()[0] for c in _calls(cluster) if " run " in c]
    deleted = [c.split(" delete pod ")[1].split()[0] for c in _calls(cluster) if " delete pod " in c]
    assert len(set(created)) == 2
    assert deleted == created


def test_a_failed_curl_is_reported_and_its_pod_removed(cluster):
    (cluster / "phase").write_text("Failed")
    (cluster / "log").write_text("curl: (6) Could not resolve host: nowhere\n\n000")
    assert "Could not resolve host" in conftest.incluster_curl("http://nowhere/")
    assert any(" delete pod " in c for c in _calls(cluster))


def test_a_pod_that_never_finishes_fails_and_is_removed(cluster):
    (cluster / "phase").write_text("Running")
    with pytest.raises(AssertionError, match="still"):
        conftest.incluster_curl("http://slow/", timeout=0)
    assert any(" delete pod " in c for c in _calls(cluster))


def test_the_agent_turn_sends_text_the_prompt_guard_passes(cluster):
    """The guard scans the echo tool's answer too, and LLM Guard 0.3.16 scores "Echo: TRACE-PROBE" as
    an injection, so the turn the trace tests read ended in a refusal. It passes the lower case text.
    """
    (cluster / "log").write_text('{"jsonrpc": "2.0"}\n200')
    conftest.drive_agent_turn()
    (run,) = [c for c in _calls(cluster) if " run " in c]
    assert conftest.AGENT_A2A_URL in run
    assert "Call the echo tool with text trace-probe." in run
    # curl takes the last -m. The default 30 seconds is less than a turn on a cold model.
    assert run.split(" -m ")[-1].split()[0] == "240"
