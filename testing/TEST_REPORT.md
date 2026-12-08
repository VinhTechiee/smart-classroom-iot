# Chapter 4 · Testing and Evaluation

Run `20261204T101906Z-a2c9b0a7`, started 2026-12-04T10:19:06.922270+00:00 in **simulator** mode. [Summary CSV](results/summary.csv) · [Summary JSON](results/summary.json)

> **Evidence notice.** No result in this report is hardware-verified. Each scenario states its evidence level. SIMULATED results come from one PC and do not measure the physical classroom.

## 4.1 Test Environment and Scenarios

### 4.1.1 Hardware and software configuration

**Table 4.1.** Hardware and network configuration.

| Item | Value |
| --- | --- |
| hardware | None. All components on one PC |
| device | gateway.simulator.SimulatedDevice (synthetic readings and ACKs) |
| broker | aMQTT 0.11.3 on 127.0.0.1 (loopback) |
| cloud | MQTT client on the loopback broker standing in for CoreIOT |

**Table 4.2.** Software configuration.

| Item | Value |
| --- | --- |
| OS | Windows-11-10.0.26300-SP0 |
| CPU | Intel64 Family 6 Model 183 Stepping 1, GenuineIntel |
| Python | 3.12.16 |
| source revision | a449dc9 with working tree changes |
| paho-mqtt | 2.1.0 |
| matplotlib | 3.10.3 |
| PyYAML | 6.0.2 |
| timer | time.perf_counter, resolution 100 ns |
| config | testing/config.ai-origin-main.yaml |

### 4.1.2 Test scenarios

**Table 4.3.** Scenarios, repetitions, pass criteria and evidence level.

| Scenario | Method | Observations | Pass criterion | Evidence level |
| --- | --- | ---: | --- | --- |
| Sensor-to-cloud telemetry latency | Synthetic reading through local MQTT, gateway and MQTT receiver. | 30 | Each of the 30 requested trials yields a correlated receipt (at least 30 valid). | SIMULATED - same host |
| RPC control latency | Same-host CoreIOT MQTT peer sends two-way lamp RPC to the simulated device. | 30 | Every command returns a correlated successful ACK with the requested state, no timeouts, and at least 30 valid latency trials. | SIMULATED - same host |
| MQTT delivery rate | PC publisher to PC subscriber through the configured MQTT broker. | 3000 | Delivery rate at least 100% of accepted publications with no publish failures, over at least 30 batches. | SIMULATED - same-host loopback broker |
| Gateway AI classification | Humidity-event classification by the PC gateway model on held-out six-reading windows. | 128 | Stored model reproduces from the training partition only, every held-out window is classified, at least 30 windows are timed. | OFFLINE (PC) - synthetic held-out data |
| Humidity notification response time | Time the CoreIOT humidity alarm and approved Web inbox. | 0 | Every trial has recipient-inbox confirmation of delivery, no confirmed non-delivery or invalid evidence, and at least 30 confirmed deliveries. | Not measured |
| OTA update duration | Native CoreIOT assignment to first verified post-reboot telemetry. | 0 | Every attempt reaches the expected version with confirmed reboot and reconnection, with at least 2 successful updates. | Not measured |

Sensor-to-cloud telemetry latency, RPC control latency, MQTT delivery rate: **30** repetitions each (trials, or batches for MQTT).

Each latency metric needs at least **30** valid trials to pass.

### 4.1.3 Statistics

Each latency and duration metric reports the number of valid trials, mean, minimum, maximum, median, sample standard deviation and P95 (linear interpolation between order statistics). Failed, timed-out and invalid trials are excluded from these statistics and counted separately. They are never replaced by zero. Rates report numerator, denominator and percentage. A dash means no valid observation exists.

## 4.2 Measurement Results

**Table 4.4.** Latency and duration summary (valid trials only).

| Scenario | Metric | Unit | Valid / trials | Mean | Min | Max | Median | Std dev | P95 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sensor-to-cloud telemetry latency | latency | ms | 30 / 30 | 11.88 | 10.38 | 43.49 | 10.81 | 5.973 | 11.05 |
| RPC control latency | gateway to device | ms | 30 / 30 | 0.8214 | 0.6268 | 1.223 | 0.7848 | 0.1518 | 1.124 |
| RPC control latency | RPC to ACK | ms | 30 / 30 | 37.39 | 10.9 | 57.33 | 52.05 | 21.67 | 56.98 |
| RPC control latency | client round trip | ms | 30 / 30 | 59.61 | 31.53 | 104.3 | 74.54 | 23.14 | 78.08 |
| MQTT delivery rate | throughput | messages/s | 30 / 30 | 597.5 | 515.6 | 628.3 | 600.4 | 23.21 | 624.5 |
| Gateway AI classification | inference | ms | 128 / 128 | 0.00709 | 0.0053 | 0.0562 | 0.0066 | 0.004431 | 0.007665 |

