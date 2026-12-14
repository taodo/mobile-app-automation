"""Offline APK Pre-Flight, Upgrade Diff & Locator Breakage Predictor.

Purely static analysis using Android SDK build-tools (`aapt2`, `apksigner`) and
read-only inputs (`apps/<app>/app.json`, `memory/<app>/knowledge.json`).
Requires no emulator, no adb, no Appium, and no AI/network calls.

Examples:
    python -m qa_tools.apk_preflight --app saucelabs --new apk/saucelabs-2.3.0/mda-2.3.0-27.apk
    python -m qa_tools.apk_preflight --app banking --new apk/banking/bank-app-demo-1.1-2.apk
    python -m qa_tools.apk_preflight --old apk/saucelabs-2.0.0/mda-2.0.0-21.apk --new apk/mda-2.2.0-25.apk
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET_API = 33
DEFAULT_TARGET_ABI = "x86_64"


class PreflightError(Exception):
    """Invalid input file, missing tool, or bad CLI arguments (exit 2)."""


@dataclass
class Finding:
    severity: str  # BLOCKER | WARN | INFO
    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ApkProfile:
    path: str
    sha256: str
    size_bytes: int
    package: str
    version_name: str
    version_code: int
    min_sdk: int
    target_sdk: int | None
    launchable_activity: str | None
    abis: list[str]
    permissions: list[str]
    signers: list[dict[str, str]]
    signer_warning: str | None
    resource_ids: list[str]
    activities: list[str]

    @property
    def build_label(self) -> str:
        return f"{self.version_name} ({self.version_code})"


# ---------- SDK tool discovery ----------
def find_sdk(sdk_root: Path | None = None) -> Path:
    if sdk_root:
        return Path(sdk_root)
    env_home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    return Path(env_home) if env_home else Path(r"D:\Android\Sdk")


def _version_sort_key(path: Path) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", path.parent.name)]


def find_build_tool(name: str, sdk_root: Path | None = None) -> Path | None:
    sdk = find_sdk(sdk_root)
    candidates = sorted(sdk.glob(f"build-tools/*/{name}"), key=_version_sort_key)
    return candidates[-1] if candidates else None


def find_aapt2(sdk_root: Path | None = None) -> Path:
    tool = find_build_tool("aapt2.exe", sdk_root) or find_build_tool("aapt2", sdk_root)
    if not tool:
        raise PreflightError(
            f"aapt2 not found under {find_sdk(sdk_root) / 'build-tools'}. Set ANDROID_HOME or run setup."
        )
    return tool


def find_apksigner(sdk_root: Path | None = None) -> Path | None:
    return find_build_tool("apksigner.bat", sdk_root) or find_build_tool("apksigner", sdk_root)


def _tool_env(root: Path = ROOT) -> dict[str, str]:
    env = dict(os.environ)
    jdk = root / ".tools" / "jdk"
    if jdk.is_dir() and not env.get("JAVA_HOME"):
        env["JAVA_HOME"] = str(jdk)
        env["PATH"] = f"{jdk / 'bin'};{env.get('PATH', '')}"
    return env


def sha256_file(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


# ---------- Parsers (pure functions for offline testing) ----------
def parse_badging(text: str) -> dict[str, Any]:
    pkg_match = re.search(
        r"^package:\s+name='([^']+)'\s+versionCode='(\d+)'\s+versionName='([^']*)'",
        text,
        re.M,
    )
    if not pkg_match:
        raise PreflightError("aapt2 dump badging reported no package identity.")
    min_sdk_match = re.search(r"^(?:minSdkVersion|sdkVersion):'(\d+)'", text, re.M)
    target_sdk_match = re.search(r"^targetSdkVersion:'(\d+)'", text, re.M)
    activity_match = re.search(r"^launchable-activity:\s+name='([^']+)'", text, re.M)

    abis: list[str] = []
    for line in re.findall(r"^native-code:(.*)$", text, re.M):
        for abi in re.findall(r"'([^']+)'", line):
            if abi not in abis:
                abis.append(abi)

    permissions = sorted(set(re.findall(r"^uses-permission:\s+name='([^']+)'", text, re.M)))
    return {
        "package": pkg_match.group(1),
        "version_code": int(pkg_match.group(2)),
        "version_name": pkg_match.group(3),
        "min_sdk": int(min_sdk_match.group(1)) if min_sdk_match else 1,
        "target_sdk": int(target_sdk_match.group(1)) if target_sdk_match else None,
        "launchable_activity": activity_match.group(1) if activity_match else None,
        "abis": abis,
        "permissions": permissions,
    }


def parse_resource_ids(text: str, package: str | None = None) -> list[str]:
    """Extract `id/<name>` entries from `aapt2 dump resources` output."""
    ids: set[str] = set()
    current_pkg: str | None = None
    for line in text.splitlines():
        pkg_hdr = re.match(r"^\s*Package\s+name=([^\s]+)", line)
        if pkg_hdr:
            current_pkg = pkg_hdr.group(1)
            continue
        if package and current_pkg and current_pkg != package:
            continue
        match = re.search(r"\bresource\s+0x[0-9a-fA-F]+\s+(?:[^:\s]+:)?id/([^\s]+)", line)
        if match:
            ids.add(match.group(1))
    return sorted(ids)


def parse_manifest_activities(xmltree_text: str, package: str) -> list[str]:
    """Extract activity names from `aapt2 dump xmltree --file AndroidManifest.xml`."""
    activities: set[str] = set()
    in_activity = False
    activity_indent = 0
    for line in xmltree_text.splitlines():
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if stripped.startswith("E: activity "):
            in_activity = True
            activity_indent = indent
            continue
        if in_activity and stripped.startswith("E: ") and indent <= activity_indent:
            in_activity = False
        if in_activity and "android:name" in stripped:
            m = re.search(r'"([^"]+)"', stripped)
            if m:
                name = m.group(1)
                if name.startswith("."):
                    name = package + name
                elif "." not in name:
                    name = f"{package}.{name}"
                activities.add(name)
    return sorted(activities)


def parse_signers(text: str) -> list[dict[str, str]]:
    """Parse `apksigner verify --print-certs` output into signer records."""
    by_index: dict[str, dict[str, str]] = {}
    for line in text.splitlines():
        m = re.match(
            r"^Signer #(\d+) certificate (DN|SHA-256 digest|SHA-1 digest):\s*(.+)$",
            line.strip(),
        )
        if not m:
            continue
        idx, kind, value = m.group(1), m.group(2), m.group(3).strip()
        entry = by_index.setdefault(idx, {"signer": idx})
        if kind == "DN":
            entry["dn"] = value
        elif kind == "SHA-256 digest":
            entry["sha256"] = value.lower()
        elif kind == "SHA-1 digest":
            entry["sha1"] = value.lower()
    return [by_index[k] for k in sorted(by_index, key=int)]


def extract_resource_id_refs(locator: str, package: str | None = None) -> list[str]:
    """Extract short resource-id names referenced by an Appium/Hermes locator string."""
    if not locator:
        return []
    found: set[str] = set()
    qualified = list(re.finditer(r"([A-Za-z0-9_.]+):id/([A-Za-z0-9_]+)", locator))
    if qualified:
        for m in qualified:
            pkg_part, name = m.group(1), m.group(2)
            if pkg_part == "android":
                continue  # system Android framework IDs (e.g. android:id/text1)
            if package and pkg_part != package:
                continue
            found.add(name)
        return sorted(found)
    # Handle bare `id=foo` or UiAutomator `resourceIdMatches(".*:id/foo")`
    bare = re.fullmatch(r"id=([A-Za-z0-9_]+)", locator.strip())
    if bare:
        found.add(bare.group(1))
    else:
        for m in re.finditer(r":id/([A-Za-z0-9_]+)", locator):
            found.add(m.group(1))
    return sorted(found)


def collect_known_locators(
    memory_path: Path | None, package: str | None = None
) -> tuple[dict[str, list[str]], list[dict[str, str]]]:
    """Read Hermes memory JSON (read-only) -> ({res_id: [actions]}, [screen_ready candidates])."""
    if not memory_path or not memory_path.is_file():
        return {}, []
    data = json.loads(memory_path.read_text(encoding="utf-8"))
    id_to_actions: dict[str, set[str]] = {}
    ready_candidates: list[dict[str, str]] = []
    seen_candidates: set[tuple[str, str]] = set()

    for build_data in (data.get("builds") or {}).values():
        for loc, info in (build_data.get("locators") or {}).items():
            actions = info.get("actions") or []
            for rid_name in extract_resource_id_refs(loc, package):
                id_to_actions.setdefault(rid_name, set()).update(actions or [loc])
        for cand in (build_data.get("candidates") or {}).values():
            if cand.get("type") != "screen_ready" or cand.get("status") == "ineffective":
                continue
            marker = cand.get("marker", "")
            for rid_name in extract_resource_id_refs(marker, package):
                key = (cand.get("id", ""), rid_name)
                if key not in seen_candidates:
                    seen_candidates.add(key)
                    ready_candidates.append(
                        {
                            "id": cand.get("id", ""),
                            "step": cand.get("step", ""),
                            "marker": marker,
                            "resource_id": rid_name,
                            "status": cand.get("status", ""),
                        }
                    )
    return {k: sorted(v) for k, v in sorted(id_to_actions.items())}, ready_candidates


# ---------- APK inspection ----------
def _run(cmd: list[str], timeout: int = 120, root: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=_tool_env(root),
    )


def inspect_apk(apk_path: str | Path, sdk_root: Path | None = None, root: Path = ROOT) -> ApkProfile:
    path = Path(apk_path).resolve()
    if not path.is_file():
        raise PreflightError(f"APK file not found: {path}")
    try:
        with zipfile.ZipFile(path) as zf:
            zf.getinfo("AndroidManifest.xml")
    except (zipfile.BadZipFile, KeyError):
        raise PreflightError(f"Not a valid APK (missing AndroidManifest.xml): {path}") from None

    aapt2 = find_aapt2(sdk_root)
    badging_proc = _run([str(aapt2), "dump", "badging", str(path)], root=root)
    if badging_proc.returncode != 0:
        raise PreflightError(f"aapt2 dump badging failed: {badging_proc.stderr.strip()[:400]}")
    meta = parse_badging(badging_proc.stdout)

    res_proc = _run([str(aapt2), "dump", "resources", str(path)], root=root)
    resource_ids = (
        parse_resource_ids(res_proc.stdout, meta["package"]) if res_proc.returncode == 0 else []
    )

    xml_proc = _run(
        [str(aapt2), "dump", "xmltree", "--file", "AndroidManifest.xml", str(path)],
        root=root,
    )
    activities = (
        parse_manifest_activities(xml_proc.stdout, meta["package"]) if xml_proc.returncode == 0 else []
    )

    signers: list[dict[str, str]] = []
    signer_warning: str | None = None
    apksigner = find_apksigner(sdk_root)
    if apksigner:
        cmd = ["cmd.exe", "/c", str(apksigner), "verify", "--print-certs", str(path)] if apksigner.suffix.lower() == ".bat" else [str(apksigner), "verify", "--print-certs", str(path)]
        sig_proc = _run(cmd, root=root)
        signers = parse_signers(sig_proc.stdout)
        if sig_proc.returncode != 0 and not signers:
            signer_warning = f"apksigner failed: {(sig_proc.stderr or sig_proc.stdout).strip()[:240]}"
    else:
        signer_warning = "apksigner not found in Android SDK build-tools; signer compatibility skipped."

    return ApkProfile(
        path=str(path),
        sha256=sha256_file(path),
        size_bytes=path.stat().st_size,
        package=meta["package"],
        version_name=meta["version_name"],
        version_code=meta["version_code"],
        min_sdk=meta["min_sdk"],
        target_sdk=meta["target_sdk"],
        launchable_activity=meta["launchable_activity"],
        abis=meta["abis"],
        permissions=meta["permissions"],
        signers=signers,
        signer_warning=signer_warning,
        resource_ids=resource_ids,
        activities=activities,
    )


# ---------- Analysis & Diff ----------
def load_app_config(app_id: str, root: Path = ROOT) -> dict[str, Any]:
    path = root / "apps" / app_id / "app.json"
    if not path.is_file():
        raise PreflightError(f"Unknown app '{app_id}' (missing {path}).")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evaluate_preflight(
    new_apk: ApkProfile,
    *,
    old_apk: ApkProfile | None = None,
    app_config: dict[str, Any] | None = None,
    known_locators: dict[str, list[str]] | None = None,
    ready_candidates: list[dict[str, str]] | None = None,
    target_api: int = DEFAULT_TARGET_API,
    target_abi: str = DEFAULT_TARGET_ABI,
) -> dict[str, Any]:
    findings: list[Finding] = []
    known_locators = known_locators or {}
    ready_candidates = ready_candidates or []

    # 1. App config identity & activity checks
    if app_config:
        expected_pkg = app_config.get("package")
        if expected_pkg and new_apk.package != expected_pkg:
            findings.append(
                Finding(
                    "BLOCKER",
                    "PACKAGE_MISMATCH",
                    f"APK package '{new_apk.package}' does not match app.json package '{expected_pkg}'.",
                    {"expected": expected_pkg, "actual": new_apk.package},
                )
            )
        expected_act = app_config.get("activity")
        if expected_act and new_apk.activities and expected_act not in new_apk.activities:
            findings.append(
                Finding(
                    "BLOCKER",
                    "CONFIGURED_ACTIVITY_MISSING",
                    f"Configured launch activity '{expected_act}' is not declared in the APK manifest.",
                    {
                        "expected": expected_act,
                        "launchable_activity": new_apk.launchable_activity,
                    },
                )
            )

    # 2. Target emulator SDK & ABI compatibility
    if new_apk.min_sdk > target_api:
        findings.append(
            Finding(
                "BLOCKER",
                "MIN_SDK_TOO_HIGH",
                f"APK requires API {new_apk.min_sdk}, but target emulator is API {target_api}.",
                {"min_sdk": new_apk.min_sdk, "target_api": target_api},
            )
        )
    if new_apk.abis and target_abi not in new_apk.abis:
        findings.append(
            Finding(
                "BLOCKER",
                "ABI_INCOMPATIBLE",
                f"APK native ABIs {new_apk.abis} do not include target emulator ABI '{target_abi}' "
                "(will fail with INSTALL_FAILED_NO_MATCHING_ABIS).",
                {"apk_abis": new_apk.abis, "target_abi": target_abi},
            )
        )
    if new_apk.signer_warning:
        findings.append(Finding("WARN", "SIGNER_UNVERIFIED", new_apk.signer_warning))

    # 3. Old vs New APK diff (upgrade compatibility + deltas)
    diff_summary: dict[str, Any] | None = None
    if old_apk:
        old_ids = set(old_apk.resource_ids)
        new_ids = set(new_apk.resource_ids)
        added_ids = sorted(new_ids - old_ids)
        removed_ids = sorted(old_ids - new_ids)
        added_perms = sorted(set(new_apk.permissions) - set(old_apk.permissions))
        removed_perms = sorted(set(old_apk.permissions) - set(new_apk.permissions))
        added_acts = sorted(set(new_apk.activities) - set(old_apk.activities))
        removed_acts = sorted(set(old_apk.activities) - set(new_apk.activities))

        old_certs = {s.get("sha256", "") for s in old_apk.signers if s.get("sha256")}
        new_certs = {s.get("sha256", "") for s in new_apk.signers if s.get("sha256")}
        signer_match: bool | None = (old_certs == new_certs) if (old_certs and new_certs) else None

        if new_apk.package != old_apk.package:
            findings.append(
                Finding(
                    "BLOCKER",
                    "DIFF_PACKAGE_MISMATCH",
                    f"Cannot compare/upgrade different packages: '{old_apk.package}' -> '{new_apk.package}'.",
                    {"old_package": old_apk.package, "new_package": new_apk.package},
                )
            )

        if new_apk.version_code > old_apk.version_code:
            direction = "upgrade"
        elif new_apk.version_code == old_apk.version_code:
            direction = "same_version"
            findings.append(
                Finding(
                    "WARN",
                    "SAME_VERSION_CODE",
                    f"versionCode is unchanged ({new_apk.version_code}); `-InstallMode upgrade` will reject this build.",
                    {"old_build": old_apk.build_label, "new_build": new_apk.build_label},
                )
            )
        else:
            direction = "downgrade"
            findings.append(
                Finding(
                    "BLOCKER",
                    "VERSION_DOWNGRADE",
                    f"New APK versionCode ({new_apk.version_code}) is lower than baseline ({old_apk.version_code}); "
                    "`adb install -r` will fail with VERSION_DOWNGRADE unless `-InstallMode fresh` is used.",
                    {"old_version_code": old_apk.version_code, "new_version_code": new_apk.version_code},
                )
            )

        if signer_match is False:
            findings.append(
                Finding(
                    "BLOCKER",
                    "SIGNER_MISMATCH",
                    "Signing certificate changed between baseline and new APK. In-place upgrade "
                    "(`-InstallMode upgrade` or `adb install -r`) will fail with "
                    "INSTALL_FAILED_UPDATE_INCOMPATIBLE; `-InstallMode fresh` is required (app data will be lost).",
                    {"old_certs": sorted(old_certs), "new_certs": sorted(new_certs)},
                )
            )
        elif signer_match is True and direction == "upgrade":
            findings.append(
                Finding(
                    "INFO",
                    "UPGRADE_COMPATIBLE",
                    f"In-place upgrade compatible: {old_apk.build_label} -> {new_apk.build_label} "
                    "with matching signing certificate.",
                )
            )

        if added_perms:
            findings.append(
                Finding(
                    "WARN",
                    "PERMISSIONS_ADDED",
                    f"New build adds {len(added_perms)} permission(s): {', '.join(added_perms)}. "
                    "Check for new runtime permission prompts.",
                    {"added_permissions": added_perms},
                )
            )

        diff_summary = {
            "direction": direction,
            "same_sha256": old_apk.sha256 == new_apk.sha256,
            "signer_match": signer_match,
            "in_place_upgrade_supported": bool(
                new_apk.package == old_apk.package
                and direction == "upgrade"
                and signer_match is True
            ),
            "size_delta_bytes": new_apk.size_bytes - old_apk.size_bytes,
            "resource_ids_added_count": len(added_ids),
            "resource_ids_removed_count": len(removed_ids),
            "resource_ids_added_sample": added_ids[:30],
            "resource_ids_removed_sample": removed_ids[:30],
            "permissions_added": added_perms,
            "permissions_removed": removed_perms,
            "activities_added": added_acts,
            "activities_removed": removed_acts,
        }

    # 4. Locator breakage prediction against Hermes memory
    new_id_set = set(new_apk.resource_ids)
    added_pool = (
        sorted(new_id_set - set(old_apk.resource_ids)) if old_apk else new_apk.resource_ids
    )
    missing_locators: list[dict[str, Any]] = []
    if new_id_set and known_locators:
        for rid_name, actions in known_locators.items():
            if rid_name not in new_id_set:
                suggestions = difflib.get_close_matches(rid_name, added_pool or new_apk.resource_ids, n=3, cutoff=0.5)
                if not suggestions and added_pool:
                    suggestions = difflib.get_close_matches(rid_name, new_apk.resource_ids, n=3, cutoff=0.5)
                entry = {
                    "resource_id": rid_name,
                    "used_by_actions": actions,
                    "suggested_replacements": suggestions,
                }
                missing_locators.append(entry)
                findings.append(
                    Finding(
                        "WARN",
                        "LOCATOR_ID_MISSING",
                        f"Known test locator `id/{rid_name}` (used by {', '.join(actions[:3])}) "
                        f"is missing from the new APK."
                        + (f" Closest IDs: {', '.join(suggestions)}." if suggestions else ""),
                        entry,
                    )
                )

    broken_candidates: list[dict[str, Any]] = []
    if new_id_set and ready_candidates:
        for cand in ready_candidates:
            if cand["resource_id"] not in new_id_set:
                broken_candidates.append(cand)
                findings.append(
                    Finding(
                        "WARN",
                        "HERMES_MARKER_MISSING",
                        f"Hermes screen_ready marker `{cand['marker']}` for step `{cand['step']}` "
                        f"({cand['id']}) is not present in the new APK.",
                        cand,
                    )
                )

    blockers = [f for f in findings if f.severity == "BLOCKER"]
    warnings = [f for f in findings if f.severity == "WARN"]
    verdict = "BLOCKED" if blockers else ("CAUTION" if warnings else "READY")

    return {
        "verdict": verdict,
        "target": {"api": target_api, "abi": target_abi},
        "app_id": app_config.get("app_id") if app_config else None,
        "new_apk": _public_apk_dict(new_apk),
        "old_apk": _public_apk_dict(old_apk) if old_apk else None,
        "diff": diff_summary,
        "locator_check": {
            "known_resource_ids_checked": len(known_locators),
            "missing_locators": missing_locators,
            "hermes_candidates_checked": len(ready_candidates),
            "broken_candidates": broken_candidates,
        },
        "summary": {
            "blockers": len(blockers),
            "warnings": len(warnings),
            "infos": sum(1 for f in findings if f.severity == "INFO"),
        },
        "findings": [asdict(f) for f in findings],
    }


def _public_apk_dict(profile: ApkProfile) -> dict[str, Any]:
    return {
        "path": profile.path,
        "sha256": profile.sha256,
        "size_bytes": profile.size_bytes,
        "package": profile.package,
        "build": profile.build_label,
        "version_name": profile.version_name,
        "version_code": profile.version_code,
        "min_sdk": profile.min_sdk,
        "target_sdk": profile.target_sdk,
        "launchable_activity": profile.launchable_activity,
        "abis": profile.abis or ["any (pure DEX)"],
        "permissions_count": len(profile.permissions),
        "resource_ids_count": len(profile.resource_ids),
        "activities_count": len(profile.activities),
        "signers": profile.signers,
    }


# ---------- Markdown / Terminal Formatting ----------
def render_markdown(report: dict[str, Any]) -> str:
    new = report["new_apk"]
    old = report["old_apk"]
    diff = report["diff"]
    loc = report["locator_check"]
    lines = [
        f"# APK Pre-Flight Report — {report['verdict']}",
        "",
        f"- **App:** `{report['app_id'] or new['package']}`",
        f"- **Target emulator:** API `{report['target']['api']}`, ABI `{report['target']['abi']}`",
        f"- **Candidate APK:** `{new['build']}` (`{new['sha256'][:12]}...`) — `{new['path']}`",
        f"- **ABIs:** {', '.join(new['abis'])} | **minSdk:** {new['min_sdk']} | **targetSdk:** {new['target_sdk']}",
        f"- **Resources:** {new['resource_ids_count']} `id/*` entries | **Activities:** {new['activities_count']}",
    ]
    if old and diff:
        signer_str = (
            "MATCH" if diff["signer_match"] is True
            else ("MISMATCH" if diff["signer_match"] is False else "UNKNOWN")
        )
        lines += [
            f"- **Baseline APK:** `{old['build']}` (`{old['sha256'][:12]}...`)",
            f"- **Upgrade check:** direction=`{diff['direction']}`, signer=`{signer_str}`, "
            f"in-place upgrade=`{'YES' if diff['in_place_upgrade_supported'] else 'NO'}`",
            f"- **Resource ID delta:** +{diff['resource_ids_added_count']} added / "
            f"-{diff['resource_ids_removed_count']} removed",
        ]
    lines += [
        f"- **Known locator check:** {loc['known_resource_ids_checked']} checked, "
        f"**{len(loc['missing_locators'])} missing**; "
        f"Hermes markers: {loc['hermes_candidates_checked']} checked, "
        f"**{len(loc['broken_candidates'])} broken**",
        "",
        "## Findings",
        "",
    ]
    if not report["findings"]:
        lines.append("No blockers or warnings detected.")
    else:
        lines += ["| Severity | Code | Message |", "| --- | --- | --- |"]
        for f in report["findings"]:
            msg = f["message"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| **{f['severity']}** | `{f['code']}` | {msg} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static APK pre-flight, upgrade compatibility diff, and locator breakage predictor."
    )
    parser.add_argument("--app", help="App ID from apps/<app>/app.json (optional)")
    parser.add_argument("--old", help="Baseline APK path (defaults to pinned APK in app.json when --app is set)")
    parser.add_argument("--new", "--apk", dest="new_apk", help="Candidate APK path to inspect")
    parser.add_argument("--target-api", type=int, default=DEFAULT_TARGET_API)
    parser.add_argument("--target-abi", default=DEFAULT_TARGET_ABI)
    parser.add_argument("--memory", help="Path to Hermes knowledge.json (auto-detected when --app is set)")
    parser.add_argument("--sdk", help="Android SDK root (defaults to ANDROID_HOME or D:\\Android\\Sdk)")
    parser.add_argument("--json-out", help="Write full JSON report to this path")
    parser.add_argument("--md-out", help="Write Markdown report to this path")
    parser.add_argument("--no-fail", action="store_true", help="Always exit 0 even if blockers are found")
    args = parser.parse_args(argv)

    try:
        app_config = load_app_config(args.app) if args.app else None
        old_path: Path | None = Path(args.old) if args.old else None
        new_path: Path | None = Path(args.new_apk) if args.new_apk else None

        if app_config:
            pinned = ROOT / app_config["apk"]
            if new_path is None:
                new_path = pinned
            elif old_path is None and new_path.resolve() != pinned.resolve():
                old_path = pinned

        if new_path is None:
            raise PreflightError("Provide --new/--apk <path> or --app <app_id>.")

        sdk_root = Path(args.sdk) if args.sdk else None
        new_profile = inspect_apk(new_path, sdk_root=sdk_root)
        old_profile = inspect_apk(old_path, sdk_root=sdk_root) if old_path else None

        mem_path = (
            Path(args.memory)
            if args.memory
            else (ROOT / "memory" / args.app / "knowledge.json" if args.app else None)
        )
        known_locators, candidates = collect_known_locators(mem_path, new_profile.package)

        report = evaluate_preflight(
            new_profile,
            old_apk=old_profile,
            app_config=app_config,
            known_locators=known_locators,
            ready_candidates=candidates,
            target_api=args.target_api,
            target_abi=args.target_abi,
        )
        md = render_markdown(report)
        if args.json_out:
            out = Path(args.json_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.md_out:
            out = Path(args.md_out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(md, encoding="utf-8")
        print(md)
    except (PreflightError, subprocess.SubprocessError, OSError, ValueError) as err:
        print(f"PREFLIGHT ERROR: {err}", file=sys.stderr)
        return 2

    if not args.no_fail and report["summary"]["blockers"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
