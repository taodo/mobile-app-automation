"""Helpers for persona cases, app-agnostic: what to check and where to interrupt belongs to the app's tests."""
import re
import struct
import xml.etree.ElementTree as ET

from selenium.webdriver.support.ui import WebDriverWait

HOME_KEYCODE = 3
FOREGROUND = 4  # Appium query_app_state


def _visible(node):
    return node.get('displayed') != 'false'


def _bounds(node):
    found = re.fullmatch(r'\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]', node.get('bounds') or '')
    return tuple(map(int, found.groups())) if found else None


def _shown(node):
    """The node and its descendants, leaving out every hidden subtree."""
    if _visible(node):
        yield node
        for child in node:
            yield from _shown(child)


def _label(node):
    """The node's text or content-desc, else the first one of a visible descendant; '' when there is none."""
    for child in _shown(node):
        value = (child.get('text') or '').strip() or (child.get('content-desc') or '').strip()
        if value:
            return value
    return ''


def _name(node):
    ident = (node.get('resource-id') or '').split('/')[-1] or _label(node) or node.get('class') or node.tag
    return f"{ident} {node.get('bounds')}"


def control_label(xml, key):
    """Label of the first visible element whose resource-id (short or full) or content-desc is key.
    None when no such element is on the screen, '' when it is there without a label."""
    for node in _shown(ET.fromstring(xml)):
        ident = node.get('resource-id') or ''
        if key in (ident, ident.split('/')[-1], node.get('content-desc')):
            return _label(node)
    return None


def ui_integrity_issues(xml, width, height):
    """Plain issues of the visible elements of a page source, on a screen of width x height pixels."""
    issues, clickable = [], []

    def walk(node, ancestors):
        if not _visible(node):
            return  # nothing below a hidden element is on the screen
        if node.get('clickable') == 'true' and not (node.get('resource-id') or _label(node)):
            issues.append(f'clickable without text, content-desc or resource-id: {_name(node)}')
        box = _bounds(node)
        if box:
            left, top, right, bottom = box
            if right <= left or bottom <= top:
                issues.append(f'zero size: {_name(node)}')
            elif left < 0 or top < 0 or right > width or bottom > height:
                issues.append(f'outside the screen: {_name(node)}')
            if node.get('clickable') == 'true':
                for other, other_box in clickable:
                    if (other not in ancestors and min(right, other_box[2]) > max(left, other_box[0])
                            and min(bottom, other_box[3]) > max(top, other_box[1])):
                        issues.append(f'overlapping clickable controls: {_name(other)} and {_name(node)}')
                clickable.append((node, box))
        for child in node:
            walk(child, ancestors + [node])

    walk(ET.fromstring(xml), [])
    return issues


def screen_size(png):
    """(width, height) of a screenshot: the whole display, which page source bounds refer to.
    The window size Appium reports leaves out the system bars."""
    return struct.unpack('>II', png[16:24])


def interrupt(driver, package, kind):
    """Interrupt the app and bring it back: 'background' (HOME, then activate) or 'rotate' (and back).
    The caller records the step and checks what survived."""
    if kind == 'background':
        wait = WebDriverWait(driver, 10, 0.3)
        driver.press_keycode(HOME_KEYCODE)
        wait.until(lambda d: d.query_app_state(package) != FOREGROUND)
        driver.activate_app(package)
        wait.until(lambda d: d.query_app_state(package) == FOREGROUND)
    elif kind == 'rotate':
        original = driver.orientation
        try:
            driver.orientation = 'PORTRAIT' if original == 'LANDSCAPE' else 'LANDSCAPE'
        finally:
            driver.orientation = original
    else:
        raise ValueError(f"Unknown interruption '{kind}': background or rotate")
