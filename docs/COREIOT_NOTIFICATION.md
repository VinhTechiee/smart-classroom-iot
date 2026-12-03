# CoreIOT threshold notifications (T13)

## 1. Design

```mermaid
flowchart LR
    T["Fresh humidity telemetry"] --> R["Humidity RuleChain<br/>(see COREIOT_RULECHAIN.md)"]
    R -- "≥ 80 % RH" --> A["Create alarm<br/>Classroom High Humidity · MAJOR"]
    R -- "≤ 75 % RH" --> C["Clear alarm"]
    A -- "alarm CREATED" --> N["Notification rule<br/>Smart Classroom - High Humidity Alarm"]
    C -- "alarm CLEARED" --> N
    N --> W["Web notification<br/>approved CoreIOT user inbox"]
```

| Requirement | How it is met |
| --- | --- |
| Threshold alert | The RuleChain creates `Classroom High Humidity` (MAJOR) on a fresh, valid reading at or above `classroomHumidityHigh` (default 80 % RH) |
| Recovery notification | The rule triggers on `CREATED` **and** `CLEARED`. A reading at or below `classroomHumidityRecovery` (75 %) clears the alarm and sends one "cleared" notice |
| Deduplication and suppression | CoreIOT keeps one active alarm per type and originator. Repeated high readings update that alarm and do not create a new one, so **no repeat notifications**. Readings between 75 and 80 % hold the state. Stale, future, invalid or non-numeric readings never reach the alarm nodes. Severity is constant (MAJOR), so `SEVERITY_CHANGED` never fires |
| Correct device identity | Template uses `${alarmOriginatorName}` (the CoreIOT device name = `deviceId`) |
| Correct timestamp | The Web notification carries its own creation time. The alarm details carry `sampleTs` (the telemetry timestamp) and `humidity` |
| Correct content | Subject `Humidity alarm ${action}: ${alarmOriginatorName}`. Body names the alarm type, action (`created` / `cleared`), severity, status and alarm ID |

Assets (all validated against the CoreIOT 4.2.0PE schema by `tests/coreiot/test_platform_compatibility.py`):

| File | REST endpoint | Placeholders to replace |
| --- | --- | --- |
| `coreiot/exports/notifications/high-humidity.notification-target.json` | `POST /api/notification/target` | `${demoUserId}`, the UUID of one approved CoreIOT user |
| `coreiot/exports/notifications/high-humidity.notification-template.json` | `POST /api/notification/template` | none |
| `coreiot/exports/notifications/high-humidity.notification-rule.json` | `POST /api/notification/rule` | `${notificationTemplateId}`, `${notificationTargetId}` |

The rule is saved **disabled**. No recipient, e-mail address or user ID is committed.

## 2. Configure a real test recipient (tenant, signed in)

1. **Notification center → Recipients → Add**: name `Smart Classroom Demo Recipient`, type *Platform users*, filter *User list*, then select the approved team member. Ask them to confirm that Web notifications are on in their profile.
2. **Templates → Add**: name `Smart Classroom - High Humidity`, type *Alarm*, delivery method *Web*. Copy the subject and body from the template JSON.
3. **Rules → Add**: name `Smart Classroom - High Humidity Alarm`, trigger *Alarm*, the template above, alarm type `Classroom High Humidity`, severity *Major*, **Notify on: Alarm created, Alarm cleared**. One immediate escalation stage to the recipient. Check other rules (for example a default "New alarm" rule) for overlap with the same user, then enable.
4. E-mail delivery is optional. It needs the tenant's mail server and an approved address and is not part of the committed assets.

## 3. Test procedure and evidence levels

Synthetic, sandbox device `classroom-01-sim`:

```powershell
python -m coreiot.simulator --minimal --env-file coreiot/.env --scenario threshold-cycle --interval-ms 15000
```

The scenario publishes 70, 79, 80, 85, 77, 75, 72, 80, 83, 75, 70 % RH, one value every 15 s, then holds 70.

| Step | Reading | Expected alarm | Expected new notifications |
| --- | --- | --- | --- |
| 1–2 | 70, 79 | none | 0 |
| 3 | 80 | alarm #1 opens | 1 (`created`) |
| 4–5 | 85, 77 | #1 stays active | 0 |
| 6 | 75 | #1 cleared | 1 (`cleared`) |
| 7 | 72 | none | 0 |
| 8–9 | 80, 83 | alarm #2 opens, stays | 1 (`created`) |
| 10–11 | 75, 70 | #2 cleared | 1 (`cleared`) |

Record each level separately. A later level never follows from an earlier one.

| Level | What proves it | Where to look | Current status |
| --- | --- | --- | --- |
| L0 Logic | The same sequence through the exported scripts | `tests/coreiot/t12-t13-scenarios.test.cjs`, `synthetic-pipeline.test.cjs` | **PASS** (local, synthetic) |
| L1 Rule triggered | Alarm IDs created and cleared in order | Device → Alarms (status history) | **PENDING** (tenant) |
| L2 Message generated | One entry per alarm event | Notification center → **Sent** (status) | **PENDING** (tenant) |
| L3 Delivered | Sent entry shows delivered with no error for method WEB | Notification center → Sent → details | **PENDING** (tenant) |
| L4 Received | The recipient's own inbox (bell → Inbox → All) shows four messages with the right device name and action, captured by the recipient | Recipient screenshot with personal data removed | **PENDING** (tenant + recipient) |

A RuleChain debug log or an alarm entry is **not** evidence of delivery or receipt.

## 4. Limitations

- Web delivery only. E-mail, SMS and mobile need tenant configuration that has not been verified.
- Thresholds 80/75 are demonstration values awaiting team confirmation ([contract M6](COREIOT_INTEGRATION_CONTRACT.md#6-change-requests)).
- A device that stops reporting keeps its alarm state. The optional platform trigger `DEVICE_ACTIVITY` (valid in the 4.2.0PE schema) could add an offline notice later; it is not configured.
