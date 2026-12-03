# CoreIOT remote control (T11): RPC, ACK correlation and command states

## 1. Path of one command

```mermaid
sequenceDiagram
    participant W as Dashboard widget
    participant C as CoreIOT 4.2.0PE
    participant G as PC gateway
    participant B as Mosquitto
    participant D as Board firmware (Person A)
    W->>C: POST /api/rpc/twoway/{deviceId} {"method":"setLamp","params":true,"timeout":10000}
    Note over W: PENDING
    C->>G: v1/devices/me/rpc/request/42 {"method":"setLamp","params":true}
    G->>B: classroom/classroom-01/cmd {"id":"cmd-…","method":"setLamp","value":true,"source":"coreiot","expiresAt":now+3500}
    B->>D: same
    D->>B: classroom/classroom-01/ack {"id":"cmd-…","ok":true,"actualState":true,"ts":null}
    B->>G: same
    G->>C: v1/devices/me/rpc/response/42 (the ACK body)
    C->>W: HTTP 200 + ACK body
    Note over W: CONFIRMED (ok:true and actualState == params)
    D->>G: fresh telemetry with "lamp":true
    G->>C: v1/devices/me/telemetry
    Note over W: "Board LED (last reported)" table updates from telemetry
```

## 2. Request

| Field | Value |
| --- | --- |
| Endpoint | `POST /api/rpc/twoway/{deviceId}` (present in the CoreIOT 4.2.0PE OpenAPI) |
| Body | `{"method": "setLamp" \| "setDoor", "params": true \| false, "timeout": 10000, "persistent": false}` |
| Methods | `setLamp` (`true` = on), `setDoor` (`true` = open). `setDoorAuto` is local-only and rejected from CoreIOT (`unsupported_method`) |
| Target | The dashboard alias. It must resolve to exactly one device: `classroom-01` (physical) or `classroom-01-sim` (sandbox) |

## 3. Response

The RPC response body is the device ACK, relayed unchanged by the gateway:

| Case | HTTP | Body | Widget state |
| --- | --- | --- | --- |
| Applied | 200 | `{"id":"cmd-…","ok":true,"actualState":true,"ts":null}` | **CONFIRMED**, if `actualState` equals the requested `params` |
| Applied, wrong state | 200 | `ok:true` with a different `actualState` (the gateway rewrites this to `ok:false`, `unexpected_state`) | **FAILED** `unexpected_state` |
| Rejected by the board | 200 | `{"ok":false,"actualState":null\|bool,"error":"device_unavailable"}` and the other codes in the [contract](COREIOT_INTEGRATION_CONTRACT.md#23-ack-device--gateway--coreiot-rpc-response) | **FAILED** `<error>` |
| No ACK within 3.5 s | 200 | `{"ok":false,"actualState":null,"error":"device_timeout"}` from the gateway | **FAILED** `device_timeout` |
| Gateway offline or not subscribed | 408 or 504 (timeout); 409 if the platform reports the device offline | none | **FAILED** `rpc_timeout` / `device_offline` |
| Invalid method or value | 200 | `ok:false`, `unsupported_method` / `invalid_value` (rejected by the gateway, never sent to the board) | **FAILED** |

Timeout layering: gateway 3.5 s < firmware deadline window 5 s < dashboard 10 s. A late ACK after the gateway's timeout is ignored. If the board did act, the next telemetry report shows it, so after any FAILED `device_timeout` check the reported `lamp`/`door` before retrying.

Correlation: the gateway creates a new command ID (`cmd-<uuid>`) per RPC request ID and keeps it per cloud session. A repeated request ID replays the stored response and is not sent again. A cloud reconnect clears all pending mappings, so old ACKs cannot answer new requests. On the board, the firmware replays a cached ACK for a repeated command ID until its deadline and does not actuate twice. Source: `shared/coreiot.py` `RpcBridge`, `firmware/src/mqtt_client.cpp` `onMessage`.

## 4. Dashboard widgets

| Widget | What it shows | File |
| --- | --- | --- |
| **Remote control (ACK-confirmed)**, custom widget type `tenant.smart_classroom_command_control` | Buttons plus a log of the last six commands, each PENDING, CONFIRMED or FAILED with the reason, command ID and round-trip time. The buttons of one actuator are disabled while its command is PENDING | `coreiot/widgets/smart-classroom-command-control.widget.json` (source in `coreiot/widgets/command-control/`) |
| Stock RPC buttons (LED ON/OFF, DOOR OPEN/CLOSE) | Fallback if the tenant does not allow custom widgets. They show transport errors only, not the ACK body | the dashboards |
| "Board LED (last reported)", "Motion, LED and door (last reported)" | Authoritative state from telemetry, with timestamp | the dashboards |

The widget never marks a command as successful because the request was submitted. CONFIRMED needs `ok === true` **and** a Boolean `actualState` equal to the request. It sends only `setLamp`/`setDoor` with Boolean params, even if the widget settings are edited. Device-supplied text is HTML-escaped. Tests: `tests/coreiot/command-control-widget.test.cjs` (9 tests) and `tests/coreiot/synthetic-pipeline.test.cjs`, which feeds real simulator ACKs into the widget logic.

Import order: **Resources → Widgets library → + → Import widget** (the widget JSON) first, then the dashboard. If the widget type is missing, the dashboard shows "widget type not found" in that cell only, and the stock buttons keep working.

## 5. Test with the simulator (synthetic, no hardware)

Run each command in its own terminal from the repository root with the sandbox token in `coreiot/.env`:

| Goal | Command | Expected widget result |
| --- | --- | --- |
| CONFIRMED | `python -m coreiot.simulator --minimal --env-file coreiot/.env` | LED ON → CONFIRMED, then the LED table shows On |
| FAILED, device error | `python -m coreiot.simulator --minimal --env-file coreiot/.env --fail-ack control_failed` | FAILED `control_failed`, state unchanged |
| FAILED, timeout | `python -m coreiot.simulator --minimal --env-file coreiot/.env --offline-device` | FAILED `device_timeout` after about 3.5 s |
| FAILED, lost ACK | `python -m coreiot.simulator --minimal --env-file coreiot/.env --drop-ack` | FAILED `device_timeout`, but the LED table changes (the command ran) |
| PENDING visible | `python -m coreiot.simulator --minimal --env-file coreiot/.env --ack-delay-ms 3000` | PENDING for about 3 s, then CONFIRMED |
| Door | `python -m coreiot.simulator --env-file coreiot/.env` (extended profile), on the **sandbox** dashboard `exports/dashboards/smart-classroom-sandbox.dashboard.json` bound to `classroom-01-sim` | DOOR OPEN/CLOSE → CONFIRMED, door table updates |

The simulator accepts only `classroom-01-sim`. Its readings and ACKs are synthetic.
