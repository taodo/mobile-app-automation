"""Local Desktop input adapter. Only the workspace interpreter needs document libraries."""
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from mda import rules
from mda.config import ROOT, SetupError, load
from mda.steps import load_data


def extract(path):
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            yield "Line", number, line
    elif suffix == ".docx":
        from defusedxml import ElementTree
        with ZipFile(path) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 16 * 1024 * 1024:
                raise ValueError("The document XML exceeds 16 MB.")
            doc = ElementTree.fromstring(archive.read(info), forbid_dtd=True)
        for number, paragraph in enumerate(doc.iterfind(".//{*}p"), 1):
            text = "".join(node.text or "" for node in paragraph.iterfind(".//{*}t"))
            yield "Paragraph", number, " ".join(text.splitlines())
    elif suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("Unlock the PDF before importing it.")
        for number, page in enumerate(reader.pages, 1):
            for line in (page.extract_text() or "").splitlines():
                yield "Page", number, line
    else:
        raise ValueError("Select a TXT, Markdown, PDF or DOCX file.")


def prepare_document(path):
    records = []
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    for kind, number, raw in extract(path):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if path.suffix.lower() == ".md":
            line = re.sub(r"^[-*+]\s+", "", line).replace("**", "")
        if not line.startswith("RULE "):
            if re.match(r"^[A-Za-z0-9_.-]+\s*:\s*\S", line):
                line = "RULE " + line
            else:
                line = f"RULE DOC-{digest}-{len(records)//2+1}: {line}"
        if not rules.LINE.fullmatch(line) or len(line) > 4096 or len(records) >= 500:
            raise ValueError(f"{kind} {number}: check rule syntax and limits (250 rules, 4096 characters each).")
        records.extend([f"# Source {kind} {number}", line])
    if not records:
        if path.suffix.lower() == ".pdf":
            raise ValueError("No selectable text found. For a scanned PDF, run OCR or supply a text file.")
        raise ValueError("No rules found. Use one rule per line or paragraph.")
    return "\n".join(records) + "\n"


def import_document(folder, path):
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Choose a document smaller than 16 MB.")
    content = prepare_document(path)
    target = folder / "rules" / (path.name + ".rules.txt")
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        if target.read_text(encoding="utf-8") != content:
            raise ValueError("A different revision already exists. Use a new document name.")
        return
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / target.name
        staged.write_text(content, encoding="utf-8")
        problems = rules.load([staged], None)["errors"]
        if problems:
            raise ValueError("\n".join(problems))
        # Windows rename refuses to replace a concurrent import.
        staged.rename(target)


def preview(folder):
    rows = []
    for path in rules.stored(folder / "rules"):
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        for number, line in enumerate(lines, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            item, error = rules.parse_line(line.strip())
            if error:
                raise ValueError(f"{path.name}:{number}: {error}")
            rows.append({**item, "file": path.name, "line": number,
                         "reference": rules.reference(path, lines, number),
                         "key": rules.selection_key(path.name, number, item)})
    return rows


def main():
    request = json.load(sys.stdin)
    load(request["app"])
    folder = ROOT / "apps" / request["app"]
    if "import" in request:
        import_document(folder, Path(request["import"]))
    if "data" in request:
        return load_data(Path(request["data"]))
    return preview(folder)


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except (OSError, SetupError, ValueError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
    except Exception:
        print("Cannot read document. Check its format and run workspace setup for the parsers.", file=sys.stderr)
        sys.exit(2)