**Table 4.5.** Rate summary.

| Scenario | Metric | Numerator | Denominator | % |
| --- | --- | ---: | ---: | ---: |
| RPC control latency | timeout rate | 0 | 30 | 0 |
| RPC control latency | command failure rate | 0 | 30 | 0 |
| MQTT delivery rate | delivery rate | 3000 | 3000 | 100 |
| Gateway AI classification | accuracy | 109 | 128 | 85.16 |
| Gateway AI classification | macro precision | — | — | 87.08 |
| Gateway AI classification | macro recall | — | — | 85.16 |
| Gateway AI classification | macro f1 | — | — | 84.23 |

### Sensor-to-cloud telemetry latency · PASS

Evidence level: **SIMULATED - same host**. Raw observations: **30**. [Raw CSV](results/raw/20261204T101906Z-a2c9b0a7-telemetry.csv)

**Table 4.6.** Sensor-to-cloud telemetry latency: all measured distributions.

| Metric | Unit | Trials | Valid | Excluded | Mean | Min | Max | Median | Std dev | P95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| latency | ms | 30 | 30 | 0 | 11.88 | 10.38 | 43.49 | 10.81 | 5.973 | 11.05 |

**Table 4.7.** Sensor-to-cloud telemetry latency: scenario details.

| Detail | Value |
| --- | --- |
| attempted trials | 30 |
| unobserved trials | 0 |
| ok | 30 |

![Telemetry latency per trial (left) and its distribution (right). Lines mark the mean and P95.](charts/20261204T101906Z-a2c9b0a7-telemetry-latency.png)

**Figure 4.1.** Telemetry latency per trial (left) and its distribution (right). Lines mark the mean and P95. (SIMULATED - same host)

### RPC control latency · PASS

Evidence level: **SIMULATED - same host**. Raw observations: **30**. [Raw CSV](results/raw/20261204T101906Z-a2c9b0a7-rpc.csv)

**Table 4.8.** RPC control latency: all measured distributions.

| Metric | Unit | Trials | Valid | Excluded | Mean | Min | Max | Median | Std dev | P95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gateway processing | ms | 30 | 30 | 0 | 0.06437 | 0.054 | 0.0849 | 0.06385 | 0.007035 | 0.07857 |
| gateway to device | ms | 30 | 30 | 0 | 0.8214 | 0.6268 | 1.223 | 0.7848 | 0.1518 | 1.124 |
| device processing | ms | 30 | 30 | 0 | 0.03421 | 0.0226 | 0.0541 | 0.03175 | 0.008219 | 0.05277 |
| device to gateway ACK | ms | 30 | 30 | 0 | 36.47 | 9.945 | 56.43 | 51.19 | 21.71 | 56.22 |
| RPC to ACK | ms | 30 | 30 | 0 | 37.39 | 10.9 | 57.33 | 52.05 | 21.67 | 56.98 |
| client round trip | ms | 30 | 30 | 0 | 59.61 | 31.53 | 104.3 | 74.54 | 23.14 | 78.08 |

**Table 4.9.** RPC control latency: rates.

| Metric | Numerator | Denominator | % |
| --- | ---: | ---: | ---: |
| timeout rate | 0 | 30 | 0 |
| command failure rate | 0 | 30 | 0 |

**Table 4.10.** RPC control latency: scenario details.

| Detail | Value |
| --- | --- |
| device id | chapter4-sim |
| attempted trials | 30 |
| successful commands | 30 |
| failed commands | 0 |
| timed out commands | 0 |

![Latency of each RPC stage over the valid trials, on a logarithmic axis.](charts/20261204T101906Z-a2c9b0a7-rpc-stages.png)

**Figure 4.2.** Latency of each RPC stage over the valid trials, on a logarithmic axis. (SIMULATED - same host)

![Gateway and client RPC round trips per trial. Crosses on the axis mark failed commands.](charts/20261204T101906Z-a2c9b0a7-rpc-trials.png)

**Figure 4.3.** Gateway and client RPC round trips per trial. Crosses on the axis mark failed commands. (SIMULATED - same host)

### MQTT delivery rate · PASS

Evidence level: **SIMULATED - same-host loopback broker**. Raw observations: **3000**. [Raw CSV](results/raw/20261204T101906Z-a2c9b0a7-mqtt.csv)

**Table 4.11.** MQTT delivery rate: all measured distributions.

