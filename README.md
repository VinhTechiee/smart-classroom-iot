# Smart Classroom IoT

An IoT-based classroom monitoring and automation system developed for the Internet of Things course at HCMUT (Semester 261). The system integrates YoloUNO (ESP32-S3), an AIoT Kit, a PC gateway, and CoreIOT.

**Status:** The Yolo UNO firmware and PC gateway are integrated in the working tree. Synthetic MQTT tests exercise telemetry, manual RPC, ACK correlation and reconnect. Member C reported successful tenant sandbox telemetry, manual RPC and notification delivery. Physical commissioning, tenant automation recovery and native OTA installation still need acceptance. Gateway AI inference and evaluation are pending Member B's implementation.

The Yolo UNO build enables DHT20 temperature and humidity, an analog light sensor, PIR, ultrasonic distance, a servo door, a 16x2 I2C LCD, a controllable LED and a separate RGB warning LED. Physical wiring and the LED pin mapping still need confirmation.

Member C's implementation includes dashboard configurations, RuleChain automation, notifications, OTA delivery verification, and a Python integration simulator.

- [System Integration and Demonstration Guide](docs/SYSTEM_INTEGRATION.md)
- [CoreIOT Deployment Guide](coreiot/docs/PLATFORM_DEPLOYMENT.md)
- [Demo Guide](coreiot/docs/DEMO.md)
- [Verification Record](coreiot/docs/VERIFICATION.md)

## 1. System Architecture

```mermaid
flowchart LR
    S[Sensors / Actuators] <--> E[YoloUNO]
    E <-->|Wi-Fi / MQTT| M[Local MQTT Broker]
    M <--> G[PC Gateway]
    G <-->|MQTT / RPC| C[CoreIOT]
    E <--> W[Device Web UI]
    G <--> L[Gateway Web UI]
    G --> A[AI Event Classification]
    C <--> D[Remote Dashboard]
```

Telemetry flows from the device to CoreIOT. Control requests flow in the opposite direction, with device acknowledgements and updated actuator states returned to the requesting interface.

## 2. System Features

| ID | Planned feature | Owner |
| --- | --- | --- |
| F01 | Monitor temperature, humidity, light, motion and distance; display readings on LCD and dashboards | A, B, C |
| F02 | Automate lighting from CoreIOT humidity or from calibrated light and motion in the separate local mode; support manual control | A, B, C |
| F03 | Display environmental warnings on the independent RGB LED and rotate sensor readings on the LCD | A |
| F04 | Control model door via servo and record proximity events | A, B |
| F05 | Remote monitoring, RPC control, RuleChain automation and threshold notifications | C, B |
| F06 | Gateway AI event classification and local monitoring/control | B |
| F07 | On-device web monitoring and control | A |
| F08 | Remote firmware update through CoreIOT | A, C |

## 3. Technology Targets

| Code | Technology | Owner | Points |
| --- | --- | --- | ---: |
| T07 | On-device web server | A | 1.0 |
| T08 | Bidirectional PC gateway | B | 1.0 |
| T09 | Gateway AI | B | 1.0 |
| T10 | Gateway monitoring and control interface | B | 1.0 |
| T11 | CoreIOT templates, dashboard and remote control | C | 1.0 |
| T12 | RuleChain automation | C | 1.0 |
| T13 | Threshold notifications | C | 0.5 |
| T14 | OTA firmware update | A, C | 2.0 |
| | **Planned technology total** | | **8.5** |
| N06 | Custom event detection and recording dashboard (optional) | B | +1.0 |

Target: 8/8 technology points, 2/2 report points, and up to 1 bonus point, subject to the overall 10-point cap. Points are not claimed until supported by implementation and demo evidence.

## 4. Member Responsibilities

### Member A — Embedded Systems & Firmware (34%)

Branch: `feature/firmware` | Directory: `firmware/` | Targets: T07, T14

- [ ] Confirm hardware inventory, GPIO assignments, power requirements and wiring.
- [ ] Implement DHT20, light, PIR and distance sensor acquisition; handle IR input and LCD output.
- [ ] Implement RGB LED and servo drivers, safe startup states and a common command handler.
- [ ] Implement Wi-Fi/MQTT connection, telemetry publishing, command subscription, ACK and reconnect handling.
- [ ] Develop a self-implemented device web server with live readings and actuator controls (T07).
- [ ] Implement OTA client compatible with the CoreIOT update mechanism agreed with C; prepare versioned builds 1.0.0 and 1.1.0 and a recovery build (T14).
- [ ] Document build, flash, configuration and hardware test procedures.

