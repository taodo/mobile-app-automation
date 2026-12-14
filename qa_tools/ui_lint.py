"""Offline Android XML UI Integrity, Accessibility, Locator-Health & Layout-Drift Linter.

Purely static post-processor over captured Appium/UiAutomator XML dumps
(`evidence/runs/<run_id>/*.xml` or individual `.xml` files).
Zero emulator, zero adb, zero Appium, zero AI/network calls.

Examples:
    python -m qa_tools.ui_lint --run evidence/runs/20261213T1532595730272Z-replay
    python -m qa_tools.ui_lint --run evidence/runs/<curr> --baseline evidence/runs/<base>
    python -m qa_tools.ui_lint --xml evidence/runs/.../001-check.xml --density 440
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_DENSITY = 440  # Pixel 5 AVD default (2.75 px/dp)
DEFAULT_MIN_TOUCH_DP = 48.0
DEFAULT_DRIFT_DP = 16.0
SEVERITY_RANK = {"INFO": 0, "WARN": 1, "ERROR": 2}

SYSTEM_CHROME_IDS = {
    "android:id/statusBarBackground",
    "android:id/navigationBarBackground",
}
SCROLL_CLASSES = (
    "ScrollView",
    "NestedScrollView",
    "HorizontalScrollView",
    "RecyclerView",
    "ListView",
    "GridView",
    "ViewPager",
)
COLLECTION_CLASSES = (
    "RecyclerView",
    "ListView",
    "GridView",
    "Spinner",
)
CRASH_PATTERNS = (
    "keeps stopping",
    "isn't responding",
    "has stopped",
    "close app",
)
BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


class LintError(Exception):
    """Bad CLI invocation or unreadable input (exit 2)."""


@dataclass(frozen=True)
class Rect:
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)

    def intersection(self, other: Rect) -> Rect | None:
        ix1 = max(self.x1, other.x1)
        iy1 = max(self.y1, other.y1)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        if ix2 <= ix1 or iy2 <= iy1:
            return None
        return Rect(ix1, iy1, ix2, iy2)

    def to_str(self) -> str:
        return f"[{self.x1},{self.y1}][{self.x2},{self.y2}]"


@dataclass
class NodeInfo:
    idx: int
    elem: ET.Element
    parent_idx: int | None
    ancestors: frozenset[int]
    package: str
    cls: str
    resource_id: str
    text: str
    content_desc: str
    hint: str
    tooltip: str
    clickable: bool
    enabled: bool
    displayed: bool
    scrollable: bool
    window_id: str
    bounds: Rect | None
    scroll_ancestor_bounds: Rect | None
    in_collection: bool
    drawer_branch: tuple[int, int] | None  # (drawer_node_idx, direct_child_idx)
    has_label_in_subtree: bool = False

    @property
    def short_id(self) -> str:
        if ":id/" in self.resource_id:
            return self.resource_id.split(":id/", 1)[1]
        if self.resource_id:
            return self.resource_id
        cls_short = self.cls.rsplit(".", 1)[-1]
        label = (self.content_desc or self.text or self.tooltip).strip()
        if label:
            clipped = label[:24] + ("…" if len(label) > 24 else "")
            return f'{cls_short}["{clipped}"]'
        return cls_short


@dataclass
class LintIssue:
    severity: str  # ERROR | WARN | INFO
    rule: str
    xml_file: str
    element: str
    bounds: str
    message: str
    screen_sig: str
    test: str | None = None
    step_seq: int | None = None
    details: dict[str, Any] = field(default_factory=dict)


# ---------- XML Parsing ----------
def parse_bounds(raw: str | None) -> Rect | None:
    if not raw:
        return None
    m = BOUNDS_RE.fullmatch(raw.strip())
    if not m:
        return None
    return Rect(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))


def _is_class(cls_name: str, suffixes: tuple[str, ...]) -> bool:
    short = cls_name.rsplit(".", 1)[-1]
    return any(short.endswith(s) for s in suffixes)


def parse_hierarchy(xml_text: str) -> tuple[Rect, list[NodeInfo], str]:
    """Parse an Appium/UiAutomator XML hierarchy into structured nodes, screen bounds, and screen signature."""
    root = ET.fromstring(xml_text)
    nodes: list[NodeInfo] = []
    screen_rect: Rect | None = None

    def walk(
        elem: ET.Element,
        parent_idx: int | None,
        ancestors: frozenset[int],
        scroll_bounds: Rect | None,
        in_collection: bool,
        drawer_branch: tuple[int, int] | None,
        drawer_parent_idx: int | None,
    ) -> bool:
        nonlocal screen_rect
        tag = elem.tag
        if tag == "hierarchy":
            for child in elem:
                walk(child, None, frozenset(), None, False, None, None)
            return False

        idx = len(nodes)
        a = elem.attrib
        pkg = a.get("package", "")
        cls = a.get("class") or tag
        rid = a.get("resource-id", "")
        text = a.get("text", "")
        desc = a.get("content-desc", "")
        hint = a.get("hint", "")
        tooltip = a.get("tooltip-text", "")
        clickable = a.get("clickable") == "true"
        enabled = a.get("enabled", "true") == "true"
        displayed = a.get("displayed", "true") == "true"
        scrollable = a.get("scrollable") == "true"
        window_id = a.get("window-id", "")
        bounds = parse_bounds(a.get("bounds"))

        if screen_rect is None and bounds and bounds.area > 0:
            screen_rect = bounds

        my_drawer_branch = drawer_branch
        if drawer_parent_idx is not None and my_drawer_branch is None:
            my_drawer_branch = (drawer_parent_idx, idx)

        node = NodeInfo(
            idx=idx,
            elem=elem,
            parent_idx=parent_idx,
            ancestors=ancestors,
            package=pkg,
            cls=cls,
            resource_id=rid,
            text=text,
            content_desc=desc,
            hint=hint,
            tooltip=tooltip,
            clickable=clickable,
            enabled=enabled,
            displayed=displayed,
            scrollable=scrollable,
            window_id=window_id,
            bounds=bounds,
            scroll_ancestor_bounds=scroll_bounds,
            in_collection=in_collection,
            drawer_branch=my_drawer_branch,
        )
        nodes.append(node)

        child_ancestors = ancestors | {idx}
        child_scroll = bounds if (scrollable or _is_class(cls, SCROLL_CLASSES)) and bounds else scroll_bounds
        child_in_coll = (
            in_collection
            or a.get("is-collection") == "true"
            or a.get("is-collection-item") == "true"
            or _is_class(cls, COLLECTION_CLASSES)
        )
        is_drawer = cls.endswith("DrawerLayout")
        child_drawer_parent = idx if is_drawer else None

        own_label = bool(text.strip() or desc.strip() or hint.strip() or tooltip.strip())
        descendant_label = False
        for child in elem:
            if walk(
                child,
                idx,
                child_ancestors,
                child_scroll,
                child_in_coll,
                my_drawer_branch,
                child_drawer_parent,
            ):
                descendant_label = True

        node.has_label_in_subtree = own_label or descendant_label
        return node.has_label_in_subtree

    walk(root, None, frozenset(), None, False, None, None)

    if screen_rect is None:
        w = int(root.attrib.get("width", "1080") or 1080)
        h = int(root.attrib.get("height", "2340") or 2340)
        screen_rect = Rect(0, 0, w, h)

    # Compute a stable structural screen signature from unique displayed resource IDs
    sig_ids = sorted(
        {
            n.short_id
            for n in nodes
            if n.displayed and n.resource_id and n.resource_id not in SYSTEM_CHROME_IDS
        }
    )
    sig_hash = hashlib.sha256("|".join(sig_ids).encode("utf-8")).hexdigest()[:8]
    return screen_rect, nodes, sig_hash


def _is_scroll_edge_clipped(node: NodeInfo, tol: int = 3) -> bool:
    if not node.bounds or not node.scroll_ancestor_bounds:
        return False
    b, s = node.bounds, node.scroll_ancestor_bounds
    return (
        b.y1 <= s.y1 + tol
        or b.y2 >= s.y2 - tol
        or b.x1 <= s.x1 + tol
        or b.x2 >= s.x2 - tol
    )


def _is_system_chrome(node: NodeInfo) -> bool:
    return node.resource_id in SYSTEM_CHROME_IDS or node.package == "com.android.systemui"


def _px_to_dp(px: int, density: float) -> float:
    return round(px / (density / 160.0), 1)


# ---------- Core Linter ----------
def lint_xml_text(
    xml_text: str,
    xml_name: str,
    *,
    app_package: str | None = None,
    density: float = DEFAULT_DENSITY,
    min_touch_dp: float = DEFAULT_MIN_TOUCH_DP,
    test: str | None = None,
    step_seq: int | None = None,
) -> tuple[list[LintIssue], str, list[NodeInfo]]:
    screen_rect, nodes, screen_sig = parse_hierarchy(xml_text)
    issues: list[LintIssue] = []

    def add(severity: str, rule: str, node: NodeInfo | None, message: str, **details: Any) -> None:
        issues.append(
            LintIssue(
                severity=severity,
                rule=rule,
                xml_file=xml_name,
                element=node.short_id if node else "<screen>",
                bounds=node.bounds.to_str() if (node and node.bounds) else screen_rect.to_str(),
                message=message,
                screen_sig=screen_sig,
                test=test,
                step_seq=step_seq,
                details=details,
            )
        )

    # Rule 1: Foreign crash/ANR or system overlay blocking the app
    if app_package:
        foreign_crash_nodes = [
            n
            for n in nodes
            if n.displayed
            and n.package
            and n.package != app_package
            and n.package != "com.android.systemui"
            and any(pat in (n.text or "").lower() for pat in CRASH_PATTERNS)
        ]
        if foreign_crash_nodes:
            lead = foreign_crash_nodes[0]
            add(
                "ERROR",
                "FOREIGN_OVERLAY",
                lead,
                f"System crash/ANR dialog from package '{lead.package}' is covering '{app_package}': {lead.text!r}",
                foreign_package=lead.package,
                dialog_text=lead.text,
            )

    app_nodes = [
        n
        for n in nodes
        if n.displayed
        and not _is_system_chrome(n)
        and (not app_package or n.package == app_package)
    ]

    # Rule 2: Zero-area visible interactive or text-bearing elements
    for n in app_nodes:
        if n.bounds is None:
            continue
        if (n.clickable or n.text.strip()) and (n.bounds.width <= 0 or n.bounds.height <= 0):
            add(
                "ERROR",
                "ZERO_AREA_VISIBLE_CONTROL",
                n,
                f"Visible element `{n.short_id}` ({n.cls.rsplit('.', 1)[-1]}) has zero/negative area "
                f"({n.bounds.width}x{n.bounds.height}px).",
                width_px=n.bounds.width,
                height_px=n.bounds.height,
            )

    # Rule 3: Clipped or off-screen elements (excluding scroll-clipped children)
    for n in app_nodes:
        if not n.bounds or n.bounds.area == 0:
            continue
        if not (n.clickable or n.text.strip()):
            continue
        if n.scroll_ancestor_bounds is not None:
            continue
        tol = 4
        if (
            n.bounds.x1 < screen_rect.x1 - tol
            or n.bounds.y1 < screen_rect.y1 - tol
            or n.bounds.x2 > screen_rect.x2 + tol
            or n.bounds.y2 > screen_rect.y2 + tol
        ):
            add(
                "WARN",
                "CLIPPED_OR_OFFSCREEN",
                n,
                f"Element `{n.short_id}` extends outside screen bounds {screen_rect.to_str()}.",
                screen_bounds=screen_rect.to_str(),
            )

    # Rule 4: Small touch targets (< min_touch_dp)
    clickables = [n for n in app_nodes if n.clickable and n.enabled and n.bounds and n.bounds.area > 0]
    for n in clickables:
        assert n.bounds is not None
        if _is_scroll_edge_clipped(n):
            continue
        w_dp = _px_to_dp(n.bounds.width, density)
        h_dp = _px_to_dp(n.bounds.height, density)
        if w_dp < min_touch_dp - 0.5 or h_dp < min_touch_dp - 0.5:
            add(
                "WARN",
                "SMALL_TOUCH_TARGET",
                n,
                f"Clickable `{n.short_id}` is {w_dp}x{h_dp}dp ({n.bounds.width}x{n.bounds.height}px at "
                f"{int(density)}dpi), below {int(min_touch_dp)}dp minimum touch target.",
                width_dp=w_dp,
                height_dp=h_dp,
                width_px=n.bounds.width,
                height_px=n.bounds.height,
                density=density,
            )

    # Rule 5: Missing accessibility label on clickable controls
    for n in clickables:
        if not n.has_label_in_subtree:
            add(
                "WARN",
                "MISSING_ACCESSIBILITY_LABEL",
                n,
                f"Clickable `{n.short_id}` ({n.cls.rsplit('.', 1)[-1]}) has no text, content-desc, or hint "
                "on itself or any descendant.",
                widget_class=n.cls,
            )

    # Rule 6: Overlapping clickable controls (non-ancestor, same window, same drawer branch)
    for i, a in enumerate(clickables):
        assert a.bounds is not None
        for b in clickables[i + 1 :]:
            assert b.bounds is not None
            if a.idx in b.ancestors or b.idx in a.ancestors:
                continue
            if a.window_id and b.window_id and a.window_id != b.window_id:
                continue
            if (
                a.drawer_branch
                and b.drawer_branch
                and a.drawer_branch[0] == b.drawer_branch[0]
                and a.drawer_branch[1] != b.drawer_branch[1]
            ):
                continue  # open drawer overlapping background content pane
            inter = a.bounds.intersection(b.bounds)
            if not inter or inter.width <= 4 or inter.height <= 4:
                continue
            smaller = min(a.bounds.area, b.bounds.area)
            ratio = inter.area / smaller if smaller else 0.0
            if ratio > 0.15:
                add(
                    "ERROR" if ratio > 0.5 else "WARN",
                    "OVERLAPPING_CLICKABLES",
                    a,
                    f"Clickable `{a.short_id}` {a.bounds.to_str()} overlaps `{b.short_id}` "
                    f"{b.bounds.to_str()} by {int(ratio * 100)}%.",
                    other_element=b.short_id,
                    other_bounds=b.bounds.to_str(),
                    overlap_ratio=round(ratio, 3),
                )

    # Rule 7: Ambiguous duplicate resource-ids outside repeating collections
    id_counts: dict[str, list[NodeInfo]] = {}
    for n in app_nodes:
        if not n.resource_id or n.in_collection:
            continue
        if n.resource_id.startswith("android:id/"):
            continue
        id_counts.setdefault(n.resource_id, []).append(n)
    for rid, group in sorted(id_counts.items()):
        if len(group) > 1:
            add(
                "INFO",
                "AMBIGUOUS_RESOURCE_ID",
                group[0],
                f"Resource ID `{group[0].short_id}` appears {len(group)} times on screen outside a list "
                "(locating by ID alone is ambiguous).",
                count=len(group),
                all_bounds=[g.bounds.to_str() for g in group if g.bounds],
            )

    return issues, screen_sig, nodes


# ---------- Run Loader & Layout Drift ----------
def _read_run_context(run_dir: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    meta_path = run_dir / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    file_to_step: dict[str, dict[str, Any]] = {}
    steps_path = run_dir / "steps.jsonl"
    if steps_path.is_file():
        for raw in steps_path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            try:
                step = json.loads(raw)
            except ValueError:
                continue
            for ev in step.get("evidence") or []:
                if str(ev).endswith(".xml"):
                    file_to_step[str(ev)] = step
    return meta, file_to_step


def _detect_density(meta: dict[str, Any], override: float | None) -> float:
    if override is not None:
        return override
    dev = meta.get("device") or {}
    raw = dev.get("deviceScreenDensity") or dev.get("density")
    if raw:
        try:
            val = float(str(raw).strip())
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_DENSITY


def _unique_element_bounds(nodes: list[NodeInfo], app_package: str | None) -> dict[str, Rect]:
    """Map uniquely occurring displayed resource-ids on a screen to their bounds."""
    buckets: dict[str, list[Rect]] = {}
    for n in nodes:
        if not n.displayed or not n.bounds or not n.resource_id or n.in_collection:
            continue
        if _is_system_chrome(n) or n.resource_id.startswith("android:id/"):
            continue
        if app_package and n.package != app_package:
            continue
        buckets.setdefault(n.short_id, []).append(n.bounds)
    return {rid: rects[0] for rid, rects in buckets.items() if len(rects) == 1}


def compare_layout_drift(
    current_screens: dict[str, tuple[str, str, dict[str, Rect]]],
    baseline_screens: dict[str, tuple[str, str, dict[str, Rect]]],
    *,
    density: float = DEFAULT_DENSITY,
    drift_dp: float = DEFAULT_DRIFT_DP,
) -> list[dict[str, Any]]:
    """Compare matched screens between baseline and current runs for bounds shifts or vanished IDs."""
    drifts: list[dict[str, Any]] = []
    for key in sorted(set(current_screens) & set(baseline_screens)):
        curr_xml, curr_sig, curr_map = current_screens[key]
        base_xml, base_sig, base_map = baseline_screens[key]
        for rid in sorted(set(curr_map) & set(base_map)):
            cb, bb = curr_map[rid], base_map[rid]
            dx = _px_to_dp(abs(cb.x1 - bb.x1), density)
            dy = _px_to_dp(abs(cb.y1 - bb.y1), density)
            dw = _px_to_dp(abs(cb.width - bb.width), density)
            dh = _px_to_dp(abs(cb.height - bb.height), density)
            max_delta = max(dx, dy, dw, dh)
            if max_delta >= drift_dp:
                drifts.append(
                    {
                        "type": "BOUNDS_SHIFT",
                        "screen_key": key,
                        "element": rid,
                        "max_delta_dp": max_delta,
                        "baseline_bounds": bb.to_str(),
                        "current_bounds": cb.to_str(),
                        "baseline_xml": base_xml,
                        "current_xml": curr_xml,
                    }
                )
        vanished = sorted(set(base_map) - set(curr_map))
        if vanished and curr_sig != base_sig:
            drifts.append(
                {
                    "type": "ELEMENTS_MISSING",
                    "screen_key": key,
                    "missing_elements": vanished,
                    "baseline_xml": base_xml,
                    "current_xml": curr_xml,
                }
            )
    return drifts


def lint_run(
    run_dir: Path,
    *,
    baseline_dir: Path | None = None,
    density_override: float | None = None,
    min_touch_dp: float = DEFAULT_MIN_TOUCH_DP,
    drift_dp: float = DEFAULT_DRIFT_DP,
) -> dict[str, Any]:
    run_dir = Path(run_dir).resolve()
    if not run_dir.is_dir():
        raise LintError(f"Run directory not found: {run_dir}")
    xml_files = sorted(run_dir.glob("*.xml"))
    if not xml_files:
        raise LintError(f"No .xml captures found in {run_dir}")

    meta, file_to_step = _read_run_context(run_dir)
    app_package = meta.get("package")
    density = _detect_density(meta, density_override)

    raw_issues: list[LintIssue] = []
    screen_index: dict[str, tuple[str, str, dict[str, Rect]]] = {}
    parse_errors: list[str] = []

    for xml_path in xml_files:
        step = file_to_step.get(xml_path.name, {})
        try:
            issues, sig, nodes = lint_xml_text(
                xml_path.read_text(encoding="utf-8", errors="replace"),
                xml_path.name,
                app_package=app_package,
                density=density,
                min_touch_dp=min_touch_dp,
                test=step.get("test"),
                step_seq=step.get("seq"),
            )
        except ET.ParseError as err:
            parse_errors.append(f"{xml_path.name}: {err}")
            continue
        raw_issues.extend(issues)
        key = (
            f"{step.get('test') or 'run'}|{step.get('check') or step.get('action') or sig}"
            if step
            else sig
        )
        screen_index.setdefault(key, (xml_path.name, sig, _unique_element_bounds(nodes, app_package)))

    # Deduplicate findings across repeated screenshots/screens of the same control
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for issue in raw_issues:
        gkey = (issue.rule, issue.element)
        if gkey not in grouped:
            grouped[gkey] = {
                "severity": issue.severity,
                "rule": issue.rule,
                "element": issue.element,
                "screen_sigs": [issue.screen_sig],
                "bounds": issue.bounds,
                "message": issue.message,
                "occurrences": 1,
                "sample_xml": issue.xml_file,
                "sample_test": issue.test,
                "sample_step_seq": issue.step_seq,
                "tests": [issue.test] if issue.test else [],
                "details": issue.details,
            }
        else:
            entry = grouped[gkey]
            entry["occurrences"] += 1
            if issue.screen_sig not in entry["screen_sigs"]:
                entry["screen_sigs"].append(issue.screen_sig)
            if SEVERITY_RANK[issue.severity] > SEVERITY_RANK[entry["severity"]]:
                entry["severity"] = issue.severity
            if issue.test and issue.test not in entry["tests"]:
                entry["tests"].append(issue.test)

    unique_issues = sorted(
        grouped.values(),
        key=lambda x: (-SEVERITY_RANK[x["severity"]], x["rule"], x["element"]),
    )

    drifts: list[dict[str, Any]] = []
    baseline_id: str | None = None
    if baseline_dir:
        bdir = Path(baseline_dir).resolve()
        if not bdir.is_dir():
            raise LintError(f"Baseline run directory not found: {bdir}")
        b_meta, b_steps = _read_run_context(bdir)
        baseline_id = b_meta.get("run_id") or bdir.name
        b_pkg = b_meta.get("package") or app_package
        b_index: dict[str, tuple[str, str, dict[str, Rect]]] = {}
        for xml_path in sorted(bdir.glob("*.xml")):
            step = b_steps.get(xml_path.name, {})
            try:
                _, b_nodes, b_sig = parse_hierarchy(
                    xml_path.read_text(encoding="utf-8", errors="replace")
                )
            except ET.ParseError:
                continue
            key = (
                f"{step.get('test') or 'run'}|{step.get('check') or step.get('action') or b_sig}"
                if step
                else b_sig
            )
            b_index.setdefault(key, (xml_path.name, b_sig, _unique_element_bounds(b_nodes, b_pkg)))
        drifts = compare_layout_drift(screen_index, b_index, density=density, drift_dp=drift_dp)

    by_severity = {s: sum(1 for i in unique_issues if i["severity"] == s) for s in ("ERROR", "WARN", "INFO")}
    by_rule: dict[str, int] = {}
    for i in unique_issues:
        by_rule[i["rule"]] = by_rule.get(i["rule"], 0) + 1

    return {
        "run_id": meta.get("run_id") or run_dir.name,
        "app_id": meta.get("app_id"),
        "package": app_package,
        "build": meta.get("build"),
        "xml_files_scanned": len(xml_files),
        "density_dpi": density,
        "min_touch_dp": min_touch_dp,
        "summary": {
            "unique_issues": len(unique_issues),
            "total_occurrences": len(raw_issues),
            "by_severity": by_severity,
            "by_rule": dict(sorted(by_rule.items())),
            "layout_drifts": len(drifts),
            "parse_errors": len(parse_errors),
        },
        "issues": unique_issues,
        "baseline_run_id": baseline_id,
        "layout_drifts": drifts,
        "parse_errors": parse_errors,
    }


def lint_single_xml(
    xml_path: Path,
    *,
    app_package: str | None = None,
    density: float = DEFAULT_DENSITY,
    min_touch_dp: float = DEFAULT_MIN_TOUCH_DP,
) -> dict[str, Any]:
    path = Path(xml_path).resolve()
    if not path.is_file():
        raise LintError(f"XML file not found: {path}")
    issues, sig, _ = lint_xml_text(
        path.read_text(encoding="utf-8", errors="replace"),
        path.name,
        app_package=app_package,
        density=density,
        min_touch_dp=min_touch_dp,
    )
    items = [
        {
            "severity": i.severity,
            "rule": i.rule,
            "element": i.element,
            "screen_sigs": [sig],
            "bounds": i.bounds,
            "message": i.message,
            "occurrences": 1,
            "sample_xml": i.xml_file,
            "sample_test": None,
            "sample_step_seq": None,
            "tests": [],
            "details": i.details,
        }
        for i in sorted(issues, key=lambda x: (-SEVERITY_RANK[x.severity], x.rule, x.element))
    ]
    by_severity = {s: sum(1 for i in items if i["severity"] == s) for s in ("ERROR", "WARN", "INFO")}
    by_rule: dict[str, int] = {}
    for i in items:
        by_rule[i["rule"]] = by_rule.get(i["rule"], 0) + 1
    return {
        "run_id": path.name,
        "app_id": None,
        "package": app_package,
        "build": None,
        "xml_files_scanned": 1,
        "density_dpi": density,
        "min_touch_dp": min_touch_dp,
        "summary": {
            "unique_issues": len(items),
            "total_occurrences": len(items),
            "by_severity": by_severity,
            "by_rule": dict(sorted(by_rule.items())),
            "layout_drifts": 0,
            "parse_errors": 0,
        },
        "issues": items,
        "baseline_run_id": None,
        "layout_drifts": [],
        "parse_errors": [],
    }


def render_markdown(report: dict[str, Any], min_severity: str = "WARN") -> str:
    min_rank = SEVERITY_RANK[min_severity.upper()]
    s = report["summary"]
    sev = s["by_severity"]
    lines = [
        f"# UI Integrity Lint Report — `{report['run_id']}`",
        "",
        f"- **App / Package:** `{report['app_id'] or '-'} / {report['package'] or '-'}` "
        f"| **Build:** `{report['build'] or '-'}`",
        f"- **XML files scanned:** {report['xml_files_scanned']} "
        f"| **Density:** {int(report['density_dpi'])} dpi "
        f"| **Min touch target:** {int(report['min_touch_dp'])} dp",
        f"- **Unique issues:** **{s['unique_issues']}** ({s['total_occurrences']} total occurrences) — "
        f"**{sev['ERROR']} ERROR**, **{sev['WARN']} WARN**, **{sev['INFO']} INFO**",
    ]
    if s["by_rule"]:
        rule_str = ", ".join(f"`{k}`: {v}" for k, v in s["by_rule"].items())
        lines.append(f"- **By rule:** {rule_str}")
    if report.get("baseline_run_id"):
        lines.append(
            f"- **Layout drift vs `{report['baseline_run_id']}`:** {s['layout_drifts']} drift(s)"
        )

    shown = [i for i in report["issues"] if SEVERITY_RANK[i["severity"]] >= min_rank]
    lines += ["", f"## Findings (severity >= {min_severity.upper()})", ""]
    if not shown:
        lines.append("No findings at or above the requested severity threshold.")
    else:
        lines += [
            "| Severity | Rule | Element | Hits (Screens) | Sample XML | Details |",
            "| --- | --- | --- | ---: | --- | --- |",
        ]
        for i in shown:
            msg = i["message"].replace("|", "\\|").replace("\n", " ")
            screens_n = len(i.get("screen_sigs") or [])
            hits = f"{i['occurrences']} ({screens_n})"
            lines.append(
                f"| **{i['severity']}** | `{i['rule']}` | `{i['element']}` | {hits} "
                f"| `{i['sample_xml']}` | {msg} |"
            )

    if report.get("layout_drifts"):
        lines += ["", "## Layout Drift", ""]
        lines += ["| Type | Screen | Element / Details | Baseline -> Current |", "| --- | --- | --- | --- |"]
        for d in report["layout_drifts"]:
            if d["type"] == "BOUNDS_SHIFT":
                lines.append(
                    f"| `{d['type']}` | `{d['screen_key']}` | `{d['element']}` ({d['max_delta_dp']}dp) "
                    f"| `{d['baseline_bounds']}` -> `{d['current_bounds']}` |"
                )
            else:
                lines.append(
                    f"| `{d['type']}` | `{d['screen_key']}` | Missing: {', '.join(d['missing_elements'])} "
                    f"| `{d['baseline_xml']}` -> `{d['current_xml']}` |"
                )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline Android XML UI Integrity, Accessibility, and Layout-Drift Linter."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--run", help="Run folder under evidence/runs/<run_id>")
    target.add_argument("--xml", help="Single captured XML hierarchy file")
    parser.add_argument("--baseline", help="Optional older run folder for layout drift comparison")
    parser.add_argument("--package", help="App package override (auto-read from run.json when --run is used)")
    parser.add_argument("--density", type=float, help=f"Screen density in DPI (default {DEFAULT_DENSITY})")
    parser.add_argument("--min-touch-dp", type=float, default=DEFAULT_MIN_TOUCH_DP)
    parser.add_argument("--drift-dp", type=float, default=DEFAULT_DRIFT_DP)
    parser.add_argument(
        "--severity",
        choices=("info", "warn", "error"),
        default="warn",
        help="Minimum severity printed in Markdown summary (default: warn)",
    )
    parser.add_argument("--json-out", help="Write full JSON report (all severities) to this path")
    parser.add_argument("--md-out", help="Write Markdown report to this path")
    parser.add_argument("--fail-on-error", action="store_true", help="Exit 1 if any ERROR findings exist")
    args = parser.parse_args(argv)

    try:
        if args.run:
            report = lint_run(
                Path(args.run),
                baseline_dir=Path(args.baseline) if args.baseline else None,
                density_override=args.density,
                min_touch_dp=args.min_touch_dp,
                drift_dp=args.drift_dp,
            )
        else:
            if args.baseline:
                raise LintError("--baseline requires --run, not --xml.")
            report = lint_single_xml(
                Path(args.xml),
                app_package=args.package,
                density=args.density if args.density is not None else DEFAULT_DENSITY,
                min_touch_dp=args.min_touch_dp,
            )
        md = render_markdown(report, min_severity=args.severity.upper())
        if args.json_out:
            out = Path(args.json_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.md_out:
            out = Path(args.md_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(md, encoding="utf-8")
        print(md)
    except (LintError, OSError, ValueError, ET.ParseError) as err:
        print(f"UI LINT ERROR: {err}", file=sys.stderr)
        return 2

    if args.fail_on_error and report["summary"]["by_severity"]["ERROR"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
