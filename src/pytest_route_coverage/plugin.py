"""
pytest-route-coverage plugin

Tracks HTTP requests made during tests and writes results to a
`.route-coverage` JSON file for later analysis via the CLI.

Supported frameworks: Django/DRF (FastAPI and Flask planned).
Detection is automatic based on which packages are importable.

Usage: pytest --route-coverage
       route-coverage show
"""

import json
import logging
import os
from pathlib import Path
from types import ModuleType

import pytest

from pytest_route_coverage.merge import merge_results
from pytest_route_coverage.utils import generate_parallel_suffix, is_enabled

logger = logging.getLogger(__name__)

RESULTS_FILENAME = ".route-coverage"

# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------


def pytest_addoption(parser):
    parser.addoption(
        "--route-coverage",
        action="store_true",
        default=False,
        help="Enable route coverage tracking and reporting.",
    )
    parser.addoption(
        "--route-coverage-parallel",
        action="store_true",
        default=False,
        help="Write results to .route-coverage.{suffix} for later combining.",
    )
    parser.addoption(
        "--route-coverage-append",
        action="store_true",
        default=False,
        help="Merge new data into existing .route-coverage instead of overwriting.",
    )


# ---------------------------------------------------------------------------
# Stash keys (typed, session-scoped state on config)
# ---------------------------------------------------------------------------

_framework_key = pytest.StashKey[ModuleType]()


def pytest_configure(config):
    parallel = config.getoption("--route-coverage-parallel", default=False)
    append = config.getoption("--route-coverage-append", default=False)
    if parallel and append:
        raise pytest.UsageError(
            "--route-coverage-parallel and --route-coverage-append are mutually exclusive."
        )

# ---------------------------------------------------------------------------
# Framework detection
# ---------------------------------------------------------------------------


def _detect_framework() -> ModuleType | None:
    """Return the framework-specific module for the first importable framework."""
    try:
        import django  # noqa: F401

        from pytest_route_coverage import django as mod

        return mod
    except ImportError:
        pass

    # Future: FastAPI, Flask
    return None


# ---------------------------------------------------------------------------
# pytest hooks
# ---------------------------------------------------------------------------


def pytest_runtest_setup(item):
    """Set the current test node ID so that requests are attributed to this test."""
    framework_module = item.config.stash.get(_framework_key, None)
    if framework_module is not None:
        framework_module.set_current_test(item.nodeid)


def pytest_runtest_teardown(item, nextitem):
    """Clear the current test node ID after the test finishes."""
    framework_module = item.config.stash.get(_framework_key, None)
    if framework_module is not None:
        framework_module.clear_current_test()


def pytest_sessionstart(session):
    """Detect the framework and inject tracking after Django (or other frameworks) are configured."""
    config = session.config
    if not is_enabled(config):
        return

    framework_module = _detect_framework()
    if framework_module is None:
        logger.warning(
            "No supported framework detected (tried: Django). "
            "Plugin will not track routes."
        )
        return

    config.stash[_framework_key] = framework_module
    framework_module.configure()


def pytest_sessionfinish(session, exitstatus):
    """xdist worker: stash request log into workeroutput before it's sent to the controller."""
    framework_module = session.config.stash.get(_framework_key, None)
    if framework_module is None:
        return
    workeroutput = getattr(session.config, "workeroutput", None)
    request_log = framework_module.get_request_log()
    if workeroutput is not None and request_log:
        workeroutput["request_log"] = request_log


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error):
    """xdist controller: collect request logs from each finished worker."""
    framework_module = node.config.stash.get(_framework_key, None)
    if framework_module is None:
        return
    worker_log = node.workeroutput.get("request_log", [])
    framework_module.get_request_log().extend(worker_log)


def pytest_unconfigure(config):
    """Write collected route coverage data to the results file."""
    framework_module = config.stash.get(_framework_key, None)
    if framework_module is None:
        return

    request_log = framework_module.get_request_log()
    if not request_log:
        return

    registered = framework_module.collect_registered_endpoints()
    rootpath = str(config.rootpath)

    data = {
        "request_log": [list(entry) for entry in request_log],
        "registered_endpoints": [
            {
                "pattern": regex,
                "methods": methods,
                "view_name": view_name,
                "source_file": os.path.relpath(source_file, rootpath),
            }
            for regex, methods, view_name, source_file in registered
        ],
    }

    parallel = config.getoption("--route-coverage-parallel", default=False)
    append = config.getoption("--route-coverage-append", default=False)

    if parallel:
        suffix = generate_parallel_suffix()
        output_path = Path(rootpath) / f"{RESULTS_FILENAME}.{suffix}"
        output_path.write_text(json.dumps(data, indent=2) + "\n")
    elif append:
        output_path = Path(rootpath) / RESULTS_FILENAME
        if output_path.exists():
            existing = json.loads(output_path.read_text())
            data = merge_results(existing, data)
        output_path.write_text(json.dumps(data, indent=2) + "\n")
    else:
        output_path = Path(rootpath) / RESULTS_FILENAME
        output_path.write_text(json.dumps(data, indent=2) + "\n")
