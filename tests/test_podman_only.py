# ABOUTME: Static gate on the fleet's container rule: Podman, rootless, is the one container tool for
# ABOUTME: CI, tests and builds, and every image a build pulls or pushes lives on ghcr.io.
#
# No workflow uses a docker/* action, no workflow or script runs docker or docker compose, nothing
# reaches for sudo, the docker group or a rootful socket, and every Dockerfile builds FROM a GHCR
# image that scripts/mirror-images.sh is the one place to copy in from Docker Hub
# (packt-agentic-devops#80).
import glob
import os
import re

import yaml

from conftest import REPO_ROOT

WORKFLOW_DIR = os.path.join(REPO_ROOT, ".github", "workflows")
WEB_TERMINAL_WORKFLOW = os.path.join(WORKFLOW_DIR, "build-web-terminal.yml")
MIRROR_SCRIPT = os.path.join(REPO_ROOT, "scripts", "mirror-images.sh")
VLLM_BUILD_SCRIPT = os.path.join(REPO_ROOT, "images", "vllm-qwen3", "build-and-push.sh")
SKIP_DIRS = {".git", "charts-vendor", "published", "tmp", "node_modules", ".venv", "__pycache__"}

# docker or docker-compose as a command word. docker.io and docker/ (an image path) do not match.
DOCKER_COMMAND = re.compile(r"(?<![\w./-])docker(-compose)?(?=\s|$|;|\))")
# docker as the program in a Python argument list, such as subprocess.run([<docker>, "build"]).
DOCKER_ARGV = re.compile(r"""\[\s*["']docker(-compose)?["']""")
# Ways to run a container tool with root's power instead of the caller's own account.
ROOTFUL = [
    re.compile(r"\bsudo\s+(-\S+\s+)*podman\b"),
    re.compile(r"\b(usermod|gpasswd|adduser)\b.*\bdocker\b"),
    re.compile(r"docker\.sock"),
    re.compile(r"/run/podman/podman\.sock"),
    re.compile(r"\bpodman\b.*--remote\b"),
]
ROOTLESS_CHECK = "{{.Host.Security.Rootless}}"


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _repo_files(*suffixes):
    found = []
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        found.extend(os.path.join(root, f) for f in files if f.endswith(suffixes))
    return sorted(found)


def _workflows():
    return sorted(glob.glob(os.path.join(WORKFLOW_DIR, "*.yml")))


def _steps(path):
    workflow = yaml.safe_load(_read(path))
    for job in (workflow.get("jobs") or {}).values():
        yield from job.get("steps") or []


def _shell_lines():
    """Every command line a workflow step or a shell script runs, comments dropped."""
    for path in _workflows():
        for step in _steps(path):
            for line in str(step.get("run", "")).splitlines():
                yield os.path.relpath(path, REPO_ROOT), line
    for path in _repo_files(".sh"):
        for line in _read(path).splitlines():
            if not line.lstrip().startswith("#"):
                yield os.path.relpath(path, REPO_ROOT), line


def _container_files():
    return [p for p in _repo_files("Dockerfile", "Containerfile")]


def _bases(path):
    bases = []
    for line in _read(path).splitlines():
        words = line.split()
        if words and words[0].upper() == "FROM":
            bases.append(next(w for w in words[1:] if not w.startswith("--")))
    return bases


def _mirror_destinations():
    body = _read(MIRROR_SCRIPT)
    sources = re.search(r"readonly SOURCES=\((.*?)\n\)", body, re.S).group(1)
    return {entry.split()[1] for entry in re.findall(r'"([^"]+)"', sources)}


def test_the_scanners_see_the_files_they_guard():
    assert WEB_TERMINAL_WORKFLOW in _workflows()
    assert VLLM_BUILD_SCRIPT in _repo_files(".sh")
    assert len(_container_files()) >= 3, "the web-terminal, vLLM and router Dockerfiles"


def test_no_workflow_uses_a_docker_action():
    for path in _workflows():
        for step in _steps(path):
            action = str(step.get("uses", ""))
            assert not action.startswith("docker/"), (
                f"{os.path.basename(path)} uses {action}; build and push with Podman instead"
            )


def test_no_workflow_or_script_runs_docker():
    offenders = [f"{where}: {line.strip()}" for where, line in _shell_lines()
                 if DOCKER_COMMAND.search(line)]
    assert not offenders, "docker is called; use podman:\n" + "\n".join(offenders)


def test_no_python_script_or_test_runs_docker():
    own_path = os.path.abspath(__file__)
    offenders = [os.path.relpath(path, REPO_ROOT) for path in _repo_files(".py")
                 if os.path.abspath(path) != own_path and DOCKER_ARGV.search(_read(path))]
    assert not offenders, "docker is called from Python; use podman:\n" + "\n".join(offenders)