**Deliverables:** Firmware source, sample configuration, pin mapping, wiring diagram, firmware flowchart, hardware photos, serial logs, device web screenshots and OTA builds.

**Acceptance:** Sensors produce valid readings; local and MQTT commands control the intended actuator and return reported state; reconnect works; firmware builds successfully. OTA remains pending until a real update is verified.

### Member B — IoT Gateway & AI (33%)

Branch: `feature/gateway` | Directories: `gateway/`, `ai/` | Targets: T08, T09, T10; optional N06

- [ ] Set up a local MQTT broker and Python gateway with configurable connections.
- [ ] Implement telemetry validation, forwarding to CoreIOT and per-device state tracking.
- [ ] Receive CoreIOT RPC requests, route commands to the correct device and correlate ACKs; handle timeouts, duplicates and reconnects (T08).
- [ ] Develop local monitoring and actuator control UI using the same command path (T10).
- [ ] Create a simulated device that publishes telemetry and responds to commands without hardware.
- [ ] Define event classes and input features; collect and label data, train a model, evaluate on held-out data and export the model.
- [ ] Run AI inference on the gateway and publish event results to CoreIOT (T09).
- [ ] Optionally extend the local UI to detect, display and persist events (N06).
- [ ] Maintain integration test records and measurement scripts.

**Deliverables:** Gateway source, dependency list, sample configuration, simulator, local UI, AI training/inference code, dataset provenance, trained model, evaluation metrics and logs.

**Acceptance:** Simulator-to-gateway-to-CoreIOT telemetry works; RPC round trips return correlated ACKs; local controls work; trained AI produces event results and evaluation evidence. Simulated results must be identified as such.

### Member C — CoreIOT & System Integration (33%)

Branch: `feature/coreiot` | Directory: `coreiot/` | Targets: T11, T12, T13, T14

- [ ] Configure CoreIOT devices, device profiles, templates and dashboard.
- [ ] Display environmental readings, actuator states, firmware version and AI events.
- [ ] Implement remote lamp and door controls using RPC; distinguish pending, confirmed and failed commands (T11).
- [ ] Configure RuleChain humidity-based lighting automation with agreed thresholds and manual override policy (T12).
- [ ] Configure threshold notifications and verify actual receipt (T13).
- [ ] Verify OTA permissions and supported update mechanism with A; upload firmware packages, assign versions and monitor update status (T14).
- [ ] Test cloud functionality with synthetic telemetry and simulated command responses before hardware integration.
- [ ] Export supported dashboard/RuleChain configurations and document import/setup steps.
- [ ] Coordinate pull requests, integration, report consolidation and final demo.

**Deliverables:** CoreIOT configuration exports, dashboard screenshots, RPC documentation, RuleChain diagram, notification evidence and OTA configuration/logs.

**Acceptance:** Dashboard displays synthetic telemetry; RPC is tested with a simulator; automation and notification rules are verified. Real device control and OTA require integrated validation.

## 5. Shared Interface

All members must follow [shared/PROTOCOL.md](shared/PROTOCOL.md).

| MQTT topic | Direction |
| --- | --- |
| `classroom/{deviceId}/telemetry` | Device → Gateway |
| `classroom/{deviceId}/cmd` | Gateway → Device |
| `classroom/{deviceId}/ack` | Device → Gateway |

Telemetry fields: `deviceId`, `ts`, `temperature`, `humidity`, `light`, `motion`, `distance`, `lamp`, `door`, `fwVersion`.

Commands: `setLamp`, `setDoor` with a unique command ID and boolean value. ACKs must include the matching ID, execution result and reported state.

The CoreIOT humidity RuleChain owns LED automation in the default build. Ultrasonic door automation runs on the board. Manual override suppresses automation until released. Agree on override fields, thresholds, sampling interval, event classes and CoreIOT RPC/OTA interfaces before implementation. Do not introduce competing automation rules.

## 6. Repository Structure

```text
smart-classroom-iot/
├── firmware/             # A
├── gateway/              # B
├── ai/                   # B
├── coreiot/              # C
├── shared/PROTOCOL.md    # Shared interface
├── tests/                # Test cases and measurement records
├── testing/              # Chapter 4 benchmarks, raw evidence and generated report
├── docs/DEVELOPMENT.md   # Development plan
├── .gitignore
└── README.md
```

## 7. Development Workflow

