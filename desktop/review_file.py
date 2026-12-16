"""Load and update review.md through the workspace's existing review parser."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


_PARSE = (
    "import json, sys; from mda.review import parse; "
    "print(json.dumps(parse(sys.argv[1])))"
)


def parse_review(root, path):
    python = root / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise ValueError("Run workspace setup to create .venv.")
    result = subprocess.run(
        [str(python), "-c", _PARSE, str(path)],
        cwd=root, capture_output=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=12, check=False,
    )
    if result.returncode:
        raise ValueError("Review parser failed. Check workspace setup.")
    try:
        parsed = json.loads(result.stdout)
    except ValueError as exc:
        raise ValueError("Unexpected review parser output.") from exc
    if parsed["errors"]:
        raise ValueError("\n".join(parsed["errors"]))
    return parsed["cases"]


@dataclass(frozen=True)
class ReviewFile:
    root: Path
    path: Path
    original: bytes
    cases: list

    @classmethod
    def load(cls, root, app):
        path = root / "apps" / app / "review.md"
        if not path.is_file():
            raise ValueError("Run discovery to create case proposals.")
        original = path.read_bytes()
        cases = parse_review(root, path)
        if path.read_bytes() != original:
            raise ValueError("Review changed. Reload before editing.")
        if not cases:
            raise ValueError("Run discovery to create case proposals.")
        return cls(root, path, original, cases)

    def approve(self, index, checks, *, questions_resolved=False, persona="standard"):
        case = self.cases[index]
        if case["questions"] and not questions_resolved:
            raise ValueError("Resolve and confirm all questions before approval.")
        if not checks:
            raise ValueError("Add at least one expected result.")
        expectations = []
        for check, reference in checks:
            if re.search(r"[\r\n]", check) or " | " in check:
                raise ValueError("Each check needs a locator on one line.")
            if reference.startswith("PENDING "):
                reference = reference.removeprefix("PENDING ")
            if reference == "PENDING":
                reference = "QA"
            expectations.append(f"{check} | {reference}\n")
        candidate = self._replace_case(index, expectations, persona)
        with tempfile.TemporaryDirectory(dir=self.path.parent, prefix=".desktop-review-") as staging:
            updated = Path(staging) / "review.md"
            updated.write_bytes(candidate)
            parsed = parse_review(self.root, updated)
            approved = parsed[index]
            unchanged = parsed[:index] + parsed[index + 1:]
            originals = self.cases[:index] + self.cases[index + 1:]
            if (
                approved["id"] != case["id"] or approved["status"] != "approved"
                or approved.get("persona", "standard") != persona
                or approved["questions"] or not approved["expects"]
                or any(item["source"] == "PENDING" for item in approved["expects"])
                or len(unchanged) != len(originals)
                or any(
                    {k: v for k, v in new.items() if k != "line"}
                    != {k: v for k, v in old.items() if k != "line"}
                    for new, old in zip(unchanged, originals)
                )
            ):
                raise ValueError("Invalid review update.")
            if self.path.read_bytes() != self.original:
                raise ValueError("Review changed. Reload before editing.")
            os.replace(updated, self.path)

    def _replace_case(self, index, expectations, persona):
        lines = self.original.decode("utf-8").splitlines(keepends=True)
        start = self.cases[index]["line"] - 1
        end = self.cases[index + 1]["line"] - 1 if index + 1 < len(self.cases) else len(lines)
        newline = "\r\n" if lines[start].endswith("\r\n") else "\n"
        block = []
        comment = False
        insertion = 1
        for raw in lines[start:end]:
            line = raw.strip()
            if comment or line.startswith("<!--"):
                comment = "-->" not in line
            elif line.startswith(("expect ", "question:", "persona:")):
                continue
            elif line.startswith("status:"):
                raw = "status: approved" + newline
                if persona != "standard":
                    raw += f"persona: {persona}" + newline
                insertion = len(block) + 1
            elif line.startswith("step:"):
                insertion = len(block) + 1
            block.append(raw)
        if not block[insertion - 1].endswith(("\n", "\r")):
            block[insertion - 1] += newline
        block[insertion:insertion] = [line.rstrip("\n") + newline for line in expectations]
        return "".join(lines[:start] + block + lines[end:]).encode("utf-8")
