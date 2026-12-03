# CoreIOT integration contract (Person A ↔ Person B ↔ Person C)

Status: **draft for team confirmation, 2026-12-03.** Every value below was read from code, not assumed. Sources:

| Owner | Branch and commit | Files read |
| --- | --- | --- |
| A, hardware firmware | `origin/feature/yolobit-s3` @ `9420db5` (Le Tran Xuan Tao, 2026-12-03) | `firmware/include/config.h`, `firmware/src/mqtt_client.cpp`, `firmware/src/coreiot_ota.cpp`, `firmware/platformio.ini` |
| B, gateway with AI | `origin/main` @ `0ffe9dd` (`41d99ef` ai-gateway, Nam) | `gateway/bridge.py`, `ai/humidity.py` |
| Shared integration gateway | `03894f6`, the parent of A's commit, so present on A's branch | `gateway/bridge.py`, `shared/coreiot.py` |
| C, CoreIOT | `feature/coreiot` (this branch = A's tip + C's uncommitted work) | `coreiot/**` |

All four of A's environments (`yolo_uno`, `yolo_bit_s3`, `yolo_uno_coreiot_100`, `yolo_uno_coreiot_110`) compiled unmodified on 2026-12-03 with PlatformIO `espressif32@6.12.0`.

## 1. Device identity

| Build (A) | Board | `deviceId`, CoreIOT device name | Notes |
| --- | --- | --- | --- |
| `yolo_uno` (default env) | YoloUNO ESP32-S3, `boards/yolo_uno.json`, 8 MB, `default_8MB.csv` | `classroom-01` | Course board |
| `yolo_bit_s3` | Yolo:Bit S3 on `esp32-s3-devkitc-1`, 16 MB, `default_16MB.csv` | **`classroom-yolobit`** | Inherits `SMART_CLASSROOM_YOLOBIT`, which selects this ID |
| `yolo_uno_coreiot_100/110` | YoloUNO | `classroom-ota-board` | OTA lab board, credentials in NVS |
| `yolo_uno_mock` | YoloUNO | `classroom-01-sim` | Synthetic readings |
| C's simulator `python -m coreiot.simulator` | none | `classroom-01-sim` only (enforced) | Synthetic |

The CoreIOT device name must equal `deviceId`. The RuleChain rejects telemetry whose `deviceId` differs from the CoreIOT device name.

> **Mismatch M1, identity.** Person A's newest build for the Yolo:Bit S3 reports `classroom-yolobit`. The gateway default (`GATEWAY_COREIOT_DEVICE_ID`), the broker ACL (`gateway/mosquitto.demo.acl`) and the physical dashboard alias all use `classroom-01`. **Recommended fix (A, identity only, no GPIO or driver change):** add `-D SMART_CLASSROOM_DEVICE_ID=\"classroom-01\"` to `[env:yolo_bit_s3]` `build_flags`. **Fallback (C/B side):** keep `classroom-yolobit`, create that CoreIOT device and its token, start the gateway with `--device-id classroom-yolobit`, add the ACL lines, and bind the dashboard alias to it. The RuleChain already accepts `classroom-yolobit`.

## 2. Local MQTT (firmware ↔ gateway)

| Topic | Direction | Firmware QoS | Gateway QoS |
| --- | --- | --- | --- |
| `classroom/{deviceId}/telemetry` | device → gateway | 0 | subscribe 1 |
| `classroom/{deviceId}/cmd` | gateway → device | subscribe 1 | publish 1, not retained |
| `classroom/{deviceId}/ack` | device → gateway | 0 | subscribe 1 |

### 2.1 Telemetry (A, `ClassroomMQTT::publishTelemetry`)

Every 5 s (`MQTT_INTERVAL_MS`), plus right after an applied command:

```json
{"deviceId":"classroom-01","ts":null,"temperature":28.4,"humidity":63.1,"light":1840,"motion":false,
 "distance":37.5,"lamp":false,"door":false,"fwVersion":"1.0.0","mockMode":false,"doorAuto":true}
```

