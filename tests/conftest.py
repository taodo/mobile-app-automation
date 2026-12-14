"""Sauce Labs adapter wiring; the lifecycle is shared (mda/testing.py)."""
import pytest

from apps.saucelabs.pages import App
from mda.testing import app_hooks, app_session

pytest_configure, pytest_collection_finish, pytest_runtest_makereport, pytest_sessionfinish = app_hooks('saucelabs')


@pytest.fixture
def app(request):
    with app_session(request) as session:
        helper = App(session.driver, session.adb, session.run, session.test, session.knowledge, session.build_key)
        helper.on_catalog()
        yield helper
