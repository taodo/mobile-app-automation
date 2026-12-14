"""adb, app reset and driver session for any app profile. Emulators only."""
import os
import re
import subprocess
from pathlib import Path

from appium import webdriver
from appium.options.android import UiAutomator2Options


def emulator_adb(serial):
    """adb bound to one emulator: adb(*args, binary=False) returns stdout and raises on failure."""
    if not re.fullmatch(r"emulator-\d+", serial):
        raise ValueError("Tests clear app data, so they are restricted to an Android emulator.")
    command = [str(Path(os.environ["ANDROID_HOME"]) / "platform-tools" / "adb.exe"), "-s", serial]

    def adb(*args, binary=False):
        return subprocess.run(
            [*command, *args], check=True, capture_output=True, timeout=120,
            text=not binary, **({} if binary else {"encoding": "utf-8", "errors": "replace"}),
        ).stdout

    return adb


def reset(adb, package):
    """Clean state for this one app only."""
    output = adb("shell", "pm", "clear", package).strip()
    if output != "Success":
        raise RuntimeError(f"Could not clear app data of {package}: {output}")


def appium_url(profile):
    return os.environ.get("MDA_APPIUM") or f"http://127.0.0.1:{profile['appium_port']}"


def connect(profile, serial):
    options = UiAutomator2Options().load_capabilities({
        "platformName": "Android",
        "appium:automationName": "UiAutomator2",
        "appium:udid": serial,
        "appium:appPackage": profile["package"],
        "appium:appActivity": profile["activity"],
        "appium:appWaitActivity": "*",
        "appium:noReset": True,
        "appium:disableWindowAnimation": True,
        "appium:newCommandTimeout": 300,
    })
    return webdriver.Remote(appium_url(profile), options=options)