def test_the_docker_pattern_matches_a_call_and_not_a_registry():
    assert DOCKER_ARGV.search('subprocess.run(["docker", "build", "."])')
    assert not DOCKER_ARGV.search('subprocess.run(["podman", "build", "."])')
    assert DOCKER_COMMAND.search("docker build -t x .")
    assert DOCKER_COMMAND.search("  docker compose up")
    assert DOCKER_COMMAND.search("docker-compose up")
    assert DOCKER_COMMAND.search("command -v docker")
    assert not DOCKER_COMMAND.search('"docker.io/openbao/openbao:2.5.5  openbao:2.5.5"')
    assert not DOCKER_COMMAND.search("uses: docker/login-action@v3")


def test_nothing_runs_a_container_tool_with_root_power():
    offenders = [f"{where}: {line.strip()}" for where, line in _shell_lines()
                 if any(p.search(line) for p in ROOTFUL)]
    assert not offenders, "Podman runs rootless, under the caller's account:\n" + "\n".join(offenders)


def test_every_podman_caller_refuses_a_rootful_podman():
    callers = {where for where, line in _shell_lines() if re.search(r"\bpodman\s+(build|push|run)\b", line)}
    assert callers, "nothing builds with podman"
    for where in callers:
        assert ROOTLESS_CHECK in _read(os.path.join(REPO_ROOT, where)), (
            f"{where} runs podman without first checking that it is rootless"
        )


def test_the_web_terminal_workflow_builds_and_pushes_with_podman_to_ghcr():
    runs = "\n".join(str(s.get("run", "")) for s in _steps(WEB_TERMINAL_WORKFLOW))
    image = yaml.safe_load(_read(WEB_TERMINAL_WORKFLOW))["env"]["IMAGE"]
    assert image.startswith("ghcr.io/"), image
    assert "podman login ghcr.io" in runs and "--password-stdin" in runs
    assert re.search(r"podman build .*images/web-terminal", runs)
    assert 'podman push "$IMAGE"' in runs


def test_the_vllm_build_script_builds_and_pushes_with_podman():
    body = _read(VLLM_BUILD_SCRIPT)
    assert 'podman build --tag "${IMAGE}"' in body
    assert 'podman push "${IMAGE}"' in body
    assert 'IMAGE="ghcr.io/' in body


def test_every_build_pulls_its_base_from_ghcr():
    for path in _container_files():
        for base in _bases(path):
            assert base.startswith("ghcr.io/"), (
                f"{os.path.relpath(path, REPO_ROOT)} builds FROM {base}; mirror it to GHCR with "
                "scripts/mirror-images.sh and build FROM the mirror"
            )


def test_every_mirrored_base_is_one_the_mirror_script_copies():
    destinations = _mirror_destinations()
    for path in _container_files():
        for base in _bases(path):
            if base.startswith("ghcr.io/peopleforrester/"):
                name = base[len("ghcr.io/peopleforrester/"):]
                assert name in destinations, (
                    f"{os.path.relpath(path, REPO_ROOT)} builds FROM {base}, which "
                    "scripts/mirror-images.sh never copies to GHCR"
                )


def _provisioned_images():
    """(file, image) for each container a manifest under scripts/ or solution/ deploys. The Kyverno
    fixtures are left out: they name bad images on purpose and admission denies them before a pull."""
    for path in _repo_files(".yaml", ".yml"):
        where = os.path.relpath(path, REPO_ROOT)
        if where.startswith(("scripts" + os.sep, "solution" + os.sep)) and "fixtures" not in where:
            for image in re.findall(r"^\s*(?:- )?image:\s*[\"']?([^\s\"'#]+:[^\s\"'#]+)[\"']?\s*(?:#.*)?$",
                                    _read(path), re.M):
                yield where, image


def test_every_container_a_manifest_deploys_comes_from_ghcr():
    images = list(_provisioned_images())
    assert any(where.endswith("web-terminal.yaml") for where, _ in images)
    offenders = [f"{where}: {image}" for where, image in images if not image.startswith("ghcr.io/")]
    assert not offenders, "mirror these with scripts/mirror-images.sh:\n" + "\n".join(offenders)


def test_the_web_terminal_sidecar_is_one_the_mirror_script_copies():
    images = {image for where, image in _provisioned_images() if where.endswith("web-terminal.yaml")}
    sidecars = {i for i in images if "nginx" in i}
    assert sidecars, "the web-terminal pod runs an nginx sidecar"
    for image in sidecars:
        assert image.removeprefix("ghcr.io/peopleforrester/") in _mirror_destinations(), image
