# Report contributions from Person C (for consolidation with A and B)

Draft text and tables for the official report template (sections 1–6). Percentages and claims must be confirmed by the whole team before submission. Points are claimed only with the evidence listed; anything marked PENDING must be captured first or the claim reduced.

## Technology Element Self-Assessment (Person C rows; A and B add theirs)

| Code | Element | Points | Implementation in this repository | Evidence available now | Evidence still required | Proposed claim |
| --- | --- | ---: | --- | --- | --- | --- |
| T11 | CoreIOT templates, dashboard, remote control | 1.0 | Device profile and templates; five dashboards; ACK-confirmed RPC widget (PENDING/CONFIRMED/FAILED); AI and connection display | Offline schema checks and 9 widget tests; local widget preview; RPC simulator tests | Tenant screenshots (synthetic and physical), one CONFIRMED and one FAILED physical RPC | Full, once screenshots exist |
| T12 | RuleChain smart features | 1.0 | Humidity chain: validation, staleness, hysteresis, override, cooldown, ACK check, single automation owner | 16 scenario tests on the exported scripts plus the simulator pipeline | Tenant debug trace; with team approval, a live automatic LED command on the sandbox (and YoloUNO) | Full if the tenant trace is captured; partial if dry-run only |
| T13 | Threshold notifications | 0.5 | Alarm-based Web notification on creation and recovery, deduplicated | Lifecycle tests | Recipient inbox screenshot (L4) | Only with a received notification |
| T14 | OTA firmware updates | 2.0 | A: device client (1.0.0 → 1.1.0, SHA-256, NVS approval). C: package validation tool, CoreIOT procedure, monitoring | Builds of A's 1.0.0/1.1.0, validated metadata; offline API checks | Virtual delivery check; physical update log and post-boot version (A + C) | Partial until the physical update is shown |

## Task Assignment Table (proposal)

| Member | Main responsibilities | Person C's view of contributions in Git |
| --- | --- | --- |
| A (Le Tran Xuan Tao) | Firmware for YoloUNO and Yolo:Bit S3, wiring, sensors and actuators, device web server, OTA client and builds | `940b7d9`, `2cef0ac`, `fd27180`, `cb5c0a3`, `9420db5` |
| B (Nam) | Gateway bridge, local UI, simulator, AI training and inference | `3b5c888`, `41d99ef`, PR #2 and #4 merges |
| C (VinhTechiee) | CoreIOT templates, dashboards, RPC widget, RuleChain, notifications, OTA package workflow, integration, report consolidation | `475d308`, `56758b0`, `8e24f1f`, integration `03894f6`, and this `feature/coreiot` work |

## Contribution boundaries (for section 3, System Implementation)

| Category | Content |
| --- | --- |
| A hardware | Everything under `firmware/` on `feature/yolobit-s3`; GPIO maps; physical tests |
| C CoreIOT | `coreiot/` (assets, simulator, widget, tools), `tests/coreiot/`, `docs/COREIOT_*.md`, `docs/PERSON_C_*.md` |
| Shared integration | `shared/coreiot.py` (RPC/ACK correlation, telemetry validation), `shared/PROTOCOL.md`, `gateway/bridge.py` integration version, `docs/SYSTEM_INTEGRATION.md` |
| External libraries and reused samples | ThingsBoard/CoreIOT built-in widgets and rule nodes; Paho MQTT 2.1.0; Arduino-ESP32 2.0.17 (`framework-arduinoespressif32 3.20017`); PubSubClient, ArduinoJson, DHT20, ESP32Servo, Adafruit NeoPixel, LiquidCrystal_I2C, IRremoteESP8266; course Lab 4 web-server pattern |
| AI-assisted development | Person C used Claude (Anthropic) via Claude Code in December 2026 to audit the CoreIOT assets, write the ACK widget, simulator extensions, OTA validator, compatibility and scenario tests, and draft these documents. Every result was run locally; the authors reviewed and are responsible for the content. State this in the report's AI disclosure |

## Section text drafts

**2.3.5 Application layer (CoreIOT).** Each classroom is one CoreIOT device whose name equals the local `deviceId`. The PC gateway holds one MQTT Device API session per classroom. Telemetry keys follow the firmware schema, and `null` readings are omitted instead of being stored as zero. Remote control uses two-way, non-persistent RPC (`setLamp`, `setDoor`, Boolean `params`). Because the stock RPC button cannot show the device acknowledgement, a custom widget shows each command as PENDING, CONFIRMED or FAILED. CONFIRMED requires the device ACK's `ok:true` and a matching `actualState`.

**3.6 CoreIOT implementation.** Summarise [COREIOT_RPC.md](COREIOT_RPC.md), [COREIOT_RULECHAIN.md](COREIOT_RULECHAIN.md) (include the diagram), [COREIOT_NOTIFICATION.md](COREIOT_NOTIFICATION.md) and [COREIOT_OTA.md](COREIOT_OTA.md).

**4. Measurement and testing (C part).** Use the tables in [PERSON_C_ACCEPTANCE_TESTS.md](PERSON_C_ACCEPTANCE_TESTS.md). Report the synthetic results separately from tenant and hardware results. For RPC latency, record at least 10 physical commands with the widget's round-trip time, giving minimum, mean and maximum.

**5. Limitations (C part).** No automatic OTA rollback; OTA fixed to 1.0.0 → 1.1.0; humidity thresholds are demonstration values; AI events and hardware RPC need B's AI in the integration gateway (M3); Web notifications only.

**6. User guide (C part).** [coreiot/exports/README.md](../coreiot/exports/README.md) for import order and [PERSON_C_DEMO_RUNBOOK.md](PERSON_C_DEMO_RUNBOOK.md) for commands.
