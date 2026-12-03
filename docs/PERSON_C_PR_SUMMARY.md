# Pull request plan: `feature/coreiot` → `main`

**Nothing has been committed or pushed.** The commands below are ready for Person C to run after review.

## Branch state (2026-12-03)

| Ref | Commit | Meaning |
| --- | --- | --- |
| `feature/coreiot` (local) | `9420db5` | Fast-forwarded from `8e24f1f` to Person A's tip (`origin/feature/yolobit-s3`). 9 commits ahead of `origin/feature/coreiot`, all authored by A or C, history unchanged |
| Working tree | 18 modified + 50 new files | Person C's CoreIOT work only: `coreiot/`, `tests/coreiot/`, `docs/`, `README.md`. **No file under `firmware/` or `gateway/` is modified** |
| `backup/person-c-wip-2026-12-03` (local) | `06dd10d` | Snapshot of the previous `integration/system-demo` working tree (72 files) |
| `stash@{0}` | — | The same tree as a stash on `integration/system-demo` |

`git merge-tree HEAD origin/main` predicts conflicts only in A's and B's files: `firmware/include/config.h`, `gateway/bridge.py`, `gateway/README.md` and `tests/gateway/test_gateway.py`. None of C's files conflict.

## Recommended PR order (keeps attribution and review scope clean)

1. **A** opens `feature/yolobit-s3 → main`. A resolves `config.h` (the `MOCK_MODE` line from `cb5c0a3`). **B** resolves `gateway/bridge.py` and its test by keeping the integration bridge's `expiresAt` deadline and adding B's AI hook (fixes [M3](COREIOT_INTEGRATION_CONTRACT.md#6-change-requests)).
2. **C** opens `feature/coreiot → main`. Once step 1 is merged, the diff is C's commits below only.

## Commit plan (run from the repository root; each step keeps the suites green)

```powershell
git switch feature/coreiot

git add coreiot/widgets tests/coreiot/command-control-widget.test.cjs coreiot/minimal/smart-classroom-humidity.dashboard.json coreiot/minimal/smart-classroom-temp-humidity.dashboard.json coreiot/platform/smart-classroom-expanded.dashboard.json coreiot/platform/smart-classroom.dashboard.json tests/coreiot/dashboard.test.cjs tests/coreiot/minimal-dashboard.test.cjs coreiot/minimal/DASHBOARD.md docs/evidence/person-c/command-widget-local-preview.html docs/evidence/person-c/command-widget-local-preview.png
git commit -m @'
feat(coreiot): show ACK-confirmed RPC command states on dashboards

Add the smart_classroom_command_control widget type (PENDING, CONFIRMED,
FAILED from the device ACK) to the four control dashboards, display
Person B's aiModel key and CoreIOT activity on the physical dashboard.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
'@

git add coreiot/simulator tests/coreiot/test_simulator_scenarios.py
git commit -m @'
feat(coreiot): add simulator humidity scenarios, failed ACKs, offline cycles and AI events

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
'@

git add coreiot/minimal/export-humidity-chain.cjs coreiot/minimal/smart-classroom-humidity.rulechain.json coreiot/minimal/high-humidity.notification-rule.json coreiot/minimal/high-humidity.notification-template.json tests/coreiot/minimal-notifications.test.cjs tests/coreiot/t12-t13-scenarios.test.cjs tests/coreiot/synthetic-pipeline.test.cjs
git commit -m @'
feat(coreiot): notify on humidity recovery and accept the Yolo:Bit S3 identity

Notification rule fires on alarm CREATED and CLEARED. The RuleChain
whitelist accepts classroom-yolobit (alarm only; that board has no lamp).
Adds the ten T12 scenarios and a simulator-to-RuleChain pipeline test.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
'@

git add coreiot/tools/__init__.py coreiot/tools/ota_package.py tests/coreiot/test_ota_package.py coreiot/platform/OTA.md
git commit -m @'
feat(coreiot): validate OTA images before CoreIOT upload

Refuse non-ESP32-S3 or oversized images, print package metadata, the
CoreIOT 4.2 request bodies and the NVS approval values for Person A's client.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
'@

git add coreiot/tools/api_subset.py coreiot/tools/build_exports.py coreiot/exports tests/coreiot/test_platform_compatibility.py
git commit -m @'
chore(coreiot): export assets with manifest, secret scan and 4.2.0PE schema checks

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
'@

git add coreiot/tools/rulechain-mermaid.cjs tests/coreiot/docs-sync.test.cjs docs/COREIOT_*.md docs/PERSON_C_*.md docs/evidence/person-c/test-run-2026-12-03.txt README.md coreiot/README.md
git commit -m @'
docs: Person C audit, integration contract, T11-T14 guides and demo runbook

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
'@

git status --short    # expect: nothing left
```

Push only when the team agrees: `git push origin feature/coreiot` (a fast-forward of the remote branch; no force needed).

## PR description (paste into GitHub)

> **Person C — CoreIOT T11–T14 final implementation**
>
> - T11: ACK-confirmed RPC widget (PENDING/CONFIRMED/FAILED); AI (`aiEvent`, `aiModel`) and connection status on the dashboards.
> - T12: RuleChain accepts `classroom-yolobit`; ten scenario tests plus a simulator pipeline test; generated diagram.
> - T13: recovery notification (`CREATED` + `CLEARED`), deduplicated by the alarm lifecycle.
> - T14: OTA package validator (chip, size vs slot, SHA-256, CoreIOT request bodies); documented procedure; schema checks against CoreIOT 4.2.0PE.
> - Simulator: scenarios, failed ACKs, offline cycles, labelled synthetic AI events.
> - Exports: `coreiot/exports/` with manifest and secret scan.
> - Tests: 66 Python + 69 Node CoreIOT tests pass (synthetic/offline). Tenant screenshots, notification receipt and physical OTA are **pending**.
> - Integration requests for A and B: M1–M6 in `docs/COREIOT_INTEGRATION_CONTRACT.md`.
> - No firmware or gateway file changed.
>
> 🤖 Generated with [Claude Code](https://claude.com/claude-code)
