"""Interactive driver for exploratory sessions: one command = one action + observation.

  explore.py start <serial> [app]    new session + new run (default app: saucelabs)
  explore.py snap <label>
  explore.py tap <locator> <label> [index]
  explore.py type <locator> <text> <label>
  explore.py scrollto <exact text> <label>
  explore.py back <label>
  explore.py swipe up|down|left|right <label>
  explore.py restart <label>         terminate + activate (keeps data)
  explore.py rotate portrait|landscape <label>
  explore.py note <status> <text>    record a finding (OBSERVED|BUG|BLOCKED|NOT_TRIED)
  explore.py stop

Locators: id=<resource-id suffix>  aid=<content-desc>  text=<exact text>  xpath=<expr>
"""
import base64
import json
import os
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mda.apk import Adb, installed_identity  # noqa: E402
from mda.config import load  # noqa: E402
from mda.evidence import ROOT, Run, new_run_id, now  # noqa: E402

SERVER = os.environ.get('MDA_APPIUM', 'http://127.0.0.1:4723')
STATE = ROOT / '.cache' / 'explore_session.json'
ELEMENT = 'element-6066-11e4-a52e-4f735466cecf'
DEFAULT_APP = 'saucelabs'
PACKAGE = None  # set from the app profile of this session


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(SERVER + path, data=data, method=method,
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=300) as res:
            return json.load(res)['value']
    except urllib.error.HTTPError as err:
        value = json.load(err)['value']
        raise RuntimeError(f"{value.get('error')}: {value.get('message', '')[:300]}") from None


def strategy(locator):
    kind, value = locator.split('=', 1)
    if kind == 'id':
        return 'id', value if ':' in value else f'{PACKAGE}:id/{value}'
    if kind == 'aid':
        return 'accessibility id', value
    if kind == 'text':
        return '-android uiautomator', f'new UiSelector().text({json.dumps(value)})'
    return 'xpath', value


def stable_source(base, timeout=10):
    last, deadline = None, time.time() + timeout
    while time.time() < deadline:
        cur = call('GET', base + '/source')
        if cur == last:
            return cur
        last = cur
        time.sleep(0.6)
    return last


def describe(xml):
    rows = []
    for node in ET.fromstring(xml).iter():
        a = node.attrib
        rid = a.get('resource-id', '').replace(PACKAGE + ':id/', '')
        text, desc = a.get('text', ''), a.get('content-desc', '')
        if not (text or desc or a.get('clickable') == 'true'):
            continue
        flags = ''.join(f' {k}' for k in ('selected', 'checked') if a.get(k) == 'true')
        flags += ' clickable' if a.get('clickable') == 'true' else ''
        flags += ' disabled' if a.get('enabled') == 'false' else ''
        rows.append(f"  {rid or a.get('class', '').split('.')[-1]} | text={text!r} desc={desc!r} {a.get('bounds', '')}{flags}")
    return '\n'.join(rows)


def observe(state, action, label, locator=None, args=None, error=None):
    base = '/session/' + state['session']
    run = Run(state['run_id'])
    seq = run.next_seq()
    xml = stable_source(base)
    png = base64.b64decode(call('GET', base + '/screenshot'))
    files = run.capture(seq, label, png, xml)
    run.step(seq=seq, phase='exploratory', ai_involved=True, action=action, label=label, locator=locator,
             args=args, result='ERROR' if error else 'DONE', error=error, evidence=files)
    print(f'[{seq:03d}] {action} {locator or ""} -> {"ERROR " + error if error else "done"}  ({run.dir / files[0]})')
    print(describe(xml))


def open_session(serial, profile):
    """New Appium session on the installed app and a new exploratory run. Returns (session, run_id, identity)."""
    global PACKAGE
    PACKAGE = profile['package']
    caps = {'platformName': 'Android', 'appium:automationName': 'UiAutomator2', 'appium:udid': serial,
            'appium:appPackage': PACKAGE, 'appium:appActivity': profile['activity'], 'appium:appWaitActivity': '*',
            'appium:noReset': True, 'appium:newCommandTimeout': 3600, 'appium:disableWindowAnimation': True}
    value = call('POST', '/session', {'capabilities': {'alwaysMatch': caps}})
    run_id = new_run_id('exploratory')
    found = installed_identity(Adb(serial), PACKAGE)  # whatever is installed, not the pinned default
    c = value['capabilities']
    Run(run_id).meta(kind='exploratory', ai_involved=True, started_at=now(), apk_sha256=found['sha256'],
                     package=PACKAGE, build=found['build'], app_id=profile['app_id'],
                     device={k: c.get(k) for k in ('deviceUDID', 'deviceModel', 'platformVersion',
                                                   'deviceApiLevel', 'deviceScreenSize', 'deviceScreenDensity')})
    return value['sessionId'], run_id, found