Clone the repository and switch to the assigned branch:

```bash
git clone https://github.com/VinhTechiee/smart-classroom-iot.git
cd smart-classroom-iot
git switch feature/firmware
```

Members B and C use `feature/gateway` and `feature/coreiot` respectively. After accepting the repository invitation, commit changes under your own account.

```bash
git pull
git add <changed-files>
git commit -m "feat(firmware): implement sensor acquisition"
git push
```

Use pull requests into `main` for reviewed changes. Do not commit directly to `main`, change the shared protocol without team approval, or commit Wi-Fi passwords, tokens or credentials. Provide sample configuration files instead.

## 8. Pre-integration and Validation

| Gate | Acceptance criteria |
| --- | --- |
| 1. Interface freeze | Confirm device count requirement, OTA support, hardware pinout, message schema and control policy |
| 2. Independent development | A validates firmware on kit or available hardware; B tests with simulated device; C tests with simulated gateway |
| 3. Core integration | Real telemetry reaches CoreIOT; device web, gateway UI and remote RPC control work with ACKs |
| 4. Intelligent features | RuleChain, alerts and gateway AI operate on integrated data |
| 5. OTA and regression | Real firmware version changes; core functions still work; recovery build available |
| 6. Evidence and submission | Collect measurements, screenshots, logs, report and demo video |

Physical integration should begin only after individual module checks pass. Verify the lecturer's multiple-device requirement and CoreIOT OTA support before committing to the final hardware scope.

## 9. Testing and Evidence

| Test | Evidence | Owner |
| --- | --- | --- |
| Sensor acquisition and device web control | Serial logs, photos, screenshots | A |
| Telemetry and remote control latency | Aim for 30 valid trials per metric with correlated message and command IDs | A, B, C |
| Gateway reconnect and RPC timeout | Disconnect/reconnect and failure logs | B |
| AI classification | Held-out test results, confusion matrix, precision, recall, macro-F1 and inference time | B |
| Dashboard, RuleChain and alerts | Configuration screenshots and received notifications | C |
| OTA | Before/after firmware versions, update logs and regression results | A, C |

### Chapter 4 automated benchmarks

From the repository root, use Python 3.10–3.13 and a virtual environment. The benchmark dependencies reuse the gateway's Paho MQTT client and add aMQTT for the isolated loopback broker, PyYAML for configuration, and Matplotlib for PNG charts.

```bash
python -m venv .venv/chapter4
# Activate .venv/chapter4 (Scripts/Activate.ps1 on Windows, bin/activate on Unix).
python -m pip install -r testing/requirements.txt
python -m testing.run_tests --mode simulator --trials 30
python -m testing.run_tests --test telemetry --trials 30
python -m testing.run_tests --test rpc --trials 30
python -m testing.run_tests --test mqtt --trials 30
python -m testing.run_tests --test ai
python -m testing.run_tests --test notification --config path/to/chapter4.yaml
python -m testing.run_tests --mode hardware --test ota --config path/to/chapter4.yaml
python -m testing.report_generator
python -m unittest testing.test_evidence
```

Repeat `--test` to select multiple benchmarks. Results include `testing/results/raw/*.csv`, `testing/results/summary.csv`, `testing/results/summary.json`, `testing/charts/*.png`, and [the Chapter 4 report](testing/TEST_REPORT.md). Open the report with the Markdown preview (Ctrl+Shift+V in VS Code) to see the figures. The latest invocation replaces the two summaries and report. Run IDs preserve earlier raw CSVs and charts. Use `--output-dir path` on either command to keep complete reports for separate runs. The simulator uses actual loopback MQTT traffic, the Python gateway and a stand-in CoreIOT receiver.

Every scenario in the report carries an evidence level: `SIMULATED` (one PC, loopback), `OFFLINE (PC)` (AI on stored data), `LAB BROKER`, `HARDWARE` or `Not measured`. Only a PASS at the `HARDWARE` level counts as hardware-verified. Charts are drawn only from valid observations; a scenario without data gets no figure. `python -m testing.example_report` writes a report from invented rows to `build/chapter4-example/` to preview the notification and OTA sections. Every page and chart of it is labeled EXAMPLE DATA; never cite it.

The MQTT benchmark counts unique sequence IDs accepted by the publisher API and received before the configured deadline. It reports publication failures separately from missing deliveries and includes duplicates seen inside the observation window. Throughput is unique deliveries divided by elapsed time from the batch start through the end of publishing or the last first receipt, whichever is later. Batches with missing messages use the full observation window.

