"""Shared session and evidence setup for BankAppDemo."""
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from appium import webdriver
from appium.options.android import UiAutomator2Options

from mda.config import load
from mda.evidence import Run, now
from mda.session import apk_meta, identity

ROOT = Path(__file__).resolve().parents[2]
APP = load("banking")
PACKAGE = APP["package"]


def device(serial):
    if not re.fullmatch(r"emulator-\d+", serial):
        raise ValueError("Banking resets are restricted to an Android emulator.")
    sdk = Path(os.environ["ANDROID_HOME"])
    command = [str(sdk / "platform-tools" / "adb.exe"), "-s", serial]

    def adb(*args, binary=False):
        return subprocess.run(
            [*command, *args], check=True, capture_output=True, timeout=40,
            text=not binary, **({} if binary else {"encoding": "utf-8", "errors": "replace"}),
        ).stdout

    return adb


def create_run(kind, serial, adb, path=None):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f") + "0Z"
    run = Run(Path(path).name if path else f"{stamp}-{kind}", path)
    run.meta(app_id=APP["app_id"], kind=kind, ai_involved=kind == "exploratory",
             model_calls=0, started_at=now(), finished_at=None, pytest_exit=None,
             package=PACKAGE, build=None, apk_sha256=None, device={"serial": serial})
    run.meta(**apk_meta(identity(adb, PACKAGE)), device={
        "serial": serial,
        "android": adb("shell", "getprop", "ro.build.version.release").strip(),
        "api": adb("shell", "getprop", "ro.build.version.sdk").strip(),
        "model": adb("shell", "getprop", "ro.product.model").strip(),
    })
    return run


def reset(adb):
    output = adb("shell", "pm", "clear", PACKAGE).strip()
    if output != "Success":
        raise RuntimeError(f"Could not clear banking app data: {output}")


def connect(serial):
    options = UiAutomator2Options().load_capabilities({
        "platformName": "Android",
        "appium:automationName": "UiAutomator2",
        "appium:udid": serial,
        "appium:appPackage": PACKAGE,
        "appium:appActivity": APP["activity"],
        "appium:appWaitActivity": "*",
        "appium:noReset": True,
        "appium:disableWindowAnimation": True,
        "appium:newCommandTimeout": 300,
    })
    return webdriver.Remote(os.environ["MDA_APPIUM"], options=options)


def save_summary(run, results):
    (run.dir / "summary.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8",
    )


def record(run, phase, action, *, result="DONE", test=None, locator=None,
           check=None, expected=None, actual=None, png=None, xml=None, label=None, **extra):
    seq = run.next_seq()
    evidence = run.capture(seq, label or action, png, xml)
    run.step(seq=seq, phase=phase, action=action, result=result, test=test,
             locator=locator, check=check, expected=expected, actual=actual,
             evidence=evidence, **extra)
    return seq

