"""Interactive device observations. Each command performs one action and captures the UI."""
import argparse
import re
import time
import xml.etree.ElementTree as ET

from mda.evidence import Run, now

from apps.banking.runtime import APP, PACKAGE, ROOT, create_run, device, record, reset, save_summary

STATE = ROOT / "evidence" / "acceptance" / "banking" / "exploratory-run.txt"
DEVICE_XML = "/sdcard/banking-exploration.xml"


def hierarchy(adb):
    adb("shell", "uiautomator", "dump", DEVICE_XML)
    xml = adb("shell", "cat", DEVICE_XML)
    return xml, list(ET.fromstring(xml).iter("node"))


def locate(nodes, selector):
    kind, value = selector.split("=", 1)
    attribute = {"id": "resource-id", "text": "text", "desc": "content-desc"}[kind]
    if kind == "id":
        value = f"{PACKAGE}:id/{value}"
    matches = [n for n in nodes if n.get(attribute) == value]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {selector!r}, found {len(matches)}")
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", matches[0].get("bounds")))
    return str((x1 + x2) // 2), str((y1 + y2) // 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "snap", "tap", "type", "back", "key",
                                           "swipe", "reset", "relaunch", "finding", "finish"))
    parser.add_argument("label")
    parser.add_argument("args", nargs="*")
    args = parser.parse_args()
    serial = "emulator-5580"
    adb = device(serial)
    locator = args.args[0] if args.args else None
    if args.action == "start":
        run = create_run("exploratory", serial, adb)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(run.id, encoding="utf-8")
        save_summary(run, [])
    else:
        run = Run(STATE.read_text(encoding="utf-8"))
    if args.action in ("start", "reset", "relaunch"):
        if args.action != "relaunch":
            reset(adb)
        else:
            adb("shell", "am", "force-stop", PACKAGE)
        adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/{APP['activity']}")
    if args.action in ("tap", "type"):
        previous = sorted(run.dir.glob("*.xml"))
        if previous:
            nodes = list(ET.fromstring(previous[-1].read_text(encoding="utf-8")).iter("node"))
        else:
            _, nodes = hierarchy(adb)
        adb("shell", "input", "tap", *locate(nodes, locator))
        if args.action == "type":
            adb("shell", "input", "text", args.args[1].replace(" ", "%s"))
    if args.action == "swipe":
        adb("shell", "input", "swipe", *args.args)
    if args.action == "back":
        adb("shell", "input", "keyevent", "4")
    if args.action == "key":
        adb("shell", "input", "keyevent", locator)
    time.sleep(0.3)
    png = adb("exec-out", "screencap", "-p", binary=True)
    xml, nodes = hierarchy(adb)
    if args.action == "finding":
        result, expected, actual = args.args
        seq = record(run, "exploratory", args.label, result=result, check=args.label,
                     expected=expected, actual=actual, png=png, xml=xml)
    else:
        seq = record(run, "exploratory", args.label, locator=locator,
                     actual=args.args[1:] or None, png=png, xml=xml)
    for node in nodes:
        label = node.get("text") or node.get("content-desc")
        resource = node.get("resource-id").removeprefix(f"{PACKAGE}:id/")
        if label or resource:
            print(f"{resource:31} {label!s:75} {node.get('bounds')}")
    print(f"{run.id} step {seq}")
    if args.action == "finish":
        run.meta(finished_at=now())


if __name__ == "__main__":
    main()