| Metric | Unit | Trials | Valid | Excluded | Mean | Min | Max | Median | Std dev | P95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| delivery | % | 30 | 30 | 0 | 100 | 100 | 100 | 100 | 0 | 100 |
| throughput | messages/s | 30 | 30 | 0 | 597.5 | 515.6 | 628.3 | 600.4 | 23.21 | 624.5 |

**Table 4.12.** MQTT delivery rate: rates.

| Metric | Numerator | Denominator | % |
| --- | ---: | ---: | ---: |
| delivery rate | 3000 | 3000 | 100 |

**Table 4.13.** MQTT delivery rate: scenario details.

| Detail | Value |
| --- | --- |
| qos | 1 |
| messages per trial | 100 |
| delivery window s | 1 |
| minimum delivery pct | 100 |
| attempted | 3000 |
| published | 3000 |
| unique received | 3000 |
| missing | 0 |
| duplicates | 0 |
| received total | 3000 |
| publish failures | 0 |

![Unique messages delivered per batch (top) and delivery throughput per batch (bottom).](charts/20261204T101906Z-a2c9b0a7-mqtt-delivery.png)

**Figure 4.4.** Unique messages delivered per batch (top) and delivery throughput per batch (bottom). (SIMULATED - same-host loopback broker)

### Gateway AI classification · PASS

Evidence level: **OFFLINE (PC) - synthetic held-out data**. Raw observations: **128**. [Raw CSV](results/raw/20261204T101906Z-a2c9b0a7-ai.csv)

**Table 4.14.** Gateway AI classification: all measured distributions.

| Metric | Unit | Trials | Valid | Excluded | Mean | Min | Max | Median | Std dev | P95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| inference | ms | 128 | 128 | 0 | 0.00709 | 0.0053 | 0.0562 | 0.0066 | 0.004431 | 0.007665 |

**Table 4.15.** Gateway AI classification: rates.

| Metric | Numerator | Denominator | % |
| --- | ---: | ---: | ---: |
| precision[stable] | 32 | 37 | 86.49 |
| recall[stable] | 32 | 32 | 100 |
| f1[stable] | 64 | 69 | 92.75 |
| precision[humidity rising] | 28 | 34 | 82.35 |
| recall[humidity rising] | 28 | 32 | 87.5 |
| f1[humidity rising] | 56 | 66 | 84.85 |
| precision[humidity falling] | 31 | 39 | 79.49 |
| recall[humidity falling] | 31 | 32 | 96.88 |
| f1[humidity falling] | 62 | 71 | 87.32 |
| precision[humidity fluctuating] | 18 | 18 | 100 |
| recall[humidity fluctuating] | 18 | 32 | 56.25 |
| f1[humidity fluctuating] | 36 | 50 | 72 |
| macro precision | — | — | 87.08 |
| macro recall | — | — | 85.16 |
| macro f1 | — | — | 84.23 |
| accuracy | 109 | 128 | 85.16 |

**Table 4.16.** Gateway AI classification: scenario details.

| Detail | Value |
| --- | --- |
| model version | humidity-centroid-v1 |
| model file | humidity_model.json |
| model sha256 | 1662131cb47da5b58a459d328d64d4b94179f40b7bc8658692887ed94762dece |
| module source | 0ffe9dd |
| data origin | synthetic |
| dataset | held-out sessions of ai.train synthetic generator |
| seed | 261 |
| training windows | 512 |
| training sessions | 128 |
| samples | 128 |
| evaluation sessions | 32 |
| window size | 6 |
| features | mean_change, mean_absolute_step |
| held out verified | yes |
| training overlap | 0 |
| matches training report | yes |
| warmup | 10 |
| timer resolution ns | 100 |
| execution | CPython on the PC gateway host (not TinyML, not on the ESP32) |

![Held-out confusion matrix: window counts and the share of each actual class (row).](charts/20261204T101906Z-a2c9b0a7-ai-confusion-matrix.png)

**Figure 4.5.** Held-out confusion matrix: window counts and the share of each actual class (row). (OFFLINE (PC) - synthetic held-out data)

![Distribution of single-window inference time on the gateway PC.](charts/20261204T101906Z-a2c9b0a7-ai-inference-time.png)

**Figure 4.6.** Distribution of single-window inference time on the gateway PC. (OFFLINE (PC) - synthetic held-out data)

### Humidity notification response time · MANUAL REQUIRED

Evidence level: **Not measured**. Raw observations: **0**.

No figure: this run collected no valid observations for this scenario.

### OTA update duration · MANUAL REQUIRED

Evidence level: **Not measured**. Raw observations: **0**.

No figure: this run collected no valid observations for this scenario.

## 4.3 Evaluation

### 4.3.1 Results against the pass criteria

**Table 4.17.** Scenario outcome, evidence level and hardware verification.

