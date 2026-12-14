import os
import subprocess
import sys
from pathlib import Path

import pytest
from selenium.common.exceptions import WebDriverException

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from apps.banking.runtime import (  # noqa: E402
    PACKAGE, connect, create_run, device, record, reset, save_summary,
)
from apps.banking.screens import ProductFailure  # noqa: E402
from mda.catalog import case_id  # noqa: E402
from mda.evidence import now  # noqa: E402
from mda.session import executed_meta, selection_meta  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "origin(run, steps, finding): exploratory evidence")
    if config.option.collectonly:
        return  # listing tests must not touch the device or create a run folder
    config.banking_serial = os.environ.get("MDA_SERIAL", "")
    if not config.banking_serial.startswith("emulator-"):
        raise pytest.UsageError('Set MDA_SERIAL via scripts/run_tests.ps1 -App banking.')
    if not os.environ.get("MDA_APPIUM"):
        raise pytest.UsageError('Set MDA_APPIUM via scripts/run_tests.ps1 -App banking.')
    config.banking_adb = device(config.banking_serial)
    config.banking_run = create_run("replay", config.banking_serial, config.banking_adb,
                                    os.environ.get("MDA_RUN_DIR"))
    config.banking_results = {}


def pytest_collection_finish(session):
    run = getattr(session.config, "banking_run", None)
    if run is not None:
        run.meta(**selection_meta(session.items))


@pytest.fixture
def bank(request):
    config = request.config
    adb, run = config.banking_adb, config.banking_run
    request.node.banking_log_start = adb(
        "shell", "date", "+%m-%dT%H:%M:%S.000"
    ).strip().replace("T", " ")
    reset(adb)
    record(run, "replay", "reset banking app", test=request.node.name, actual="Success")
    driver = connect(config.banking_serial)
    request.node.banking_driver = driver
    try:
        yield driver
    finally:
        driver.quit()
        request.node.banking_driver = None


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" and report.passed:
        return
    status = "PASS"
    message = None
    if report.skipped:
        status = "SKIPPED"
    elif report.failed:
        message = str(call.excinfo.value).splitlines()[0][:600] if str(call.excinfo.value) else str(call.excinfo.type)
        status = "ERROR_INCONCLUSIVE"
        if report.when == "call" and call.excinfo.errisinstance(ProductFailure):
            status = "FAIL_PRODUCT"
    config = item.config
    run = config.banking_run
    marker = item.get_closest_marker("origin")
    config.banking_results[item.name] = {
        "test": item.name, "case": case_id(item), "status": status, "message": message,
        "origin": marker.kwargs if marker else None,
    }
    evidence = {}
    if report.failed:
        try:
            start = getattr(item, "banking_log_start", None)
            if start:
                log = config.banking_adb("logcat", "-d", "-b", "crash", "-T", start)
                blocks = log.split("FATAL EXCEPTION:")
                own_crashes = [block for block in blocks if f"Process: {PACKAGE}," in block]
                if own_crashes:
                    (run.dir / f"crash-{item.name}.log").write_text(
                        "\n".join("FATAL EXCEPTION:" + block for block in own_crashes),
                        encoding="utf-8",
                    )
        except (OSError, subprocess.SubprocessError):
            pass
        driver = getattr(item, "banking_driver", None)
        if driver:
            try:
                evidence["png"] = driver.get_screenshot_as_png()
                evidence["xml"] = driver.page_source
            except WebDriverException:
                pass
    record(run, "replay", f"{item.name} {report.when}", test=item.name, result=status,
           actual=message, **evidence)


def pytest_sessionfinish(session, exitstatus):
    run = getattr(session.config, "banking_run", None)
    if run is not None:
        results = list(session.config.banking_results.values())
        run.meta(finished_at=now(), pytest_exit=int(exitstatus), **executed_meta(results))
        save_summary(run, results)

