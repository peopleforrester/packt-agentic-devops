# ABOUTME: Pytest plugin that records every importorskip call, collection skip and collection error,
# ABOUTME: and can make named modules unimportable. tests/test_no_importorskip.py loads it with -p.
#
# Loaded into a child `python -m pytest --collect-only` run, never into the suite itself. Settings
# come from the environment so the parent test can drive it:
#   IMPORTORSKIP_PROBE_REPORT  path the JSON report is written to at session end (required)
#   IMPORTORSKIP_PROBE_BLOCK   comma-separated top-level module names to make unimportable
import importlib.abc
import inspect
import json
import os
import sys
import types

import _pytest.outcomes
import pytest

REPORT_PATH = os.environ["IMPORTORSKIP_PROBE_REPORT"]
BLOCKED = {name for name in os.environ.get("IMPORTORSKIP_PROBE_BLOCK", "").split(",") if name}

_real_importorskip = _pytest.outcomes.importorskip
_calls = []
_modules = {}


class _BlockedModuleFinder(importlib.abc.MetaPathFinder):
    """Makes a blocked module behave exactly as if it were not installed."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition(".")[0] in BLOCKED:
            raise ModuleNotFoundError(f"No module named '{fullname}'", name=fullname)
        return None


def _recording_importorskip(*args, **kwargs):
    caller = sys._getframe(1)
    _calls.append({"file": caller.f_code.co_filename, "line": caller.f_lineno})
    return _real_importorskip(*args, **kwargs)


if BLOCKED:
    for loaded in [name for name in sys.modules if name.partition(".")[0] in BLOCKED]:
        del sys.modules[loaded]
    sys.meta_path.insert(0, _BlockedModuleFinder())

# Both spellings a test file could reach: `pytest.importorskip` and `from _pytest.outcomes import ...`.
pytest.importorskip = _recording_importorskip
_pytest.outcomes.importorskip = _recording_importorskip


def _is_test_file(path):
    name = os.path.basename(path or "")
    return name == "conftest.py" or (name.startswith("test_") and name.endswith(".py"))


def _code_objects(code):
    yield code
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            yield from _code_objects(const)


def _unwrap(value):
    if isinstance(value, (staticmethod, classmethod)):
        value = value.__func__
    if hasattr(value, "_get_wrapped_function"):
        value = value._get_wrapped_function()
    return inspect.unwrap(value) if callable(value) else value


def _references(module):
    """Names in a loaded module that hold importorskip or whose code calls it, at any nesting."""
    found = []
    pending = [(module.__name__, vars(module))]
    seen = set()
    while pending:
        prefix, namespace = pending.pop()
        for name, value in list(namespace.items()):
            if id(value) in seen:
                continue
            seen.add(id(value))
            qualname = f"{prefix}.{name}"
            if value is _recording_importorskip or value is _real_importorskip:
                found.append(qualname)
                continue
            if isinstance(value, type) and value.__module__ == module.__name__:
                pending.append((qualname, vars(value)))
                continue
            func = _unwrap(value)
            code = getattr(func, "__code__", None)
            if code is None or getattr(func, "__module__", None) != module.__name__:
                continue
            if any("importorskip" in c.co_names for c in _code_objects(code)):
                found.append(qualname)
    return found


def pytest_collectreport(report):
    if "::" in report.nodeid or not report.nodeid.endswith(".py"):
        return
    entry = {"outcome": report.outcome}
    if report.outcome != "passed":
        entry["detail"] = str(report.longrepr)
    _modules[report.nodeid] = entry


def pytest_sessionfinish(session):
    root = str(session.config.rootpath)
    loaded = {}
    for module in list(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if isinstance(module, types.ModuleType) and _is_test_file(path):
            loaded[os.path.relpath(os.path.realpath(path), os.path.realpath(root))] = module
    references = {path: refs for path, module in loaded.items() if (refs := _references(module))}
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(
            {"calls": _calls, "modules": _modules, "loaded": sorted(loaded), "references": references},
            fh,
            indent=2,
        )