| Scenario | Status | Evidence level | Hardware-verified | Still required for hardware evidence |
| --- | --- | --- | --- | --- |
| Sensor-to-cloud telemetry latency | PASS | SIMULATED - same host | No | Lab board with the measurement firmware, CoreIOT receipt RuleChain node, documented clock sync. |
| RPC control latency | PASS | SIMULATED - same host | No | Lab board with the measurement firmware, CoreIOT REST access and `--confirm-lab-rpc`. |
| MQTT delivery rate | PASS | SIMULATED - same-host loopback broker | No | Hardware-mode run through the lab broker over the classroom network. |
| Gateway AI classification | PASS | OFFLINE (PC) - synthetic held-out data | No | Labeled real classroom humidity recordings (`session,label,rh1..rh6`). |
| Humidity notification response time | MANUAL REQUIRED | Not measured | No | CoreIOT tenant with the humidity rule and approved-recipient inbox evidence. |
| OTA update duration | MANUAL REQUIRED | Not measured | No | Isolated OTA lab board, reviewed 1.0.0 and 1.1.0 images, operator evidence CSV. |

PASS applies only to the evidence level shown. SKIPPED and MANUAL REQUIRED mean the evidence is pending, not that the feature failed.

### 4.3.2 Discussion

**Sensor-to-cloud telemetry latency.** Median latency was 10.81 ms (mean 11.88 ms, P95 11.05 ms, maximum 43.49 ms) over 30 of 30 trials. The maximum exceeds twice the P95, so isolated outliers raise the mean. The median better represents a typical reading.
- The receiver stands in for CoreIOT. This measures the same host with a monotonic clock.

**RPC control latency.** The largest median stage was device to gateway ACK at 51.19 ms (range 9.945–56.43 ms) of the 52.05 ms median gateway round trip. 0 of 30 commands timed out and 0 failed in total.
- All latency stages use the same-host monotonic performance counter.
- The gateway run loop polls the cloud and local MQTT clients in turn (each loop(timeout=0.025)) and sleeps 10 ms per pass, so a message can wait for the other client's poll to end.

**MQTT delivery rate.** 3000 of 3000 accepted publications arrived (100 %), with 0 missing, 0 duplicates and 0 publish failures. Throughput averaged 597.5 messages/s (range 515.6–628.3).

**Gateway AI classification.** Accuracy was 85.16 % (109/128 windows) and macro-F1 84.23 %. The weakest class was `humidity_fluctuating` (F1 72 %, recall 56.25 %). The most frequent error was `humidity_fluctuating` classified as `humidity_falling` (8 windows). Median inference took 0.0066 ms (6.6 µs), P95 0.007665 ms.
- Inference time covers HumidityModel.predict on one six-reading window: feature extraction and nearest-centroid search, as called by the gateway. Model loading is excluded.
- Accuracy describes synthetic sessions from ai.train, not classroom sensor recordings.
- No accuracy target is configured. PASS means the evaluation ran on verified held-out data.

**Humidity notification response time.** 
- A recipient inbox record provides delivery evidence. Alarm creation and Sent status measure platform processing.
- Follow the README inbox procedure and supply a notification evidence CSV.

**OTA update duration.** 
- The analyzer reads evidence only. Use the documented native OTA lab procedure and capture serial boot and reconnection evidence.
- Provide operator evidence from an isolated OTA lab board in hardware mode.

### 4.3.3 Limitations

- Simulated scenarios run every component on one PC over loopback MQTT, with an MQTT client standing in for CoreIOT. They measure the gateway software path. They exclude Wi-Fi, the Internet link, CoreIOT processing, ESP32 sensor sampling and actuator motion, so they are not end-to-end hardware latency.
- The loopback aMQTT broker differs from the lab Mosquitto broker, and loopback TCP has no wireless loss. The delivery rate is an upper bound for the classroom network.
- The classifier was evaluated on synthetic sessions from `ai.train`. Its accuracy on real classroom humidity recordings was not measured.
- The AI package was loaded from a copy of revision `0ffe9dd` because this branch does not contain `ai/`. The gateway bridge on this branch does not call the model.
- Each inference time carries up to 100 ns of timer quantization, about 1.5 % of the median. Single-window timings also include interpreter and scheduler noise, which the occasional slow outlier reflects.
- Humidity notification response time was not measured in this run (MANUAL REQUIRED). Requires: CoreIOT tenant with the humidity rule and approved-recipient inbox evidence.
- OTA update duration was not measured in this run (MANUAL REQUIRED). Requires: Isolated OTA lab board, reviewed 1.0.0 and 1.1.0 images, operator evidence CSV.
- Each figure comes from one run on one host (Windows-11-10.0.26300-SP0). Background load and operating system scheduling add jitter that a repeat run will not reproduce.
