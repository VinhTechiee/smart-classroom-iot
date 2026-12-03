# CoreIOT OTA firmware update (T14), Person C side

Ownership: **A** owns the firmware OTA client, the board builds and recovery. **C** owns the CoreIOT side: package validation, upload, assignment, monitoring and evidence. ArduinoOTA (`yolo_uno_ota`, LAN push from PlatformIO) is a development tool and is **not** CoreIOT OTA.

## 1. Verified mechanism (from code and the platform schema)

| Step | CoreIOT 4.2.0PE API (present in the OpenAPI snapshot) | Person A's client (`firmware/src/coreiot_ota.cpp` @ `9420db5`) |
| --- | --- | --- |
| Create package | `POST /api/otaPackage` (`SaveOtaPackageInfoRequest`: title, version, type `FIRMWARE`, deviceProfileId) | |
| Upload binary | `POST /api/otaPackage/{id}?checksumAlgorithm=SHA256&checksum=…` (multipart `file`) | |
| Assign | Device `firmwareId` (one device), not the profile | |
| Read assignment | `GET /api/v1/{token}/attributes?sharedKeys=…` | Every **15 s** after Wi-Fi connects, keys `fw_title,fw_version,fw_checksum,fw_checksum_algorithm` |
| Download | `GET /api/v1/{token}/firmware?title=&version=` | Streams into the inactive slot within 120 s. `Content-Length` must equal the NVS `fw_size` |
| Verify | | SHA-256 over the download must equal both `fw_checksum` and the NVS `fw_sha256`; then `esp_ota_end` validates the image |
| Report | `POST /api/v1/{token}/telemetry` | `fw_state`: `DOWNLOADING` → `DOWNLOADED` → `VERIFIED` → `UPDATING` → reboot → `UPDATED` (or `FAILED` + `fw_error`). `current_fw_title` and `current_fw_version` as attributes and telemetry after boot |

A's client constraints that the CoreIOT configuration must respect:

- Title **`smart-classroom-yolouno`**. It upgrades **only 1.0.0 → 1.1.0**: the versions are fixed in the source (`BASELINE`, `TARGET`).
- Builds `yolo_uno_coreiot_100` and `yolo_uno_coreiot_110` only, on the **YoloUNO** pin map. Device `classroom-ota-board`. Wi-Fi, MQTT, token, CA and approval values come from NVS namespace `classroom` (`firmware/nvs.ota.example.csv`), so the image contains no secrets.
- HTTPS with certificate validation (`cert_pem` = NVS `coreiot_ca`). The host is fixed to `https://app.coreiot.io`.
- After reboot, `UPDATED` is sent only when MQTT is connected, a fresh DHT20 reading exists and the lamp state is known. Otherwise, after 120 s: `FAILED post_boot_self_test_failed`.
- **No automatic rollback.** The application does not delay image validation, so a 1.1.0 that fails its self-test stays installed. Recovery is a USB flash of the 1.0.0 build (A's procedure).

## 2. Packages built and validated (2026-12-03, local, from A's commit `9420db5`)

`python coreiot/tools/ota_package.py --env <env> --version <v>` checks the ESP-IDF magic, **chip = ESP32-S3**, the app descriptor and **image size ≤ OTA slot** from the build's own `partitions.bin`, then prints the CoreIOT request bodies and the NVS approval values. It refuses images for another chip or that do not fit. Tests: `tests/coreiot/test_ota_package.py` (7, including one on A's real 1.1.0 build).

| Env | Version | Size (bytes) | SHA-256 | OTA slot (bytes) | Use |
| --- | --- | ---: | --- | ---: | --- |
| `yolo_uno_coreiot_100` | 1.0.0 | 1,011,648 | `8a5655a222eec93fec121795caad837c287d7ce50312d49f727253fec885065b` | 3,342,336 | Baseline (USB flash) and recovery image |
| `yolo_uno_coreiot_110` | 1.1.0 | 1,005,952 | `e600a7436515842b3c6d946ee03a2a5a0500fae6b470867381331d89a1b44f0e` | 3,342,336 | CoreIOT package |
| `yolo_bit_s3` | (1.0.0) | 847,344 | not a package | 6,553,600 | **No OTA client compiled in.** Do not use for T14 |

