"""Structured run evidence shared by the exploratory driver and the pytest suite.

Layout:  evidence/runs/<run_id>/{run.json, steps.jsonl, NNN-label.png, NNN-label.xml}
No model or network calls happen here.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / 'evidence' / 'runs'
APK = ROOT / 'apk' / 'mda-2.2.0-25.apk'
PACKAGE = 'com.saucelabs.mydemoapp.android'
ACTIVITY = 'com.saucelabs.mydemoapp.android.view.activities.SplashActivity'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def new_run_id(kind):
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + kind


def apk_sha256():
    return hashlib.sha256(APK.read_bytes()).hexdigest()


class Run:
    def __init__(self, run_id, path=None):
        self.id = run_id
        self.dir = Path(path) if path else RUNS / run_id
        self.dir.mkdir(parents=True, exist_ok=True)

    def read_meta(self):
        f = self.dir / 'run.json'
        return json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}

    def meta(self, **fields):
        data = {**self.read_meta(), 'run_id': self.id, **fields}
        (self.dir / 'run.json').write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
        return data

    def next_seq(self):
        f = self.dir / 'steps.jsonl'
        return sum(1 for _ in f.open(encoding='utf-8')) + 1 if f.exists() else 1

    def capture(self, seq, label, png=None, xml=None):
        stem = f"{seq:03d}-{re.sub(r'[^A-Za-z0-9_-]+', '-', label)[:60]}"
        files = []
        if png is not None:
            (self.dir / f'{stem}.png').write_bytes(png)
            files.append(f'{stem}.png')
        if xml is not None:
            (self.dir / f'{stem}.xml').write_text(xml, encoding='utf-8')
            files.append(f'{stem}.xml')
        return files

    def step(self, **row):
        row = {'ts': now(), 'run_id': self.id, 'seq': row.pop('seq', None) or self.next_seq(), **row}
        with (self.dir / 'steps.jsonl').open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + '\n')
        return row
