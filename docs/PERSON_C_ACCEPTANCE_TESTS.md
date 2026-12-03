# Person C acceptance tests and results (T11–T14)

Legend: **PASS** = test executed and passed · **PARTIAL** = implemented, verification incomplete · **PENDING** = needs physical hardware or tenant access · **BLOCKED** = an external dependency prevents it · **FAIL** = executed and failed.

Run on 2026-12-03, Windows 11, Python 3.11.9, Node 22.20.0, `feature/coreiot` @ `9420db5` (A's tip) plus C's uncommitted work. The raw log is in [evidence/person-c/test-run-2026-12-03.txt](evidence/person-c/test-run-2026-12-03.txt). **All data in automated tests is synthetic. No CoreIOT tenant, token or physical board was used.**

## 1. Automated suites

| Command | Result |
| --- | --- |
| `python -m unittest discover -s tests/coreiot -p "test_*.py" -v` | **PASS**, 66 tests, 0 skipped (37 existing + 29 new) |
| `node --test tests/coreiot/*.test.cjs tests/coreiot/*.test.js` | **PASS**, 69 tests (40 existing, of which 4 updated to new requirements, + 29 new) |
| `python -m unittest discover -s tests/gateway -p "test_*.py"` | **PASS**, 6 tests (gateway unchanged) |
| `firmware/host_tests/control_logic_test.cpp` (A's test, A's code) | **PASS** |
| `pio run -d firmware -e yolo_uno -e yolo_bit_s3 -e yolo_uno_coreiot_100 -e yolo_uno_coreiot_110` (A's code, unmodified) | **PASS**, 4/4 environments |
| `python coreiot/tools/build_exports.py --check` | **PASS**, 16 assets current, no secrets |

New test files: `test_simulator_scenarios.py` (14), `test_ota_package.py` (7), `test_platform_compatibility.py` (8), `command-control-widget.test.cjs` (9), `t12-t13-scenarios.test.cjs` (16), `synthetic-pipeline.test.cjs` (2), `docs-sync.test.cjs` (2). Updated assertions, which reflect new requirements and are not weakened: `minimal-dashboard.test.cjs` (AI keys, ACK widget), `dashboard.test.cjs` (ACK widget, connection, AI), `minimal-notifications.test.cjs` (recovery).

## 2. Requirement checklist

| Requirement | Synthetic / offline | Tenant | Hardware |
| --- | --- | --- | --- |
| Dashboard configuration valid against CoreIOT 4.2.0PE schema | **PASS** (`test_platform_compatibility`) | PENDING (import) | — |
| Synthetic telemetry generation (all keys, nulls omitted) | **PASS** (`test_gateway_simulator`, `test_simulator_scenarios`) | PENDING (Latest telemetry) | — |
| RPC through the simulator: applied / rejected / timeout / lost ACK / late ACK | **PASS** (`test_gateway_simulator`, `test_simulator_scenarios`, `test_mqtt_loopback`) | PENDING | PENDING (M1, M3) |
| Pending → confirmed / failed states | **PASS** (`command-control-widget`, `synthetic-pipeline`); local render [preview](evidence/person-c/command-widget-local-preview.png) | PENDING (widget import) | PENDING |
| RuleChain threshold, hysteresis, recovery | **PASS** (`minimal-rules`, `t12-t13-scenarios`) | PENDING (debug trace) | PENDING (M2) |
| Manual override, invalid data, stale data, offline, duplicates | **PASS** (`t12-t13-scenarios`) | PENDING | PENDING |
| Notification trigger and suppression (create and clear once per alarm) | **PASS** (`t12-t13-scenarios`, `synthetic-pipeline`) | PENDING (Sent) | — |
| Notification delivery / receipt | — | **PENDING** (recipient inbox) | — |
| OTA metadata, package validity, endpoint compatibility | **PASS** (`test_ota_package`, `test_platform_compatibility`) | — | — |
| OTA download verification (virtual device) | PARTIAL (mock HTTP `test_ota_delivery`) | **PENDING** | — |
| Firmware assignment, status monitoring, post-reboot version | — | PENDING | **PENDING** (A, lab board, authorization) |

## 3. Final acceptance matrix

| Task | Requirement | Synthetic test | Actual cloud test | Hardware integration |
| --- | --- | --- | --- | --- |
| **T11** | Dashboard and RPC | **PASS**: widget logic, state transitions, simulator RPC fidelity, schema compatibility | **PENDING**: no signed-in tenant session in this work; import the widget and dashboards, capture screenshots | **PENDING**: blocked for the Yolo:Bit S3 build by M1 (identity); the YoloUNO build matches the contract |
| **T12** | RuleChain | **PASS**: all 10 required scenarios plus duplicates, driven by real simulator output | **PENDING**: import, attach after Save Timeseries, debug trace on `classroom-01-sim` | **PENDING**: LED actuation impossible on the Yolo:Bit S3 (M2); YoloUNO after team approval |
| **T13** | Notifications | **PASS**: lifecycle created/cleared once per alarm, no repeats | **PENDING**: rule, template and recipient must be configured; levels L1–L4 in [COREIOT_NOTIFICATION.md](COREIOT_NOTIFICATION.md) | n/a (uses CoreIOT data) |
| **T14** | OTA | **PASS** (configuration level): schema, endpoints, package validation on A's real 1.0.0/1.1.0 images | **PENDING**: package upload and virtual delivery check | **PENDING**: A's lab board 1.0.0 → 1.1.0; no rollback; Yolo:Bit S3 has no OTA build (M4) |

### Per task: files, implementation, evidence, limitations

**T11.** Files: `coreiot/widgets/**`, `coreiot/minimal/*.dashboard.json`, `coreiot/platform/smart-classroom{,-expanded}.dashboard.json`, `tests/coreiot/command-control-widget.test.cjs`, `docs/COREIOT_RPC.md`. Implementation: an ACK-confirmed command widget on every control dashboard, AI table (`aiEvent`, `aiModel`), and connection status (`active`). Evidence: the test log and the local preview PNG. Limitations: tenant import of a custom widget type must be allowed; the 408/409/504 status codes for platform timeouts and offline devices must be confirmed on the tenant.

**T12.** Files: `coreiot/minimal/export-humidity-chain.cjs`, the generated `.rulechain.json`, `tests/coreiot/t12-t13-scenarios.test.cjs`, `docs/COREIOT_RULECHAIN.md`. Implementation: unchanged logic, whitelist extended to `classroom-yolobit`, generated diagram. Evidence: the test log. Limitations: thresholds await confirmation; the RPC edge ships disconnected; queue ordering and the RPC node need the tenant.

**T13.** Files: `coreiot/minimal/high-humidity.notification-{rule,template}.json`, `docs/COREIOT_NOTIFICATION.md`. Implementation: created and cleared notices with `${action}`. Evidence: the test log. Limitations: Web delivery only; receipt not yet captured.

**T14.** Files: `coreiot/tools/ota_package.py`, `tests/coreiot/test_ota_package.py`, `docs/COREIOT_OTA.md`, `coreiot/platform/OTA.md` (correction). Implementation: package validation and request generation. Evidence: validator output in COREIOT_OTA.md §2. Limitations: A's client is fixed to 1.0.0 → 1.1.0 with no rollback; the `clientKeys` risk (M5) is unverified.

## 4. Tenant acceptance to run (records go in `docs/evidence/person-c/`)

1. Import the widget, then the humidity and physical dashboards. Screenshot the dashboard with the simulator running (`--scenario threshold-cycle --ai-events`), labelled **synthetic**.
2. RPC: screenshots of the widget with CONFIRMED (normal), FAILED `control_failed` (`--fail-ack control_failed`), FAILED `device_timeout` (`--offline-device`) and PENDING (`--ack-delay-ms 3000`).
3. RuleChain: enable debug on N4/N5/N6/N13. Screenshot the events for 80 % (High) and 75 % (Recovered), and the alarm history.
4. Notifications: Sent list plus the recipient's inbox (four messages), with personal data removed.
5. OTA: the virtual delivery JSON, then (with A) the `fw_state` timeline and the post-boot `current_fw_version`.

Do not record simulator runs as hardware results. Physical results require Person A's board and the integrated gateway.