| Key | Type | Meaning, as implemented | Yolo:Bit S3 | YoloUNO |
| --- | --- | --- | --- | --- |
| `deviceId` | string | Build identity | `classroom-yolobit` | `classroom-01` |
| `ts` | always `null` | The gateway stamps its receipt time | ✔ | ✔ |
| `temperature`, `humidity` | number or `null` | DHT20 (°C, % RH). `null` when invalid or older than 6 s | ✔ | ✔ |
| `light` | int or `null` | Raw 12-bit ADC | ✔ GPIO 4 | ✔ GPIO 1 |
| `motion` | bool or `null` | PIR, `null` during the 30 s warm-up | ✔ GPIO 2 | ✔ GPIO 10 |
| `distance` | number or `null` | Ultrasonic, cm, 2–400 | ✔ | ✔ |
| `lamp` | bool or `null` | Firmware state of the controllable LED | **always `null`, no lamp** | on-board LED GPIO 48 |
| `door` | bool or `null` | Servo state, `true` = open | ✔ GPIO 6 | ✔ GPIO 5 |
| `fwVersion` | string | `SMART_CLASSROOM_FW_VERSION`, default `1.0.0` | ✔ | ✔ |
| `mockMode` | bool | `false` on hardware builds | ✔ | ✔ |
| `doorAuto` | bool | Only when servo and ultrasonic are both present | starts `false` | starts `true` |

The gateway forwards to CoreIOT: `deviceId`, `temperature`, `humidity`, `light`, `motion`, `distance`, `lamp`, `door`, `fwVersion`. It omits `null` values, `ts`, `mockMode` and `doorAuto`. With `--minimal` it forwards only `humidity`, `temperature`, `lamp`, `deviceId` and `fwVersion`. A `null` reading is therefore never stored as `0`. CoreIOT keeps the previous value with its older timestamp, which is why every dashboard table shows the last-report time.

> **Mismatch M2, no lamp on Yolo:Bit S3.** That build has `HAS_ONBOARD_LED=false` and `LAMP_PIN=-1`: `setLamp` returns `device_unavailable` and `lamp` is `null`. The T12 humidity→lighting automation therefore cannot actuate on the Yolo:Bit S3, though the T13 alarm still works. A's decision: run the LED demonstration on the YoloUNO build, or map a controllable output on the Yolo:Bit S3. C does not change drivers.

### 2.2 Command (gateway → device)

```json
{"id":"cmd-<uuid hex>","method":"setLamp","value":true,"source":"coreiot","expiresAt":1764750003500}
```

Firmware validation, in the order A's `onMessage` applies it:

1. Valid JSON object of at most 768 bytes. `id` is a string of 1–96 bytes. If either check fails, the command is dropped with no ACK.
2. `expiresAt` must be an integer that is later than the board clock and no more than 5 s ahead. Otherwise the ACK carries `clock_unsynchronized` (no NTP yet) or `invalid_or_expired_deadline`.
3. The same `id` within its deadline replays the cached ACK and does not actuate again.
4. `method`: `setLamp` / `setDoor` for any source. `setDoorAuto` is accepted only with `source:"gateway"`. Anything else gets `unsupported_method`. A missing `method` gets `"missing or invalid method"`; this is the only code that is not snake_case.
5. `value` must be a JSON Boolean (`invalid_value`). OTA running → `ota_in_progress`. Hardware absent → `device_unavailable`.

### 2.3 ACK (device → gateway → CoreIOT RPC response)

```json
{"id":"cmd-…","ok":true,"actualState":true,"ts":null}
{"id":"cmd-…","ok":false,"actualState":null,"ts":null,"error":"device_unavailable"}
```

Device error codes: `clock_unsynchronized`, `invalid_or_expired_deadline`, `device_busy`, `missing or invalid method`, `invalid_value`, `unsupported_method`, `ota_in_progress`, `mode_change_failed`, `lamp_owned_locally`, `device_unavailable`, `command_expired`, `control_failed`. Gateway codes: `device_timeout` (no ACK within 3.5 s), `local_broker_unavailable`, `unexpected_state` (`ok:true` but `actualState` ≠ request), `unsupported_method`, `invalid_value`, `invalid_json`, `gateway_busy`, `unknown_device`.

## 3. CoreIOT (gateway ↔ CoreIOT, per-device MQTT Device API)

| Topic | Direction | Content |
| --- | --- | --- |
| `v1/devices/me/telemetry` | gateway → CoreIOT | `{"ts": <gateway receipt ms>, "values": {…forwarded keys…}}` |
| `v1/devices/me/rpc/request/{id}` | CoreIOT → gateway | `{"method":"setLamp"\|"setDoor","params":true\|false}` |
| `v1/devices/me/rpc/response/{id}` | gateway → CoreIOT | The device ACK (§2.3) or a gateway failure of the same shape |

Credentials: the MQTT username is the CoreIOT device access token of that classroom. The gateway refuses a token equal to the direct simulator's `COREIOT_DEVICE_TOKEN`. RPC is two-way and non-persistent. The gateway ACK deadline (3.5 s) is shorter than the dashboard RPC timeout (10 s), so a missing ACK reaches the dashboard as `ok:false`, `device_timeout`, not as a platform timeout. Details: [COREIOT_RPC.md](COREIOT_RPC.md).

