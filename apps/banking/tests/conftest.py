"""Banking adapter wiring; the lifecycle is shared (mda/testing.py)."""
import pytest

from mda.testing import app_hooks, app_session

pytest_configure, pytest_collection_finish, pytest_runtest_makereport, pytest_sessionfinish = app_hooks('banking')


@pytest.fixture
def bank(request):
    with app_session(request) as session:
        request.config.banking_run = session.run  # the suites build their BankingScreen with it
        yield session.driver
