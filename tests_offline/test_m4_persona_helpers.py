"""M4 shared persona helpers, on hand-written page sources."""
import struct

import pytest

from mda.personas import control_label, interrupt, screen_size, ui_integrity_issues


def screen(body):
    return f"<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy>{body}</hierarchy>"


def node(bounds, *children, **attributes):
    attrs = ''.join(f' {key.replace("_", "-")}="{value}"' for key, value in attributes.items())
    return f'<node bounds="{bounds}"{attrs}>{"".join(children)}</node>'


def issues(body):
    return ui_integrity_issues(screen(body), 100, 200)


def test_clean_screen_nested_clickables_and_touching_edges_have_no_issue():
    row = node('[0,0][100,50]', node('[0,0][50,50]', clickable='true', text='Edit'),
               clickable='true', resource_id='app:id/row')
    below = node('[0,50][100,200]', clickable='true', content_desc='Pay')
    assert issues(row + below) == []


def test_a_container_is_labelled_by_its_descendants():
    assert issues(node('[0,0][9,9]', node('[0,0][9,9]', content_desc='Blue color'), clickable='true')) == []


@pytest.mark.parametrize('body, expected', [
    (node('[5,5][5,9]', text='x'), 'zero size'),
    (node('[0,190][100,201]', text='x'), 'outside the screen'),
    (node('[-1,0][10,10]', text='x'), 'outside the screen'),
    (node('[0,0][10,10]', clickable='true'), 'clickable without'),
    (node('[0,0][10,10]', clickable='true', text='a') + node('[9,9][20,20]', clickable='true', text='b'),
     'overlapping clickable controls'),
])
def test_each_problem_is_reported_once(body, expected):
    found = issues(body)
    assert len(found) == 1 and found[0].startswith(expected), found


def test_hidden_elements_are_ignored():
    assert issues(node('[0,0][0,0]', displayed='false', clickable='true')) == []


def test_hidden_subtrees_neither_report_nor_label():
    hidden = node('[0,0][9,9]', node('[0,190][200,300]', text='Secret', clickable='true'), displayed='false')
    assert issues(hidden) == []
    button = node('[20,0][29,9]', node('[20,0][29,9]', node('[20,0][29,9]', text='Pay'), displayed='false'),
                  clickable='true')
    found = issues(button)
    assert len(found) == 1 and found[0].startswith('clickable without'), found
    xml = screen(node('[0,0][9,9]', hidden, resource_id='app:id/box'))
    assert control_label(xml, 'box') == ''
    assert control_label(screen(node('[0,0][9,9]', node('[0,0][9,9]', resource_id='app:id/gone'),
                                     displayed='false')), 'gone') is None


@pytest.mark.parametrize('bounds', ['', 'not bounds'])
def test_a_visible_clickable_without_parsable_bounds_still_needs_a_label(bounds):
    found = issues(node(bounds, clickable='true'))
    assert len(found) == 1 and found[0].startswith('clickable without'), found
    assert issues(node(bounds, clickable='true', text='OK')) == []


def test_control_label():
    xml = screen(node('[0,0][9,9]', node('[0,0][9,9]', text='Cash'), resource_id='app:id/spinner')
                 + node('[0,9][9,18]', resource_id='app:id/fab') + node('[0,18][9,27]', content_desc='Menu'))
    assert control_label(xml, 'spinner') == 'Cash'
    assert control_label(xml, 'app:id/fab') == ''
    assert control_label(xml, 'Menu') == 'Menu'
    assert control_label(xml, 'absent') is None


def test_screen_size_reads_the_png_header():
    assert screen_size(b'\x89PNG\r\n\x1a\n' + struct.pack('>I4sII', 13, b'IHDR', 1080, 2340)) == (1080, 2340)


class Driver:
    def __init__(self, refuse=False):
        self.calls, self.state, self.turned, self.refuse = [], 4, 'PORTRAIT', refuse

    def press_keycode(self, code):
        self.calls.append(('key', code))
        self.state = 3

    def activate_app(self, package):
        self.calls.append(('activate', package))
        self.state = 4

    def query_app_state(self, package):
        return self.state

    @property
    def orientation(self):
        return self.turned

    @orientation.setter
    def orientation(self, value):
        self.calls.append(('orientation', value))
        if self.refuse and value == 'LANDSCAPE':
            raise RuntimeError('refused')
        self.turned = value


def test_background_presses_home_then_activates():
    driver = Driver()
    interrupt(driver, 'any.app', 'background')
    assert driver.calls == [('key', 3), ('activate', 'any.app')]


def test_rotate_returns_to_the_original_orientation_even_when_refused():
    driver = Driver()
    interrupt(driver, 'any.app', 'rotate')
    assert [value for _, value in driver.calls] == ['LANDSCAPE', 'PORTRAIT']
    refusing = Driver(refuse=True)
    with pytest.raises(RuntimeError):
        interrupt(refusing, 'any.app', 'rotate')
    assert refusing.turned == 'PORTRAIT'


def test_unknown_interruption_is_an_error():
    with pytest.raises(ValueError):
        interrupt(Driver(), 'any.app', 'shake')
