# Person C CoreIOT audit (2026-12-03)

Scope: everything under `coreiot/`, the CoreIOT tests in `tests/coreiot/`, and the CoreIOT parts of `README.md` and `docs/`. Checked against Person A's firmware (`origin/feature/yolobit-s3` @ `9420db5`), Person B's AI gateway (`origin/main` @ `0ffe9dd`) and the deployed platform's own REST schema (CoreIOT public OpenAPI, `ThingsBoard REST API 4.2.0PE`, snapshot in `coreiot/exports/platform/coreiot-api.subset.json`).

## 1. Git state found and actions taken

| Item | Found | Action |
| --- | --- | --- |
| Current branch | `integration/system-demo` @ `03894f6` with **69 uncommitted paths** (C's CoreIOT edits mixed with earlier AI-assisted edits to A's firmware and B's gateway) | Preserved twice, nothing discarded: local branch **`backup/person-c-wip-2026-12-03`** (`06dd10d`, all 72 files, no ignored secrets) and **`stash@{0}`** (`person-c-wip-before-feature-coreiot-2026-12-03`) |
| `feature/coreiot` | `8e24f1f`, ancestor of A's branch | **Fast-forwarded** (no merge commit, no history rewritten) to A's tip `9420db5`, so C works on A's verified hardware code unchanged |
| A's branch | Named `feature/yolobit-s3` (not `feature.yolobit-s3`) | Read only, never written |
| Pushes, resets, cleans | none | none |

The earlier uncommitted firmware and gateway edits are **not** on `feature/coreiot`. They changed A's hardware defaults (for example, disabling A's wired modules), so they stay in the backup for A and B to review. To restore that tree exactly: `git switch integration/system-demo && git stash apply stash@{0}`.

## 2. Inventory before this work

| Area | Assets | Assessment |
| --- | --- | --- |
| Device profile and device templates | `platform/` and `minimal/` `*.device-profile.json`, `*.device.json` | Valid against the 4.2 schema. Two profile names (`Smart Classroom`, `Smart Classroom Minimal`) are both used in the docs; harmless, documented |
| Dashboards | minimal humidity, temp+humidity, sandbox, physical (expanded), public | Structurally valid, aliases correct (`classroom-01` physical, placeholder for sandbox) |
| RuleChain | `minimal/smart-classroom-humidity.rulechain.json` from an exporter, with tests | Good: freshness, hysteresis, override, cooldown and ACK checks; RPC edge disconnected (dry run). `rules/` sandbox chain is log-only and never sends RPC |
| Notifications | target, template, rule (`CREATED` only) | Recovery notification missing |
| OTA | `platform/OTA.md`, `tests/coreiot/ota_delivery.py` | Procedure good. One inaccurate claim of a "signature policy" in A's client (fixed). No package validation step |
| Simulator | `coreiot/simulator` (direct MQTT device API) | Good RPC fidelity. Missing: humidity scenarios, failed ACK, online/offline cycling, AI keys |
| Tests | 37 Python + 40 Node, all passing | They verify JSON structure and script logic offline. None verify tenant import or rendering, RPC transport or notification delivery, which need the tenant |

## 3. Findings and fixes

| # | Finding | Severity | Fix (files) | Verified by |
| --- | --- | --- | --- | --- |
| F1 | The dashboard could not show PENDING/CONFIRMED/FAILED: the stock RPC Button drops the ACK body, so a submitted request looked like success | High (T11 requirement) | New widget type `tenant.smart_classroom_command_control` (`coreiot/widgets/`), added to all four control dashboards | `command-control-widget.test.cjs` (9), `synthetic-pipeline.test.cjs`, local preview |
| F2 | The AI table showed `aiEvent` only; B's gateway also sends `aiModel` | Medium | `aiModel` added; physical dashboard gained an AI table | `minimal-dashboard.test.cjs`, `dashboard.test.cjs` |
| F3 | Physical dashboard lacked connection status and AI events | Medium | `active` (CoreIOT activity) column and AI table | `dashboard.test.cjs` |
| F4 | No recovery notification | Medium (T13) | Rule `notifyOn: [CREATED, CLEARED]`; template uses `${action}` | `minimal-notifications.test.cjs`, `t12-t13-scenarios.test.cjs` |
| F5 | The RuleChain ignored A's new identity `classroom-yolobit` | Medium | Whitelist extended. That board has no lamp, so only the alarm path acts | `t12-t13-scenarios.test.cjs` |
| F6 | Simulator could not drive threshold crossing, failures or offline periods | Medium | `--scenario`, `--humidity-sequence`, `--fail-ack`, `--offline-cycle`, `--ai-events` | `test_simulator_scenarios.py` (14) |
| F7 | Assets were never checked against the platform's actual schema | Medium | OpenAPI subset snapshot plus compatibility test | `test_platform_compatibility.py` (8) |
| F8 | No organised export set or manifest; no secret scan | Low | `coreiot/exports/` with `MANIFEST.json` and the `build_exports.py --check` scanner | same test |
| F9 | Nothing prevented uploading a wrong-board or oversized image | High (T14 safety) | `coreiot/tools/ota_package.py` | `test_ota_package.py` (7, one on A's real build) |
| F10 | `DASHBOARD.md` described the AI payload as "proposed"; `OTA.md` claimed a signature check | Low | Corrected | review |
| F11 | The RuleChain diagram did not exist | Low | Generated from the JSON (`coreiot/tools/rulechain-mermaid.cjs`) | `docs-sync.test.cjs` |

## 4. Integration mismatches (owners outside C)

Details in [COREIOT_INTEGRATION_CONTRACT.md §6](COREIOT_INTEGRATION_CONTRACT.md#6-change-requests): **M1** Yolo:Bit S3 identity `classroom-yolobit` (A), **M2** no controllable lamp on the Yolo:Bit S3 (A), **M3** B's AI gateway sends no `expiresAt`, so the firmware rejects its RPC (B), **M4** no Yolo:Bit S3 OTA build (A), **M5** `clientKeys` marked required by the platform schema (A/C, verify), **M6** thresholds 80/75 vs 60/70 and the override procedure (team).

## 5. Evidence status

| Evidence | Status |
| --- | --- |
| Automated tests (synthetic, offline) | **PASS**, see [PERSON_C_ACCEPTANCE_TESTS.md](PERSON_C_ACCEPTANCE_TESTS.md) |
| Firmware builds of A's code (4 envs) and OTA package metadata | **PASS**, local build 2026-12-03 |
| Widget state rendering | **PASS (local preview only)**: `docs/evidence/person-c/command-widget-local-preview.png`. It is labelled as not a CoreIOT screenshot |
| CoreIOT dashboard screenshots, RuleChain trace, notification receipt, OTA status | **PENDING**: needs a signed-in tenant session. No tenant credentials were used in this work |
| "Member C reported successful tenant sandbox telemetry, manual RPC and notification delivery" (README) | **Unverified in the repository**: no screenshots or logs are stored. Re-capture before the report |
