"""QA rules file: one `RULE <ID> [topic=x] [build=y]: text` per line, build scope and conflicts."""
import hashlib
import json
import re
from pathlib import Path

LINE = re.compile(r'^RULE\s+([A-Za-z0-9_.-]+)((?:\s+\w+=[^\s:]+)*)\s*:\s*(\S.*)$')
ATTRIBUTES = ('topic', 'build')


def stored(folder):
    """Read the same .txt rule files on Windows and other hosts."""
    return sorted(path for path in Path(folder).glob('*') if path.suffix.lower() == '.txt')


def build_version(build):
    return str(build or '').split(' (', 1)[0].strip()


def selection_key(name, number, rule):
    content = json.dumps([name, number, rule], sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


def reference(path, lines, number):
    if path.name.endswith(".rules.txt") and number > 1:
        match = re.fullmatch(r"# Source (Line|Page|Paragraph) (\d+)", lines[number - 2])
        if match:
            return f"{path.name[:-10]} · {match[1]} {match[2]}"
    return f"{path.name} · Line {number}"


def load(paths, build, selected=None):
    """{"rules": applicable rules, "conflicts": [...], "errors": ["file:line: message"]}.

    build is the APK versionName; a trailing " (versionCode)" is ignored.
    """
    version = build_version(build)
    rules, errors = [], []
    for path in map(Path, paths):
        try:
            lines = path.read_text(encoding='utf-8-sig').splitlines()
        except (OSError, UnicodeError) as error:
            errors.append(f'{path.name}:0: cannot read ({type(error).__name__})')
            continue
        for number, line in enumerate(lines, 1):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            rule, problem = parse_line(line)
            if problem:
                errors.append(f'{path.name}:{number}: {problem}')
            elif rule['build'] in (None, version):
                if selected is not None and selection_key(path.name, number, rule) not in selected:
                    continue
                if path.name.endswith('.rules.txt'):
                    rule['reference'] = reference(path, lines, number)
                rules.append({**rule, 'file': path.name, 'line': number})
    return {'rules': _unique(rules), 'conflicts': _conflicts(rules), 'errors': errors}


def build_dependent_ids(paths):
    """IDs whose meaning can depend on the build: a build-scoped rule shares their ID or their topic."""
    found = []
    for path in map(Path, paths):
        for line in path.read_text(encoding='utf-8-sig', errors='replace').splitlines():
            rule = parse_line(line.strip())[0]
            if rule:
                found.append(rule)
    ids = {r['id'] for r in found if r['build']}
    topics = {r['topic'] for r in found if r['build'] and r['topic']}
    return ids | {r['id'] for r in found if r['topic'] in topics}


def parse_line(line):
    match = LINE.match(line)
    if not match:
        return None, "expected 'RULE <ID> [topic=x] [build=y]: text'"  # never quote the line: it may hold data
    attributes = {}
    for pair in match[2].split():
        key, value = pair.split('=', 1)
        if key not in ATTRIBUTES or key in attributes:
            return None, 'unknown or repeated attribute (allowed once each: topic, build)'
        attributes[key] = value
    return {'id': match[1], 'text': match[3].strip(), 'topic': attributes.get('topic'),
            'build': attributes.get('build')}, None


def _unique(rules):
    """A rule repeated word for word counts once; different texts are all kept (they are a conflict)."""
    seen = {}
    for rule in rules:
        seen.setdefault((rule['id'], rule['text']), rule)
    return list(seen.values())


def _conflicts(rules):
    conflicts, seen = [], set()
    for index, first in enumerate(rules):
        for second in rules[index + 1:]:
            same_topic = first['topic'] and first['topic'] == second['topic']
            if first['text'] == second['text'] or not (same_topic or first['id'] == second['id']):
                continue
            key = frozenset((r['id'], r['text']) for r in (first, second))
            if key in seen:
                continue
            seen.add(key)
            quoted = ' vs '.join(f"{r['id']} ({r['file']}:{r['line']}) \"{r['text']}\"" for r in (first, second))
            conflicts.append({'rules': [first['id'], second['id']],
                              'question': f'Rules disagree: {quoted}. Which one applies?'})
    return conflicts
