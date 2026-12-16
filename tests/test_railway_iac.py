# ABOUTME: Holds .railway/railway.ts to the whole-project shape issue #49 needs and to the settings
# ABOUTME: of the railway.json files it replaces, so a plan against Railway starts from a faithful file.
"""The Railway Infrastructure as Code file and its SDK pin.

A whole-project file deletes on apply every resource it leaves out, so the services and volumes
that exist in the `ai-enhanced devops` project must all be declared. Until the cutover the old
railway.json files are still what Railway reads, so each of their build and deploy settings must
appear in the matching service block, or the zero-change plan cannot hold.
"""

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
IAC_FILE = REPO / ".railway" / "railway.ts"
PACKAGE_JSON = REPO / "package.json"
PACKAGE_LOCK = REPO / "package-lock.json"

SERVICES = {"packt-provisioning", "packt-router", "ai-enhanced-devops-website"}
VOLUMES = {"packt-provisioning-volume": "/data", "packt-router-volume": "/config"}
CONFIG_AS_CODE = {
    "packt-provisioning": REPO / "scripts/provision/distribution/railway.json",
    "packt-router": REPO / "scripts/provision/router/railway.json",
}
DOMAINS = {
    "packt-provisioning": "packt.ai-enhanced-devops.com",
    "packt-router": "*.packt.ai-enhanced-devops.com",
}


def _source() -> str:
    return IAC_FILE.read_text()


def _service_block(name: str) -> str:
    """The text of one service(...) call, from its name to the closing `});`."""
    match = re.search(r'service\("' + re.escape(name) + r'"(.*?)\);', _source(), re.DOTALL)
    assert match, f"{IAC_FILE.name} declares no service {name!r}"
    return match.group(1)


def _ts_literal(value) -> str:
    return json.dumps(value) if isinstance(value, str) else str(value)


def test_file_declares_exactly_the_three_services():
    declared = set(re.findall(r'\bservice\("([^"]+)"', _source()))
    assert declared == SERVICES


def test_file_declares_and_mounts_both_volumes():
    source = _source()
    for name, mount_path in VOLUMES.items():
        variable = re.search(r'const (\w+) = volume\("' + re.escape(name) + r'"\)', source)
        assert variable, f"volume {name!r} is not declared"
        assert f'"{mount_path}": {variable.group(1)}' in source, f"{name!r} is not mounted at {mount_path}"


def test_every_declared_resource_is_returned_in_the_project():
    resources = re.search(r"resources:\s*\[([^\]]*)\]", _source())
    assert resources, "project() lists no resources"
    returned = {item.strip() for item in resources.group(1).split(",") if item.strip()}
    declared = set(re.findall(r"const (\w+) = (?:service|volume)\(", _source()))
    assert returned == declared


def test_file_owns_the_whole_project_with_no_partial():
    source = _source()
    assert 'project("ai-enhanced devops"' in source
    assert not re.search(r"export\s+const\s+partial\b", source)


def test_variables_stay_out_of_the_file():
    source = _source()
    assert "variables: { managed: false }" in source
    assert not re.search(r"\benv\s*:", source)


def test_each_service_keeps_its_railway_json_settings():
    for name, path in CONFIG_AS_CODE.items():
        block = _service_block(name)
        config = json.loads(path.read_text())
        for section in ("build", "deploy"):
            for key, value in config.get(section, {}).items():
                assert f"{key}: {_ts_literal(value)}" in block, f"{name} lost {section}.{key} from {path.name}"


def test_each_live_custom_domain_is_declared_on_its_service():
    for name, domain in DOMAINS.items():
        assert f'domain: "{domain}"' in _service_block(name)


def test_sdk_is_pinned_exactly_and_locked():
    pinned = json.loads(PACKAGE_JSON.read_text())["devDependencies"]["railway"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", pinned), f"railway SDK pin {pinned!r} is a range"
    locked = json.loads(PACKAGE_LOCK.read_text())["packages"]["node_modules/railway"]["version"]
    assert locked == pinned
