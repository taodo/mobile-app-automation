"""Per-app settings: apps/<app_id>/app.json is the only place they live."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ('app_id', 'package', 'activity', 'apk', 'apk_sha256', 'appium_port', 'tests', 'default_suite', 'suites')


class SetupError(Exception):
    """Bad selection, configuration or APK: the runner stops with exit 2 and no verdict."""


def app_ids(root=ROOT):
    return sorted(p.parent.name for p in Path(root).glob('apps/*/app.json'))


def load(app_id, root=ROOT):
    if app_id not in app_ids(root):
        raise SetupError(f"Unknown app '{app_id}'. Available: {', '.join(app_ids(root))}")
    config = json.loads((Path(root) / 'apps' / app_id / 'app.json').read_text(encoding='utf-8-sig'))
    missing = [key for key in REQUIRED if key not in config]
    if missing:
        raise SetupError(f"apps/{app_id}/app.json is missing: {', '.join(missing)}")
    if config['app_id'] != app_id:
        raise SetupError(f"apps/{app_id}/app.json declares app_id '{config['app_id']}'")
    if config['default_suite'] not in config['suites'] or 'all' in config['suites']:
        raise SetupError(f"apps/{app_id}/app.json: default_suite must be a registered suite, "
                         "and 'all' is a reserved suite name")
    return config
