"""Assemble importable CoreIOT assets into coreiot/exports/ with a manifest.

    python coreiot/tools/build_exports.py          # rewrite coreiot/exports/
    python coreiot/tools/build_exports.py --check  # fail if exports differ from their sources

Sources stay where the tests and docs reference them; exports are byte-identical
copies grouped by CoreIOT import location. Every asset is checked for secrets:
only ${placeholder} identifiers are allowed for tenant UUIDs, users and tokens.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPORTS = ROOT / "coreiot" / "exports"

# (export path, source path, how to import it)
ASSETS = [
    ("device-profiles/smart-classroom.device-profile.json", "coreiot/platform/smart-classroom.device-profile.json",
     "Profiles > Device profiles > + > Import, or POST /api/deviceProfile"),
    ("device-profiles/smart-classroom-minimal.device-profile.json", "coreiot/minimal/smart-classroom.device-profile.json",
     "POST /api/deviceProfile (sandbox profile)"),
    ("devices/smart-classroom.device.json", "coreiot/platform/smart-classroom.device.json",
     "POST /api/device after replacing ${deviceProfile.id} and ${deviceName}"),
    ("devices/smart-classroom-minimal.device.json", "coreiot/minimal/smart-classroom.device.json",
     "POST /api/device after replacing ${deviceProfile.id} and ${deviceName}"),
    ("widgets/smart-classroom-command-control.widget.json", "coreiot/widgets/smart-classroom-command-control.widget.json",
     "Resources > Widgets library > + > Import widget (import BEFORE the dashboards that use it)"),
    ("dashboards/smart-classroom-humidity.dashboard.json", "coreiot/minimal/smart-classroom-humidity.dashboard.json",
     "Dashboards > + > Import dashboard; bind alias Classroom to the device"),
    ("dashboards/smart-classroom-temp-humidity.dashboard.json", "coreiot/minimal/smart-classroom-temp-humidity.dashboard.json",
     "Dashboards > + > Import dashboard; bind alias Classroom to the device"),
    ("dashboards/smart-classroom-physical.dashboard.json", "coreiot/platform/smart-classroom-expanded.dashboard.json",
     "Dashboards > + > Import dashboard; alias resolves classroom-01"),
    ("dashboards/smart-classroom-sandbox.dashboard.json", "coreiot/platform/smart-classroom.dashboard.json",
     "Dashboards > + > Import dashboard; bind alias Classroom to the sandbox device"),
    ("dashboards/smart-classroom-public.dashboard.json", "coreiot/platform/smart-classroom-public.dashboard.json",
     "Dashboards > + > Import dashboard; bind only to classroom-public"),
    ("rulechains/smart-classroom-humidity.rulechain.json", "coreiot/minimal/smart-classroom-humidity.rulechain.json",
     "Rule chains > + > Import rule chain; attach after Root chain Save Timeseries > Success"),
    ("attributes/server-attributes.example.json", "coreiot/minimal/server-attributes.example.json",
     "Device > Attributes > Server attributes (typed values), or POST .../attributes/SERVER_SCOPE"),
    ("notifications/high-humidity.notification-target.json", "coreiot/minimal/high-humidity.notification-target.json",
     "POST /api/notification/target after replacing ${demoUserId}"),
    ("notifications/high-humidity.notification-template.json", "coreiot/minimal/high-humidity.notification-template.json",
     "POST /api/notification/template"),
    ("notifications/high-humidity.notification-rule.json", "coreiot/minimal/high-humidity.notification-rule.json",
     "POST /api/notification/rule after replacing ${notificationTemplateId} and ${notificationTargetId}; saved disabled"),
    ("platform/coreiot-api.subset.json", "coreiot/exports/platform/coreiot-api.subset.json",
     "Reference only: CoreIOT 4.2.0PE OpenAPI facts the assets are validated against"),
]

SECRET_PATTERNS = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),          # e-mail address
    re.compile(r"(?i)\"(access_?token|token|password|credentialsId)\"\s*:\s*\"[^$\"][^\"]+\""),
    re.compile(r"(?i)https?://[^\"\s]*/api/v1/[A-Za-z0-9]{12,}"),            # device URL with token
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
# Tenant entity IDs must stay placeholders in the assets that reference them.
PLACEHOLDER_FIELDS = {
    "notifications/high-humidity.notification-target.json": ["${demoUserId}"],
    "notifications/high-humidity.notification-rule.json": ["${notificationTemplateId}", "${notificationTargetId}"],
    "devices/smart-classroom.device.json": ["${deviceProfile.id}"],
}


def normalise(data: bytes) -> bytes:
    """CRLF -> LF, so Windows (autocrlf) and Linux checkouts hash identically."""
    return data.replace(bytes([13, 10]), bytes([10]))


def secret_findings(name: str, text: str) -> list[str]:
    findings = [f"{name}: matches {pattern.pattern[:40]}" for pattern in SECRET_PATTERNS if pattern.search(text)]
    for placeholder in PLACEHOLDER_FIELDS.get(name, []):
        if placeholder not in text:
            findings.append(f"{name}: expected placeholder {placeholder}")
    return findings


def build(check: bool) -> list[str]:
    problems = []
    manifest = {"generatedBy": "coreiot/tools/build_exports.py", "platform": None, "assets": []}
    subset = json.loads((ROOT / "coreiot/exports/platform/coreiot-api.subset.json").read_text(encoding="utf-8"))
    manifest["platform"] = f"{subset['platform']} {subset['version']}"
    for target, source, how in ASSETS:
        # Normalise line endings so Windows (autocrlf) and Linux checkouts give the same hashes.
        data = normalise((ROOT / source).read_bytes())
        json.loads(data)  # every export must be valid JSON
        problems += secret_findings(target, data.decode("utf-8"))
        destination = EXPORTS / target
        if destination.resolve() != (ROOT / source).resolve():
            if check:
                if not destination.is_file() or normalise(destination.read_bytes()) != data:
                    problems.append(f"{target}: out of date with {source} (run build_exports.py)")
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
        manifest["assets"].append({"export": target, "source": source, "sha256": hashlib.sha256(data).hexdigest(),
                                   "import": how})
    encoded = json.dumps(manifest, indent=2) + "\n"
    manifest_path = EXPORTS / "MANIFEST.json"
    if check:
        if not manifest_path.is_file() or manifest_path.read_text(encoding="utf-8").replace("\r\n", "\n") != encoded:
            problems.append("MANIFEST.json: out of date (run build_exports.py)")
    else:
        manifest_path.write_text(encoded, encoding="utf-8")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="verify instead of writing")
    args = parser.parse_args(argv)
    problems = build(args.check)
    for problem in problems:
        print(f"PROBLEM: {problem}", file=sys.stderr)
    if not problems:
        print(f"{'verified' if args.check else 'wrote'} {len(ASSETS)} assets in {EXPORTS.relative_to(ROOT)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
