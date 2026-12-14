"""Structured run evidence shared by the exploratory driver and the pytest suite.

Layout:  evidence/runs/<run_id>/{run.json, steps.jsonl, NNN-label.png, NNN-label.xml}
No model or network calls happen here.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / 'evidence' / 'runs'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def new_run_id(kind):
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + kind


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


def record(run, phase, action, *, result="DONE", test=None, locator=None,
           check=None, expected=None, actual=None, png=None, xml=None, label=None, **extra):
    """One step with its optional screenshot and hierarchy. Returns the step number."""
    seq = run.next_seq()
    evidence = run.capture(seq, label or action, png, xml)
    run.step(seq=seq, phase=phase, action=action, result=result, test=test,
             locator=locator, check=check, expected=expected, actual=actual,
             evidence=evidence, **extra)
    return seq


def save_summary(run, results):
    (run.dir / "summary.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
