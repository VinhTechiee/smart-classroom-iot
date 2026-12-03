# Person C demo runbook (advisor demo, 2026-12-04)

All commands run in **PowerShell from the repository root** on branch `feature/coreiot`. Tokens are typed into the git-ignored `coreiot/.env` and `gateway/.env` and are never printed. Say out loud which parts are **synthetic** (simulator) and which are **physical** (Person A's board).

## 0. Tonight: preparation checklist

| # | Task | Owner | Done when |
| --- | --- | --- | --- |
| 1 | Run the pre-flight tests (§1) | C | All green |
| 2 | Decide M1/M2: which board is demoed, YoloUNO `classroom-01` (has an LED) or Yolo:Bit S3 `classroom-yolobit` (no LED) | A + C | Written in the team chat |
| 3 | Decide M3: which gateway runs. The integration gateway (RPC works, no AI) is the default. B's `main` gateway gives AI, but RPC to the board fails | B + C | Agreed |
| 4 | **Install Mosquitto** on the demo PC (not installed on this machine as of 2026-12-03), or use the PC that runs the broker | B | `mosquitto -h` works |
| 5 | CoreIOT: devices `classroom-01-sim` and `classroom-01` (plus `classroom-yolobit` if chosen), each with its own token | C | Tokens in the `.env` files |
| 6 | CoreIOT: **Import widget** `coreiot/exports/widgets/smart-classroom-command-control.widget.json`, then the dashboards `smart-classroom-humidity` (bind to `classroom-01-sim`) and `smart-classroom-physical` (`classroom-01`) | C | Widgets render, no "widget type not found" |
| 7 | CoreIOT: import the RuleChain, attach it after Root **Save Timeseries → Success**, set the server attributes (automation `false`, override `true`) | C | Debug events appear for the sandbox |
| 8 | CoreIOT: notification recipient, template and rule (§3 of [COREIOT_NOTIFICATION.md](COREIOT_NOTIFICATION.md)), then enable the rule | C | A test alarm produces a Sent entry |
| 9 | Capture the evidence screenshots in [PERSON_C_ACCEPTANCE_TESTS.md §4](PERSON_C_ACCEPTANCE_TESTS.md#4-tenant-acceptance-to-run-records-go-in-docsevidenceperson-c) | C | Files in `docs/evidence/person-c/` |
| 10 | OTA lab: only if A agrees to flash `classroom-ota-board` tonight ([COREIOT_OTA.md §3](COREIOT_OTA.md#3-procedure-development-tenant-ota-lab-entities-only)) | A + C | `current_fw_version=1.0.0` visible |

## 1. Pre-flight (2 minutes)

```powershell
git status --short; git rev-parse --abbrev-ref HEAD           # expect feature/coreiot
python -m pip install -r coreiot/simulator/requirements.txt     # paho-mqtt 2.1.0
python -m unittest discover -s tests/coreiot -p "test_*.py"     # expect: Ran 66 tests ... OK
node --test tests/coreiot/*.test.cjs tests/coreiot/*.test.js    # expect: # pass 69, # fail 0
python coreiot/tools/build_exports.py --check                   # expect: verified 16 assets
if (-not (Test-Path coreiot/.env)) { Copy-Item coreiot/.env.example coreiot/.env }   # then set URL + classroom-01-sim token
```

## 2. Demo script (about 10 minutes for Person C)

### Step 1: T11 dashboard on synthetic data (2 min)

Terminal 1, the simulator, publishing to `classroom-01-sim` only:

```powershell
python -m coreiot.simulator --minimal --env-file coreiot/.env --temperature 27.5 --scenario threshold-cycle --ai-events --interval-ms 15000 --ack-delay-ms 1500
```

Show on the **humidity dashboard**: humidity and temperature with timestamps, the LED state, firmware `1.0.0`, CoreIOT activity, and AI events (labelled `simulator-rule (synthetic …)` after about 90 s). Say: *"This is the simulator, not the board."*

### Step 2: T11 remote control with confirmed states (2 min)

In **Remote control (ACK-confirmed)**: press **LED ON**. The row shows **PENDING** for about 1.5 s, then **CONFIRMED** (`actualState=true`, command ID). The LED table updates from telemetry. Then show failures by restarting terminal 1 (Ctrl+C, rerun):

```powershell
python -m coreiot.simulator --minimal --env-file coreiot/.env --fail-ack control_failed     # LED ON -> FAILED control_failed
python -m coreiot.simulator --minimal --env-file coreiot/.env --offline-device              # LED ON -> FAILED device_timeout (~3.5 s)
```

### Step 3: T12 RuleChain and T13 notification (3 min)

Restart Step 1's command; the 15 s interval paces the scenario. At 80 % the alarm opens: show **Active alarms**, the notification bell (**"Humidity alarm created"**), and the RuleChain debug events (N4 `High`). At 75 % it clears (**"Humidity alarm cleared"**). Between 77 and 79 % nothing happens (hysteresis). To show automation: set `classroomAutomationEnabled=true` and `classroomManualOverride=false` on `classroom-01-sim` (sandbox only). With the RPC edge connected (team approval), the LED follows humidity. Set override `true` again and show that no automatic command follows. Close with both flags back to safe values.

### Step 4: hardware integration with Person A (3 min)

```powershell
mosquitto -c gateway/mosquitto.demo.conf -v                     # terminal 2 (password file: docs/SYSTEM_INTEGRATION.md)
python -m gateway.bridge --env-file gateway/.env                # terminal 3; GATEWAY_COREIOT_DEVICE_ID=classroom-01
```

A powers the board. On the **physical dashboard**, show live readings, then LED ON/OFF and DOOR OPEN/CLOSE → CONFIRMED, with the tables updated. If the board is the Yolo:Bit S3 with ID `classroom-yolobit`, use `--device-id classroom-yolobit` and that device's token, and say that the LED is not present on that board (`device_unavailable` is the correct FAILED result).

### Step 5: T14 OTA (1 min, plus A's live part if prepared)

```powershell
python coreiot/tools/ota_package.py --env yolo_uno_coreiot_110 --version 1.1.0
```

Point out the checks it applies before upload: ESP32-S3 chip ID, application image, and size within the 3,342,336-byte OTA slot. Then show the uploaded package in **OTA updates** with the same SHA-256. If A prepared the lab board, assign 1.1.0 to `classroom-ota-board` and watch `fw_state` reach `UPDATED`. Otherwise say clearly: *"configuration verified; physical update pending."*

## 3. Fallbacks

| Problem | Fallback |
| --- | --- |
| Tenant or network down | Run the test suites live and show the [local widget preview](evidence/person-c/command-widget-local-preview.png). Say that it is not CoreIOT |
| Custom widget import refused | Stock RPC buttons on the same dashboards. Show the ACK in browser DevTools → Network → `rpc/twoway` response |
| Board ID mismatch | Keep the board on its own ID and bind the physical dashboard alias to it, or let A rebuild with `-D SMART_CLASSROOM_DEVICE_ID=\"classroom-01\"` |
| RPC FAILED `clock_unsynchronized` | The board has no NTP time: check internet and DNS from the board network |
| Automation fires unexpectedly | Set `classroomManualOverride=true` (stops LED commands immediately) |

## 4. After the demo

Stop the simulator and gateway (Ctrl+C). Set `classroomAutomationEnabled=false` and `classroomManualOverride=true`. Clear any OTA assignment. Move the screenshots into `docs/evidence/person-c/` with personal data removed.