Binary hashes depend on the toolchain and time of build. **Re-run the validator on the exact files you upload** and use those values. The image's app descriptor is Arduino's prebuilt SDK descriptor (`arduino-lib-builder`), so the version cannot be read from the binary; the PlatformIO environment name is the binding evidence.

## 3. Procedure (development tenant, OTA lab entities only)

Authorization needed: team approval to flash `classroom-ota-board` and to assign firmware. **Never assign to `classroom-01` or at profile level.**

1. **Permissions.** Signed in, check that **OTA updates** is visible and you can create packages and edit a device's Firmware field. Record the account role.
2. **Profile and devices.** Device profile `Smart Classroom OTA Lab` (empty profile firmware). Devices `classroom-ota-virtual` (download check only) and `classroom-ota-board` (the physical lab board), each with its own token.
3. **Validate.** `python coreiot/tools/ota_package.py --env yolo_uno_coreiot_110 --version 1.1.0 > build/ota/package-1.1.0.json` (the `build/` folder is git-ignored).
4. **Package.** **OTA updates → +**: title `smart-classroom-yolouno`, version `1.1.0`, type Firmware, profile `Smart Classroom OTA Lab`, upload `firmware/.pio/build/yolo_uno_coreiot_110/firmware.bin`, checksum algorithm **SHA-256**. Compare the stored checksum with the validator's `sha256`.
5. **Virtual delivery check.** Assign 1.1.0 to `classroom-ota-virtual`, then:
   ```powershell
   $env:COREIOT_TENANT_URL = 'https://app.coreiot.io'
   $env:COREIOT_OTA_DEVICE_TOKEN = '<classroom-ota-virtual token>'   # typed locally, never committed
   python tests/coreiot/ota_delivery.py --version 1.1.0 --size 1005952 --sha256 e600a7436515842b3c6d946ee03a2a5a0500fae6b470867381331d89a1b44f0e
   Remove-Item Env:COREIOT_OTA_DEVICE_TOKEN
   ```
   Expect exit 0 and `"evidence": "package delivery"`. An HTTP 400 on the attributes request means the tenant enforces `clientKeys` ([contract M5](COREIOT_INTEGRATION_CONTRACT.md#6-change-requests)), which A must fix before the physical run.
6. **Lab board (A present).** Flash `yolo_uno_coreiot_100` over USB, write the NVS image with `fw_size=1005952` and `fw_sha256=<validator value>` ([docs/SYSTEM_INTEGRATION.md](SYSTEM_INTEGRATION.md#native-ota-demonstration-and-recovery)), and confirm `current_fw_version=1.0.0` in CoreIOT.
7. **Assign** 1.1.0 to `classroom-ota-board` only. Record the UTC time.
8. **Monitor** the device's **Latest telemetry** for `fw_state` and `fw_error`, and A's serial log. Expected within about 1 minute: `DOWNLOADING`, `DOWNLOADED`, `VERIFIED`, `UPDATING`. After reboot and self-test: `UPDATED` and `current_fw_version=1.1.0`, with fresh `fwVersion: "1.1.0"` in classroom telemetry.
9. **Regression.** Humidity, LED RPC (CONFIRMED) and reconnect on 1.1.0.
10. **Recovery rehearsal.** Clear the assignment, then USB-flash 1.0.0.

## 4. Status

| Level | Status | Evidence |
| --- | --- | --- |
| OTA configuration verified (schema, endpoints, metadata, package validity) | **PASS** (offline) | `test_platform_compatibility.py`, `test_ota_package.py`, validator output above |
| OTA delivery verified on a virtual device | **PENDING** (tenant + token) | step 5 output |
| OTA simulator verified | **PARTIAL** | `tests/coreiot/test_ota_delivery.py` (existing mock-HTTP tests of the delivery verifier). No device-side OTA simulator exists |
| OTA physical update verified | **PENDING** (A, lab board, authorization) | steps 6–9: serial log, `fw_state` timeline, post-boot `fwVersion` |

Risks for the demo: M4 (the Yolo:Bit S3 has no OTA build), M5 (`clientKeys`), no automatic rollback, and a fixed 1.0.0 → 1.1.0 path, so a 1.0.0 board must be reflashed over USB before a second rehearsal.
