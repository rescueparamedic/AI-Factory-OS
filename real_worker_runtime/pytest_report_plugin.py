"""Loaded into a pytest run to record the result of each test.

ControlledExecutor puts this code next to the report and starts pytest with it.
It must not import anything from this repository.
"""
import json
import os
import sys

import pytest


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
        self.aborted = False
        # Files of which only some tests were asked for.
        self.partial = {
            os.path.join(str(config.invocation_params.dir), str(item).split("::", 1)[0])
            for item in config.args if "::" in str(item)
        }

    def pytest_deselected(self, items):
        self.partial.update(str(item.path) for item in items)

    # Outside its root folder pytest shortens the file in a node id, so that
    # different files look the same. The real file is added to each report.
    @pytest.hookimpl(hookwrapper=True)
    def pytest_make_collect_report(self, collector):
        outcome = yield
        outcome.get_result().afde_file = str(collector.path)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item):
        outcome = yield
        outcome.get_result().afde_file = str(item.path)

    def pytest_collectreport(self, report):
        if report.outcome != "passed":
            self._add(report)

    def pytest_runtest_logreport(self, report):
        # A passed setup or teardown says nothing about the test itself.
        if report.when == "call" or report.outcome != "passed":
            self._add(report)

    def _add(self, report):
        if report.outcome in {"passed", "failed", "skipped"}:
            kinds = self.outcomes.setdefault(self._name(report), [])
            if report.outcome not in kinds:
                kinds.append(report.outcome)

    def _name(self, report):
        file, separator, test = report.nodeid.partition("::")
        # A report from another process can lack the real file.
        real = getattr(report, "afde_file", None) or os.path.join(
            str(self.config.rootpath), file,
        )
        # pytest starts a node id with the file, and "::" follows for a test. Any
        # other one was chosen by the project, so all of it tells tests apart.
        if os.path.basename(file) not in {"", ".", os.path.basename(real)} or (
            not separator and report.when != "collect"
        ):
            return f"{real}::{report.nodeid}"
        return real + separator + test

    def pytest_keyboard_interrupt(self, excinfo):
        # pytest also uses this to stop after errors that the report names.
        if not isinstance(excinfo.value, pytest.Session.Interrupted):
            self.aborted = True

    def pytest_internalerror(self):
        self.aborted = True

    # Before the hooks of the project, which can end the process.
    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session):
        content = {
            "aborted": self.aborted,
            "stopped": bool(self.aborted or session.shouldstop or session.shouldfail),
            "partial": sorted(self.partial), "outcomes": self.outcomes,
        }
        try:
            with open(self.report, "w", encoding="utf-8") as stream:
                json.dump(content, stream)
        except OSError:
            pass
        yield
