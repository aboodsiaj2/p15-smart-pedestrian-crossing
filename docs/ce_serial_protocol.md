# P15 USB Serial protocol alignment for Computer Engineering

This dashboard reads **newline-delimited UTF-8 JSON** over the Arduino Uno R3 USB serial connection. Each complete frame ends with one `\n`; `\r\n` is accepted. The initial sketch and dashboard default to **9600 baud**. If CE's final `.ino` uses **115200**, choose that rate in the dashboard or set `P15_BAUD_RATE=115200` before startup. Both ends must use the same rate.

## Canonical frame

Required fields and exact values:

```json
{"pedestrian_status":"DETECTED","warning_light_status":"ON","fsm_state":"ACTIVE_WARNING","distance_cm":18,"sensor_a_cm":18,"sensor_b_cm":42,"hold_remaining_ms":2800,"uptime_ms":14200}
```

`pedestrian_status` is `DETECTED` or `NOT_DETECTED`; `warning_light_status` is `ON` or `OFF`; `fsm_state` is `IDLE`, `DETECTED`, `ACTIVE_WARNING`, or `CLEARING`. Optional numeric fields (`distance_cm`, `sensor_a_cm`, `sensor_b_cm`, `hold_remaining_ms`, `uptime_ms`) may be omitted or `null`; numeric distance/timer values must be non-negative. Optional `red_light`, `yellow_light`, `green_light`, and `buzzer` values are booleans. Emit one complete JSON object per line, not pretty-printed multi-line JSON.

The parser also accepts key aliases such as `pedestrian`, `presence`, `warning`, `beacon`, `state`, `phase`, `distance`, `sensorA_cm`, and `sensorB_cm`; digital `0`/`1` values are normalized. Key-value lines separated by `|`, `,`, or `;` are supported as a compatibility fallback. The canonical JSON frame remains preferred; tell the dashboard team the final key and value mapping so configuration can be aligned centrally.

## Non-blocking sketch emission snippet

Call `emitTelemetryIfDue(...)` from the regular loop after updating the local FSM and sensor readings. Do not put `delay()` in the telemetry routine; the physical crossing state machine and buzzer/light handling must continue to run if the USB cable is unplugged or the dashboard is closed. This compact payload stays below the Uno's serial transmit buffer in normal operation. Emit at a modest interval and keep the line short.

```cpp
#include <stdio.h>

const unsigned long TELEMETRY_INTERVAL_MS = 250;
unsigned long lastTelemetryMs = 0;

void emitTelemetryIfDue(bool pedestrianDetected,
                        bool warningOn,
                        const char* fsmState,
                        float sensorACm,
                        float sensorBCm,
                        unsigned long holdRemainingMs) {
  const unsigned long now = millis();
  if (now - lastTelemetryMs < TELEMETRY_INTERVAL_MS) return;
  lastTelemetryMs = now;

  const float nearestCm = sensorACm < sensorBCm ? sensorACm : sensorBCm;
  char frame[220];
  const int length = snprintf(
      frame, sizeof(frame),
      "{\"pedestrian_status\":\"%s\",\"warning_light_status\":\"%s\","
      "\"fsm_state\":\"%s\",\"distance_cm\":%.1f,"
      "\"sensor_a_cm\":%.1f,\"sensor_b_cm\":%.1f,"
      "\"hold_remaining_ms\":%lu,\"uptime_ms\":%lu}",
      pedestrianDetected ? "DETECTED" : "NOT_DETECTED",
      warningOn ? "ON" : "OFF", fsmState, nearestCm,
      sensorACm, sensorBCm, holdRemainingMs, now);

  if (length > 0 && length < (int)sizeof(frame)) {
    Serial.println(frame);  // newline terminates one complete JSON frame
  }
}

void setup() {
  Serial.begin(9600);  // use 115200 here only when the dashboard matches
  // Initialize the independent crossing FSM, sensors, lamps, and buzzer.
}

void loop() {
  // 1. Read both HC-SR04 sensors.
  // 2. Advance the local FSM and drive physical lights/buzzer immediately.
  // 3. Report its current state; telemetry never controls the warning hardware.
  emitTelemetryIfDue(pedestrianDetected, warningOn, fsmState,
                     sensorACm, sensorBCm, holdRemainingMs);
}
```

If the final CE sketch changes names, use the dashboard alias map (`backend/protocol.py`, `DEFAULT_ALIASES`) or the key-value fallback. Agree whether a buzzer is expected to sound in `ACTIVE_WARNING` and provide truthful phase/measurement values; the dashboard only displays telemetry and never sends safety-control commands back to the Arduino.
