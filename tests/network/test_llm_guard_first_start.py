# ABOUTME: Starts the shipped LLM Guard image with an empty model directory at the manifest's memory limit,
# ABOUTME: and checks that it downloads its model, loads it and answers without an out-of-memory kill.
#
# A new pod starts with an empty emptyDir. Loading the 0.7 GB model takes the process from 0.5 GiB to
# about 2, and more after a download than on a later start (packt-agentic-devops#147).
#
# This needs rootless podman and the network, and it downloads the model on every run.
# scripts/run-network-tests.sh runs it; the Test command does not.
import uuid

from test_llm_guard_long_chat import _podman, memory_limit, shipped_scanner


def test_a_first_start_is_not_killed_for_memory(tmp_path):
    volume = f"packt-llm-guard-first-start-{uuid.uuid4().hex}"
    _podman("volume", "create", volume)
    try:
        with shipped_scanner(tmp_path, volume) as (container, _url):
            assert int(_podman("exec", container, "cat", "/sys/fs/cgroup/memory.max")) == memory_limit()
            events = dict(
                line.split()
                for line in _podman("exec", container, "cat", "/sys/fs/cgroup/memory.events").splitlines()
            )
            assert events["oom_kill"] == "0", events
    finally:
        _podman("volume", "rm", volume)
