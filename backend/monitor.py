"""Serial and fixture ingestion, connection state transitions, and live snapshots."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from backend.protocol import ProtocolError, TelemetryFrame, parse_frame
from backend.storage import EventStore, utc_now


class TelemetryMonitor:
    def __init__(self, store: EventStore, *, port: str | None = None, baud_rate: int = 9600, heartbeat_ms: int = 3000, aliases: dict | None = None, on_update: Callable[[dict], None] | None = None):
        self.store, self.port, self.baud_rate = store, port, baud_rate
        self.heartbeat_ms, self.aliases, self.on_update = heartbeat_ms, aliases or {}, on_update
        self.mode = "live"
        self.controller_status = "DISCONNECTED"
        self.frame: TelemetryFrame | None = None
        self.last_packet_utc: str | None = None
        self.last_valid_at: float | None = None
        self.packet_count = self.valid_count = self.invalid_count = 0
        self.reconnect_attempts = 0
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._serial = None
        self._previous_status: tuple[str, str] | None = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"controller_status": self.controller_status, "mode": self.mode, "port": self.port, "baud_rate": self.baud_rate,
                    "frame": self.frame.to_dict() if self.frame else None, "last_packet_utc": self.last_packet_utc,
                    "packet_count": self.packet_count, "valid_count": self.valid_count, "invalid_count": self.invalid_count,
                    "reconnect_attempts": self.reconnect_attempts, "heartbeat_ms": self.heartbeat_ms,
                    "storage_status": "READY", "physical_safety_note": "Crossing warnings run on the Arduino independently of this dashboard."}

    def _publish(self):
        if self.on_update:
            self.on_update(self.snapshot())

    def set_connection(self, status: str, message: str):
        with self._lock:
            if status == self.controller_status: return
            self.controller_status = status
            if status == "CONNECTED" and self.last_valid_at is None:
                # The heartbeat starts at link-up, so a silent sketch also times out.
                self.last_valid_at = time.monotonic()
            frame = self.frame
            ped = frame.pedestrian_status if frame else "NOT_DETECTED"
            warn = frame.warning_light_status if frame else "OFF"
            self.store.record("CONN_ALERT", ped, warn, status, message)
        self._publish()

    def ingest_line(self, line: str) -> bool:
        with self._lock:
            self.packet_count += 1
            try:
                frame = parse_frame(line, self.aliases)
            except ProtocolError as exc:
                self.invalid_count += 1
                previous = self.frame
                self.store.record("INVALID_FRAME", previous.pedestrian_status if previous else "NOT_DETECTED", previous.warning_light_status if previous else "OFF", self.controller_status, str(exc)[:180])
                self._publish()
                return False
            self.valid_count += 1
            self.frame = frame
            self.last_packet_utc = utc_now()
            self.last_valid_at = time.monotonic()
            old = self._previous_status
            current = (frame.pedestrian_status, frame.warning_light_status)
            if self.controller_status != "CONNECTED":
                self.controller_status = "CONNECTED"
                self.store.record("CONN_ALERT", frame.pedestrian_status, frame.warning_light_status, "CONNECTED", "Valid telemetry received; USB serial link recovered.", self.last_packet_utc)
            if old is None or old[0] != current[0]:
                self.store.record("PEDESTRIAN_CHANGE", frame.pedestrian_status, frame.warning_light_status, "CONNECTED", "Pedestrian presence changed.", self.last_packet_utc)
            if old is None or old[1] != current[1]:
                self.store.record("WARNING_CHANGE", frame.pedestrian_status, frame.warning_light_status, "CONNECTED", f"Warning beacon {frame.warning_light_status.lower()}.", self.last_packet_utc)
            self._previous_status = current
        self._publish()
        return True

    def check_heartbeat(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            expired = self.controller_status == "CONNECTED" and self.last_valid_at is not None and (now - self.last_valid_at) * 1000 > self.heartbeat_ms
        if expired:
            self.set_connection("DISCONNECTED", f"No valid telemetry for {self.heartbeat_ms} ms; reconnecting.")
            return True
        return False

    @staticmethod
    def discover_ports() -> list[dict[str, str]]:
        try:
            from serial.tools import list_ports
            return [{"device": port.device, "description": port.description or port.device, "hwid": port.hwid or ""} for port in list_ports.comports()]
        except ImportError:
            return []

    def start(self):
        if self._thread and self._thread.is_alive(): return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="p15-serial", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._serial:
            try: self._serial.close()
            except Exception: pass
        if self._thread: self._thread.join(timeout=2)

    def configure(self, *, port: str | None, baud_rate: int, mode: str):
        if baud_rate not in {9600, 115200}: raise ValueError("baud_rate must be 9600 or 115200")
        if mode not in {"live", "simulation"}: raise ValueError("mode must be live or simulation")
        self.port, self.baud_rate, self.mode = port, baud_rate, mode
        self.last_valid_at = None
        self.set_connection("DISCONNECTED", f"Switched to {mode} mode.")
        self._publish()

    def play_fixture(self, fixture: str | None = None, delay_ms: int = 250) -> dict[str, int]:
        path = Path(fixture or os.getenv("P15_FIXTURE_PATH", "data/test_payloads.jsonl"))
        if not path.exists(): raise FileNotFoundError(path)
        previous_mode = self.mode
        self.mode = "simulation"
        valid_before, invalid_before = self.valid_count, self.invalid_count
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            if line.strip() == "__DISCONNECT__":
                self.set_connection("DISCONNECTED", "Fixture simulated a serial disconnect.")
            elif line.strip() == "__RECONNECT__":
                self.reconnect_attempts += 1
                self.ingest_line('{"pedestrian_status":"NOT_DETECTED","warning_light_status":"OFF","fsm_state":"IDLE"}')
            else:
                self.ingest_line(line)
            if delay_ms: time.sleep(max(0, min(delay_ms, 2000)) / 1000)
        self.mode = previous_mode
        self._publish()
        return {"valid": self.valid_count - valid_before, "invalid": self.invalid_count - invalid_before}

    def run_scenario(self) -> dict[str, int]:
        self.mode = "simulation"
        valid_before, invalid_before = self.valid_count, self.invalid_count
        sequence = [
            '{"pedestrian_status":"NOT_DETECTED","warning_light_status":"OFF","fsm_state":"IDLE","sensor_a_cm":96,"sensor_b_cm":112,"uptime_ms":1000}',
            '{"pedestrian_status":"DETECTED","warning_light_status":"OFF","fsm_state":"DETECTED","distance_cm":18,"sensor_a_cm":18,"sensor_b_cm":42,"uptime_ms":2000}',
            '{"pedestrian_status":"DETECTED","warning_light_status":"ON","fsm_state":"ACTIVE_WARNING","distance_cm":18,"sensor_a_cm":18,"sensor_b_cm":42,"hold_remaining_ms":2800,"uptime_ms":3000,"red_light":true,"buzzer":true}',
            '{"pedestrian_status":"NOT_DETECTED","warning_light_status":"ON","fsm_state":"CLEARING","sensor_a_cm":84,"sensor_b_cm":42,"hold_remaining_ms":900,"uptime_ms":4000}',
        ]
        for line in sequence: self.ingest_line(line)
        self.set_connection("DISCONNECTED", "Scenario simulated a heartbeat timeout.")
        self.reconnect_attempts += 1
        self.ingest_line('{"pedestrian_status":"NOT_DETECTED","warning_light_status":"OFF","fsm_state":"IDLE","uptime_ms":5000}')
        self.ingest_line("corrupted frame")
        self.ingest_line('{"pedestrian_status":"NOT_DETECTED","warning_light_status":"OFF","fsm_state":"IDLE","uptime_ms":6000}')
        self.mode = "simulation"
        self._publish()
        return {"valid": self.valid_count - valid_before, "invalid": self.invalid_count - invalid_before}

    def _run(self):
        while not self._stop.wait(0.5):
            self.check_heartbeat()
            if self.mode != "live": continue
            port = self.port
            if not port:
                detected = self.discover_ports()
                port = detected[0]["device"] if detected else None
                if port: self.port = port
            if not port: continue
            try:
                import serial
                self._serial = serial.Serial(port, self.baud_rate, timeout=0.5)
                self.set_connection("CONNECTED", f"USB serial connected on {port} at {self.baud_rate} baud.")
                buffer = bytearray()
                while not self._stop.is_set() and self.mode == "live" and self.port == port:
                    if self.check_heartbeat():
                        self.reconnect_attempts += 1
                        break
                    chunk = self._serial.read(256)
                    if not chunk: continue
                    buffer.extend(chunk)
                    if len(buffer) > 8192:
                        buffer.clear()
                        self.ingest_line("<serial line exceeded 8192 bytes>")
                    while b"\n" in buffer:
                        raw, _, remainder = buffer.partition(b"\n")
                        buffer = bytearray(remainder)
                        self.ingest_line(raw.decode("utf-8", errors="replace").strip("\r"))
            except Exception as exc:
                self.reconnect_attempts += 1
                if self.controller_status != "DISCONNECTED": self.set_connection("DISCONNECTED", f"USB serial disconnected: {str(exc)[:120]}")
                self._stop.wait(min(3, 0.5 + self.reconnect_attempts * 0.15))
            finally:
                if self._serial:
                    try: self._serial.close()
                    except Exception: pass
                    self._serial = None