#### Run on a lab board and CoreIOT tenant

1. Prepare the isolated board, sensors and broker with the [system integration guide](docs/SYSTEM_INTEGRATION.md). Use a dedicated CoreIOT device and token. Set the same local ID in the firmware's ignored `firmware/include/config.local.h` with `SMART_CLASSROOM_DEVICE_ID` and in `hardware.device_id`. Build and flash the matching measurement environment during normal lab commissioning.

   ```bash
   pio run -d firmware -e yolo_uno_measurement
   pio run -d firmware -e yolo_bit_s3_measurement
   ```

2. Create a local YAML override using [the configuration template](testing/config.yaml). Set `hardware.enabled: true`, `device_id`, `board`, `network`, and `tenant_version`. If you use the humidity/LED sandbox, set `minimal: true`. Synchronize the PC, board and CoreIOT clocks, then record the UTC check, time source and method in `clock_evidence` and the maximum estimated pairwise offset in `max_clock_error_ms`. Without that evidence, use the gateway's single-clock RPC round trip. Keep the standalone gateway bridge stopped while the harness owns the device MQTT token. For the independent MQTT benchmark, allow the test account to publish and subscribe under `classroom-benchmark/#` on the lab broker.
3. Use [the gateway environment template](gateway/.env.example) for MQTT settings and configure `COREIOT_MQTT_URL` with `mqtts://`. Add `COREIOT_TENANT_URL`, `COREIOT_REST_AUTH` (a `Bearer` token or `ApiKey`), and `BENCHMARK_COREIOT_ENTITY_ID` (the lab device UUID) to the ignored environment file.
4. For telemetry timing, branch the lab profile's incoming telemetry before its usual Save Timeseries node. Add a **Script Filter** with JavaScript `return msgType === "POST_TELEMETRY_REQUEST" && msg.deviceId === "YOUR-LAB-ID" && typeof msg.benchmarkMessageId === "string";`. Connect **True** to a **Script Transformation** using [coreiot_receipt.js](testing/coreiot_receipt.js), then **Success** to a separate **Save Timeseries** node. Keep the normal telemetry branch connected. Read back `benchmarkReceipt` once to confirm the node records the expected physical device ID and message ID. Its timestamp marks the first instrumented CoreIOT rule stage. Historical REST polling only retrieves that timestamp. [ThingsBoard time-series REST API](https://thingsboard.io/docs/reference/rest-api/#get-time-series-range)
5. For active RPC, disable competing automation and set `hardware.rpc_method` to `setLamp` on a Yolo UNO with a supported lamp, or `setDoor` on an extended profile with manual door mode active and the servo unloaded and clear. The harness alternates the reported actuator state and attempts to restore the initial state. The runner requires `--confirm-lab-rpc` before sending commands.

   ```bash
   python -m testing.run_tests --mode hardware --trials 30 --config path/to/chapter4.yaml --env-file gateway/.env --confirm-lab-rpc --output-dir build/chapter4-hardware
   python -m testing.run_tests --mode hardware --test telemetry --trials 30 --config path/to/chapter4.yaml --env-file gateway/.env --output-dir build/chapter4-hardware
   python -m testing.run_tests --mode hardware --test rpc --trials 30 --config path/to/chapter4.yaml --env-file gateway/.env --confirm-lab-rpc --output-dir build/chapter4-hardware
   python -m testing.run_tests --mode hardware --test mqtt --trials 30 --config path/to/chapter4.yaml --env-file gateway/.env --output-dir build/chapter4-hardware
   ```

The telemetry clock starts at publish preparation on the board. An RPC trial stores the gateway receipt, local command publish, board receipt, ACK send and gateway ACK receipt timestamps. The gateway RTT uses a monotonic clock. Actuator state comes from the firmware ACK. The lab broker delivery benchmark uses two PC clients with the configured QoS.

#### Supply held-out AI data or operator evidence

