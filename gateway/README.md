# PC gateway

The gateway forwards telemetry from a classroom on the local MQTT broker to its CoreIOT device. CoreIOT RPCs go to the same classroom, and the matching application ACK completes each request. The default profile covers relative humidity and the board LED. Measured temperature is optional. The [interface contract](../shared/PROTOCOL.md) defines local topics and [CoreIOT integration](../coreiot/INTEGRATION.md) defines cloud topics.

## Read the gateway code

Start with [`bridge.py`](bridge.py). `on_local_message()` receives a message from the board. `receive_sample()` prepares sensor data for CoreIOT and adds the AI label when enabled. In the opposite direction, `on_rpc()` turns a CoreIOT request into a board command. The board sends an ACK with the command ID so the gateway can reply to the matching CoreIOT request.

[`mqtt_link.py`](mqtt_link.py) handles the MQTT connection, subscribe, publish and reconnect for both the bridge and the web dashboard. Its `pump()` method gives Paho time to send and receive messages from one broker.

## Run locally

From the repository root in PowerShell, install the dependency and start Mosquitto on `127.0.0.1:1883`. If Mosquitto is already running as a service, use that instance.

```powershell
python -m pip install -r gateway/requirements.txt
& "$env:ProgramFiles\mosquitto\mosquitto.exe" -v
```

In separate PowerShell windows, start the synthetic device, monitor reported readings and send one LED command.

```powershell
python gateway/simulator.py --minimal --humidity 65
python gateway/main.py
python gateway/main.py --set-lamp on
```

The monitor prints `humidity=65.0 % RH` and `lamp=False` at startup. After the command arrives it prints an ACK with `ok:true` and a new `lamp=True` reading. Send `--set-lamp off` to restore the original state. Use `--host`, `--port` and `--device-id` in the two scripts to select another local route. For a local broker that requires credentials, set `GATEWAY_MQTT_USERNAME` and `GATEWAY_MQTT_PASSWORD` in their launch environments.

## Custom dashboard (T10 and N06)

### Run with the physical board

Connect the PC to a network that can reach the same MQTT broker as the board. Use `gateway/.env.realtime` with the broker host, port and gateway MQTT credentials. Set `GATEWAY_COREIOT_DEVICE_ID` or `COREIOT_DEVICE_ID` to the firmware's MQTT device ID, normally `classroom-01`. The web app connects to classroom MQTT directly and needs no CoreIOT token.

```powershell
python -m gateway.web --env-file gateway/.env.realtime --port 8080
```

Open `http://127.0.0.1:8080`. Wait for the page to show the device and **Receiving data**. Check temperature, humidity, raw light (ADC), distance (cm), PIR, and the firmware version. A missing sensor reading displays `—` or `No data yet`. The page labels the board's reported mode when it receives `mockMode`.