### 3.1 AI events (Person B)

B's gateway (`origin/main`, `python -m gateway.bridge --ai-model ai/humidity_model.json`) adds two keys to the **same** telemetry record when a six-reading window is classified:

| Key | Values |
| --- | --- |
| `aiEvent` | `stable`, `humidity_rising`, `humidity_falling`, `humidity_fluctuating` |
| `aiModel` | `humidity-centroid-v1` |

The dashboards display exactly these two keys. C's simulator can emit the same keys with `aiModel = "simulator-rule (synthetic, not the gateway model)"`, so simulated events cannot be mistaken for B's model.

> **Mismatch M3, gateway lineage.** B's AI gateway on `main` publishes commands **without `expiresAt`**, so A's firmware rejects every RPC from it (`invalid_or_expired_deadline` or `clock_unsynchronized`). The integration gateway on A's branch sends `expiresAt` but has no AI. Hardware RPC and AI events cannot both run from one gateway today. **Owner: B.** Port the five-line detector hook from `main`'s `on_local_message` (plus `ai/humidity.py` and `ai/humidity_model.json`) into the integration gateway. C changes nothing here. Until then the demo has two options. Option A: run the integration gateway for RPC, and show AI with the labelled simulator events or B's own run against `classroom-01-sim`. Option B: B's gateway for AI with RPC shown on the simulator.

## 4. Automation authority (one owner per actuator)

| Actuator | Automatic control | Manual control | Evidence |
| --- | --- | --- | --- |
| LED (`lamp`) | **CoreIOT RuleChain only**, shipped disabled (`classroomAutomationEnabled=false`, `classroomManualOverride=true`) | Dashboard RPC, gateway dashboard, device web page | A: `SMART_CLASSROOM_LIGHT_POLARITY=0` → `LAMP_LOCAL_AVAILABLE=false` (no firmware lamp automation). B: the gateway never actuates on its own |
| Door (`door`) | **Firmware only** (`doorAuto`, ultrasonic) | Dashboard `setDoor` turns `doorAuto` off until `setDoorAuto true` (gateway dashboard only) or reboot | CoreIOT never automates the door |
| Warning RGB | Firmware local indicator (humidity ≥ 60 % warning, ≥ 70 % danger) | none | Indicator only, not a controlled actuator |

Thresholds: the CoreIOT alarm and LED automation use **80 % high / 75 % recovery**. These are demonstration values in `server-attributes.example.json` and **await team confirmation**. They are configurable per device without re-importing. They differ from the firmware's 60/70 % warning colours. The team should agree on one pair or explain the difference in the report.

## 5. OTA (summary; details in [COREIOT_OTA.md](COREIOT_OTA.md))

A's client runs only in `yolo_uno_coreiot_*` builds, on the YoloUNO pin map. It polls `GET /api/v1/{token}/attributes?sharedKeys=fw_title,fw_version,fw_checksum,fw_checksum_algorithm` every 15 s and accepts only title `smart-classroom-yolouno`, `1.0.0 → 1.1.0`, SHA-256, with `fw_size` and `fw_sha256` pre-approved in NVS. It downloads `GET /api/v1/{token}/firmware?title=&version=` and reports `fw_state` on `/telemetry`. **No Yolo:Bit S3 OTA build exists**, so a YoloUNO image must not be assigned to a Yolo:Bit S3 board (mismatch M4).

## 6. Change requests

| ID | Owner | Change | Blocks |
| --- | --- | --- | --- |
| M1 | A | Identity flag for `yolo_bit_s3`, or team approval of `classroom-yolobit` | T11/T12/T13 on that board |
| M2 | A | Decide the LED demo board (YoloUNO), or a controllable lamp on the Yolo:Bit S3 | T12 hardware actuation |
| M3 | B | Merge AI into the `expiresAt`-capable integration gateway | AI events and hardware RPC together |
| M4 | A | `yolo_bit_s3_coreiot_*` environments, if OTA must run on the Yolo:Bit S3 | T14 on that board |
| M5 | A/C | Confirm whether CoreIOT requires `clientKeys` on `/attributes` (the OpenAPI marks it required). Verify with `tests/coreiot/ota_delivery.py` on `classroom-ota-virtual` | T14 metadata read |
| M6 | Team | Confirm humidity thresholds (80/75 vs 60/70) and the manual-override procedure | T12/T13 sign-off |