- **AI.** The benchmark imports the gateway humidity-event model (`ai/humidity.py`, `ai/train.py`, `ai/humidity_model.json`, merged on `origin/main` in commit `41d99ef`). It reuses `ai.train`'s synthetic generator and whole-session split, times `HumidityModel.predict` per six-reading window on the PC, and refits the model on the training partition to verify that the stored model never saw the held-out sessions. This branch predates that merge. Until it is merged, extract a read-only copy into the ignored `build/` folder and use the matching override:

  ```bash
  mkdir -p build/ai-origin-main
  git archive -o build/ai-origin-main.tar origin/main ai
  tar -xf build/ai-origin-main.tar -C build/ai-origin-main
  git rev-parse --short origin/main > build/ai-origin-main/SOURCE_REVISION
  python -m testing.run_tests --mode simulator --trials 30 --config testing/config.ai-origin-main.yaml
  ```

  Without the package the AI scenario reports SKIPPED. For real sensor data, record labeled six-reading windows (`session,label,rh1..rh6`) as described in the AI README and set `ai.evaluation_data` to that CSV with `data_origin: real_sensor`; the benchmark rejects windows that overlap the training data. To evaluate a model retrained on recordings, point `ai.model` (relative to `ai.module_dir`) and `ai.training_data` at the `python -m ai.train --dataset` output and input. The model runs in CPython on the PC gateway, not as TinyML on the ESP32.
- **Notifications.** Follow the [humidity Web inbox procedure](coreiot/minimal/NOTIFICATIONS.md#verify-receipt-and-recovery). For each trial, start at or below the recovery threshold (75% RH by default), verify the alarm clears, and submit or observe a new crossing at or above 80% RH. Record the thresholds with the evidence. Record the new alarm's creation time and its `details.sampleTs`, then check the approved recipient's **Inbox → All** for the matching item. Use synchronized UTC timestamps and record observation precision and timeout. Set `receipt_basis` to `inbox_timestamp` when the item has a delivery timestamp or `first_observed` when the recipient logs the first sighting. The report shows first observation as a separate upper bound. Set `outcome` to `received`, `not_received` after observing the inbox through the timeout, or `unconfirmed` when inbox access is unavailable. Use distinct alarm and notification IDs or a unique operator reference for each inbox item. Set `notification.evidence_csv` and `data_origin` (`synthetic_tenant` or `hardware_tenant`). With `fetch_alarm_times: true` and `--env-file gateway/.env`, the analyzer can fetch the creation time and `sampleTs` by alarm ID. Capture or fetch the alarm before subsequent readings update the details. [ThingsBoard alarm REST endpoint](https://github.com/thingsboard/thingsboard/blob/master/application/src/main/java/org/thingsboard/server/controller/AlarmController.java)

  ```csv
  trial_id,device_id,crossed_utc_ms,alarm_id,alarm_created_utc_ms,alarm_sample_utc_ms,notification_id,received_utc_ms,receipt_basis,outcome,evidence_ref
  ```

- **OTA.** Use the [native CoreIOT lab procedure](coreiot/platform/OTA.md#physical-ota-acceptance-checklist) with a dedicated Yolo UNO and reviewed firmware. An authorized operator assigns the package in CoreIOT and records the UTC assignment time. Record completion only after checking the new version in the physical serial boot log and fresh telemetry after reconnection. Reference the assignment, serial and telemetry evidence. Enter `outcome` as `success` or `failed` and `reboot_confirmed` and `reconnected` as `yes`, `no` or `unknown`. Configure `ota.evidence_csv` and `ota.lab_device_id`. Repeat with a safe, reviewed baseline recovery between attempts. The benchmark analyzes those records without issuing updates. The repository's HTTPS package download check establishes package delivery separately.

  ```csv
  trial_id,device_id,started_utc_ms,completed_utc_ms,before_version,expected_version,after_version,reboot_confirmed,reconnected,outcome,evidence_ref
  ```

## 10. Report and Submission

Follow the official IoT report template. See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for detailed report ownership.

| Member | Report responsibility |
| --- | --- |
| A | Sensor layer, hardware list, wiring, firmware and device communication; build/flash guide |
| B | Architecture, functional decomposition, communication/gateway/AI layers, gateway and AI implementation; test results consolidation |
| C | Introduction, application layer, technology mapping, CoreIOT implementation, conclusion and front matter; final report consolidation |

All members contribute their own testing evidence and installation instructions.

Required submission: report PDF (`[ClassCode]_[GroupCode]_IoTReport.pdf`), GitHub repository with individual commit history, and a 5–10 minute recommended demo video. Include at least five quality IEEE-style references, technology self-assessment with evidence, contribution table totaling 100%, and disclosure of AI assistance.

## References

- Course Project Announcement — Internet of Things, Semester 261.
- Official IoT Course Project Report Template.
- [OhStem AIoT Kit](https://ohstem.vn/san-pham/aiot-kit-hoc-lap-trinh-iot-va-ai/).
