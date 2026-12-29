# ABOUTME: Starts the shipped LLM Guard image with an empty model directory at the manifest's memory limit,
# ABOUTME: and checks that it loads its model without an out-of-memory kill and settles within its request.
#
# A new pod starts with an empty emptyDir. Loading the 0.7 GB model takes the process from 0.5 GiB to
# about 2, and more after a download than on a later start (packt-agentic-devops#147).
#
# This needs rootless podman and the network, and it downloads the model on every run.
# scripts/run-network-tests.sh runs it; the Test command does not.
import uuid

from test_llm_guard_long_chat import _podman, memory_limit, memory_request, shipped_scanner


def _memory_file(container, name):
    """One of the container's cgroup memory files that holds a name and a number per line."""
    text = _podman("exec", container, "cat", f"/sys/fs/cgroup/{name}")
    return {key: int(value) for key, value in (line.split() for line in text.splitlines())}


def test_a_first_start_is_not_killed_and_settles_within_its_request(tmp_path):
    volume = f"packt-llm-guard-first-start-{uuid.uuid4().hex}"
    _podman("volume", "create", volume)
    try:
        with shipped_scanner(tmp_path, volume) as (container, _url):
            assert int(_podman("exec", container, "cat", "/sys/fs/cgroup/memory.max")) == memory_limit()
            events = _memory_file(container, "memory.events")
            assert events["oom_kill"] == 0, events
            # The kubelet's working set, which it compares with the request when it picks a pod to
            # evict: all the memory in use, less the file cache nobody has read twice.
            used = int(_podman("exec", container, "cat", "/sys/fs/cgroup/memory.current"))
            settled = used - _memory_file(container, "memory.stat")["inactive_file"]
            assert settled <= memory_request(), (
                f"LLM Guard settled at {settled / 2**20:.0f} MiB, above the "
                f"{memory_request() / 2**20:.0f} MiB it requests"
            )
    finally:
        _podman("volume", "rm", volume)
