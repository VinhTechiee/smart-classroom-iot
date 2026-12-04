# Classroom firmware

Use `pio run -d firmware -e yolo_uno` from the repository root for the physical classroom. The default build enables DHT20, light, PIR, ultrasonic distance, servo door, LCD, and independent lamp and RGB outputs. See the [system integration guide](../docs/SYSTEM_INTEGRATION.md) for the provisional pin map, electrical checks, broker setup, upload procedures, and native CoreIOT OTA lab builds.

## Yolo:Bit S3 OTA over Wi-Fi

Use the Yolo:Bit S3 with 16 MB flash. Set Wi-Fi, local MQTT, and a nonempty `OTA_PASSWORD` in your ignored `firmware/include/secrets.h`. Keep the computer and board on the same network.

1. Set `#define SMART_CLASSROOM_FW_VERSION "1.0.0"` in the ignored `firmware/include/config.local.h`. Flash the baseline over USB and watch serial for `OTA initialized` and the board IP.

   ```powershell
   $boardPort = Read-Host 'Board COM port'
   pio run -d firmware -e yolo_bit_s3 -t upload --upload-port $boardPort
   ```

2. Set `#define SMART_CLASSROOM_FW_VERSION "1.1.0"` in the ignored `firmware/include/config.local.h`. Upload the new build using the same password as the running baseline.

   ```powershell
   $boardIp = Read-Host 'Board Wi-Fi IP'
   $env:OTA_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'OTA password' -AsSecureString)).Password
   try {
       pio run -d firmware -e yolo_bit_s3_ota -t upload --upload-port $boardIp
   } finally {
       Remove-Item Env:OTA_PASSWORD
   }
   ```

3. After the upload reports success, open `http://<board-ip>/api/status` and confirm `fwVersion` is `1.1.0` and sensor readings are present. The local gateway dashboard should receive the same version in its next telemetry report.

This demo uses ArduinoOTA on the LAN. The separate CoreIOT OTA lab environments use the Yolo UNO hardware configuration.