Each sensor card shows its AI trend or PIR activity after six valid readings. The local web process uses the bundled humidity model and the same analysis as the bridge. See [sensor analysis](../ai/README.md#additional-sensors) for the labels and how the numeric scales were chosen.

Use **On** and **Off** to test the LED and **Open** and **Close** to test the servo. A manual door command switches it to manual mode. Select **Auto** to restore distance-based door control if the firmware reports `doorAuto`.

`GET /` serves the page and `GET /sensors` returns the latest readings and recent events. The page polls every 1.5 seconds. The controls send JSON Booleans to `/led`, `/door`, or `/door-auto`. The gateway publishes a command with a 3.5-second `expiresAt` deadline and updates the display when it receives the matching ACK. The board needs synchronized time to accept commands. Its next telemetry confirms the reported state. Commands are disabled after 15 seconds without telemetry or if the broker disconnects.

The event log records changes reported by PIR, LED, door, and door mode. It shows the latest 40 events for the selected classroom and keeps them across restarts in `build/gateway/events.sqlite3`. Missing readings and repeated states create no entry. The first reading establishes the initial state. Use `--events-db` to choose another local database.

### Try all local dashboard features

With Mosquitto and `gateway/requirements.txt` installed, run this from the repository root.

```powershell
python -m gateway.demo_web
```

Open `http://127.0.0.1:8081`. The script starts a loopback Mosquitto instance, the `classroom-web-demo` simulator, and the dashboard. Every three seconds the simulator varies temperature, humidity, light, PIR, and distance. The first trend labels appear about 15 seconds after the first reading. Try the LED and manual servo buttons and watch the event log. After clicking **Auto**, the simulated door opens at 15 cm or less and closes at 25 cm or more. Press `Ctrl+C` in PowerShell to stop the demo processes.

Use `--port 8082` if port 8081 is occupied. For an automatic check that exits after testing the readings, controls, automatic door, event log, and trend labels, run `python -m gateway.demo_web --check`.

See *ESP32 WebServer*, slides 12, 33, 36 and 39, and the Lab 4 `mainserver.cpp` handlers for the HTTP pattern. In Lab 4 the web server runs on the board, which maps to T07 in the project announcement. This dashboard runs on the PC gateway, which maps to T10. *IoT Gateway and Rule Chain*, slides 4 and 8–10, covers the local broker and Python MQTT client. Its `v1/gateway/*` API in slides 13–18 belongs to the separate CoreIOT Gateway integration described under [T15](../coreiot/minimal/GATEWAY.md).

In [`web.py`](web.py), `handle_root()` serves the page, `handle_sensors()` returns the JSON snapshot, and `handle_command()` handles the control buttons. In [`index.html`](index.html), `refreshSensors()` periodically reads `/sensors` and `sendCommand()` posts the selected value. These are the entry points to follow when comparing the dashboard with the Lab 4 handlers and browser script.

## View the physical device through CoreIOT

When the board is already reporting to CoreIOT, `--coreiot` lets the PC dashboard read its **Latest telemetry** using HTTPS. This mode displays stored sensor values, reported actuator states, and recent analysis from the bridge. LED and door buttons are disabled in this view. [Latest telemetry REST API](https://thingsboard.io/docs/reference/rest-api/#get-latest-values)

Open the physical device in CoreIOT **Devices**, copy its device ID (UUID), and put it in an ignored `gateway/.env.coreiot-web` file. Set `COREIOT_DEVICE_ID` to the label for the device. Set `COREIOT_REST_AUTH` to a `Bearer` or supported `ApiKey` header value for an account with permission to read that device. Use the signed-in CoreIOT tenant URL and keep the credential in your local configuration.

```dotenv
COREIOT_TENANT_URL=https://app.coreiot.io
COREIOT_DEVICE_ID=classroom-01
COREIOT_DEVICE_UUID=
COREIOT_REST_AUTH=
```

```powershell
python -m gateway.web --coreiot --env-file gateway/.env.coreiot-web --port 8081
```

Open `http://127.0.0.1:8081`. Compare the reported values and timestamp with **Latest telemetry** for the same physical device. The local MQTT dashboard remains available through `python -m gateway.web`.

## Connect to the CoreIOT sandbox

Copy `gateway/.env.example` to `gateway/.env` if the latter does not exist. In your local editor, set the MQTT endpoint and device access token provided by Member C. Use the approved sandbox endpoint and its TLS settings. Use a single client with the sandbox token and keep automation disabled for the initial LED test. See the [sandbox setup](../coreiot/docs/PLATFORM_DEPLOYMENT.md#2-configure-the-endpoint-and-local-credentials).

```powershell
if (-not (Test-Path gateway/.env)) { Copy-Item gateway/.env.example gateway/.env }
```

Run each command in a separate PowerShell window.

```powershell
python gateway/simulator.py --minimal --device-id classroom-01-sim --humidity 65
python -m gateway.bridge --env-file gateway/.env
```

In CoreIOT, confirm that the dashboard for `classroom-01-sim` shows 65% RH. Press **LED ON** and **LED OFF**. Compare the cloud request ID, the gateway's local command ID, the ACK Boolean, and fresh `lamp` telemetry. To exercise the local ACK timeout, restart the simulator with `--drop-ack`. The gateway reports `device_timeout` after about 3.5 seconds, and the device can still report an updated `lamp` if the command was applied.

For changing readings, stop the fixed simulator and start it in random mode. Each publication includes random humidity from 0 to 100% RH and temperature from 20 to 40 °C, including in minimal mode. The default interval is 5 seconds.

```powershell
python gateway/simulator.py --minimal --device-id classroom-01-sim --random
```

Add `--ai-model ai/humidity_model.json` to the bridge command to publish the humidity classification as `aiEvent` and `aiModel`. With `--extended`, the bridge also publishes temperature, light, distance trends and PIR activity. See [T09 training and demo](../ai/README.md) for the labels and evaluation.

Run one gateway process per configured classroom and token. For the physical classroom, configure `classroom-01` and its own token. The firmware must publish and subscribe to `classroom/classroom-01/{telemetry,cmd,ack}` and identify itself as `classroom-01`. Use Unix milliseconds for a synchronized device or `ts:null` for an unsynchronized device. To send light, motion, distance and door readings to CoreIOT and accept `setDoor` RPCs, start the bridge with `--extended`. Fields with missing or null readings are omitted from forwarded telemetry.

## Verification

```powershell
python -m unittest discover -s tests/coreiot -p 'test_*.py'
python -m unittest discover -s tests/gateway -p 'test_*.py'
```

Local MQTT test records use synthetic readings. Follow the [verification record](../coreiot/docs/VERIFICATION.md) for signed-in sandbox and hardware evidence.
