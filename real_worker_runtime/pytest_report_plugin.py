"""Loaded into a pytest run to record the result of each test.

ControlledExecutor copies this file next to the report and starts pytest with it.
It must not import anything from this repository.
"""
import json
import os
import sys


# Put the environment back first, so that the tests, and any pytest that they
# start, see what they would see without this plugin.
_REPORT = os.environ.pop("AFDE_PYTEST_REPORT", None)
for _name in ("PYTHONPATH", "PYTEST_PLUGINS"):
    _original = os.environ.pop(f"AFDE_ORIGINAL_{_name}", None)
    if _original is not None:
        os.environ[_name] = _original
    elif _REPORT:
        os.environ.pop(_name, None)
sys.path[:] = [item for item in sys.path if item != os.path.dirname(__file__)]


def pytest_configure(config):
    if _REPORT:
        config.pluginmanager.register(_Recorder(config, _REPORT))


class _Recorder:
    def __init__(self, config, report):
        self.config = config
        self.report = report
        self.outcomes = {}
        self.deselected = False

    def pytest_deselected(self, items):
        self.deselected = self.deselected or bool(items)

    def pytest_collectreport(self, report):
        if report.outcome != "passed":
            self._add(report)

    def pytest_runtest_logreport(self, report):
        # A passed setup or teardown says nothing about the test itself.
        if report.when == "call" or report.outcome != "passed":
            self._add(report)

    def _add(self, report):
        if report.outcome in {"passed", "failed", "skipped"}:
            kinds = self.outcomes.setdefault(report.nodeid, [])
            if report.outcome not in kinds:
                kinds.append(report.outcome)

    def pytest_sessionfinish(self, session, exitstatus):
        # A test that is missing from a run of whole files no longer exists.
        whole = (
            int(exitstatus) in {0, 1} and not self.deselected
            and not session.shouldstop and not session.shouldfail
            and not any("::" in str(item) for item in self.config.args)
        )
        content = {
            "root": str(self.config.rootpath), "whole": whole, "outcomes": self.outcomes,
        }
        try:
            with open(self.report, "w", encoding="utf-8") as stream:
                json.dump(content, stream)
        except OSError:
            pass