def act(base, cmd, locator=None, text=None, index=0):
    """Perform tap, type, scrollto (locator: text=...), back or swipe (text: up|down|left|right).

    Returns the error of a tap, type or scrollto that failed, else None.
    """
    try:
        if cmd in ('tap', 'type'):
            using, value = strategy(locator)
            found, deadline = [], time.time() + 10
            while len(found) <= index and time.time() < deadline:
                found = call('POST', base + '/elements', {'using': using, 'value': value})
                time.sleep(0.3)
            if len(found) <= index:
                raise RuntimeError(f'not found (matches={len(found)}, index={index})')
            el = base + '/element/' + found[index][ELEMENT]
            if cmd == 'tap':
                call('POST', el + '/click', {})
            else:
                call('POST', el + '/clear', {})
                call('POST', el + '/value', {'text': text})
        elif cmd == 'scrollto':
            selector = ('new UiScrollable(new UiSelector().scrollable(true).instance(0))'
                        f'.scrollIntoView(new UiSelector().text({json.dumps(locator.removeprefix("text="))}))')
            if not call('POST', base + '/elements', {'using': '-android uiautomator', 'value': selector}):
                return 'text not found after scrolling'
    except RuntimeError as err:
        return str(err)
    if cmd == 'back':
        call('POST', base + '/back', {})
    elif cmd == 'swipe':
        size = call('GET', base + '/window/rect')
        call('POST', base + '/execute/sync', {'script': 'mobile: swipeGesture', 'args': [{
            'left': size['width'] // 5, 'top': size['height'] // 4, 'width': size['width'] * 3 // 5,
            'height': size['height'] // 2, 'direction': text, 'percent': 0.8}]})
    return None


def main(argv):
    global PACKAGE
    cmd, args = argv[0], argv[1:]
    if cmd == 'start':
        profile = load(args[1] if len(args) > 1 else DEFAULT_APP)
        session, run_id, _ = open_session(args[0], profile)
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({'session': session, 'run_id': run_id, 'app': profile['app_id']}))
        print('run', run_id)
        observe({'session': session, 'run_id': run_id}, 'start', 'launch')
        return
    state = json.loads(STATE.read_text())
    PACKAGE = load(state.get('app', DEFAULT_APP))['package']
    base = '/session/' + state['session']
    if cmd == 'snap':
        observe(state, 'snap', args[0])
    elif cmd in ('tap', 'type'):
        locator = args[0]
        label = args[1] if cmd == 'tap' else args[2]
        index = int(args[2]) if cmd == 'tap' and len(args) > 2 else 0
        error = act(base, cmd, locator, args[1], index)
        observe(state, cmd, label, locator, {'index': index} if cmd == 'tap' else {'text': args[1]}, error)
    elif cmd == 'scrollto':
        error = act(base, 'scrollto', 'text=' + args[0])
        observe(state, 'scrollto', args[1], 'text=' + args[0], error=error)
    elif cmd == 'back':
        act(base, 'back')
        observe(state, 'back', args[0])
    elif cmd == 'swipe':
        act(base, 'swipe', text=args[0])
        observe(state, 'swipe', args[1], args={'direction': args[0]})
    elif cmd == 'restart':
        for script, key in (('mobile: terminateApp', 'appId'), ('mobile: activateApp', 'appId')):
            call('POST', base + '/execute/sync', {'script': script, 'args': [{key: PACKAGE}]})
        observe(state, 'restart', args[0])
    elif cmd == 'rotate':
        call('POST', base + '/orientation', {'orientation': args[0].upper()})
        observe(state, 'rotate', args[1], args={'orientation': args[0]})
    elif cmd == 'note':
        Run(state['run_id']).step(phase='exploratory', ai_involved=True, action='note', result=args[0], note=args[1])
        print('noted')
    elif cmd == 'stop':
        call('DELETE', base)
        Run(state['run_id']).meta(finished_at=now())
        STATE.unlink()
        print('stopped', state['run_id'])


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])
