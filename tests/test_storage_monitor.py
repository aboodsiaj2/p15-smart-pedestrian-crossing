import csv
import tempfile
import unittest
from pathlib import Path

from backend.monitor import TelemetryMonitor
from backend.storage import EventStore


VALID = '{"pedestrian_status":"DETECTED","warning_light_status":"ON","fsm_state":"ACTIVE_WARNING","distance_cm":18}'


class StorageAndMonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = EventStore(root / "events.db", root / "events.csv")
        self.monitor = TelemetryMonitor(self.store, heartbeat_ms=3000)

    def tearDown(self): self.temp.cleanup()

    def test_sqlite_and_csv_have_matching_committed_event(self):
        event = self.store.record("SYSTEM_INFO", "NOT_DETECTED", "OFF", "DISCONNECTED", "Ready")
        self.assertEqual(self.store.list_events()[0], event)
        with self.store.csv_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["alert_message"], "Ready")

    def test_rotating_session_clears_database_and_regenerates_csv_header(self):
        self.store.record("SYSTEM_INFO", "NOT_DETECTED", "OFF", "DISCONNECTED", "Ready")
        self.assertEqual(self.store.rotate(), 1)
        self.assertEqual(self.store.list_events(), [])
        with self.store.csv_path.open(encoding="utf-8", newline="") as handle:
            self.assertEqual(list(csv.DictReader(handle)), [])
        self.assertIn("event_id", self.store.csv_path.read_text(encoding="utf-8"))

    def test_valid_frame_recovers_connection_and_invalid_frame_is_logged(self):
        self.monitor.set_connection("DISCONNECTED", "Cable absent")
        self.assertTrue(self.monitor.ingest_line(VALID))
        self.assertEqual(self.monitor.snapshot()["controller_status"], "CONNECTED")
        self.assertFalse(self.monitor.ingest_line("garbled"))
        self.assertEqual(self.monitor.invalid_count, 1)
        types = {event["event_type"] for event in self.store.list_events()}
        self.assertTrue({"CONN_ALERT", "PEDESTRIAN_CHANGE", "WARNING_CHANGE", "INVALID_FRAME"}.issubset(types))

    def test_heartbeat_timeout_records_disconnect(self):
        self.monitor.ingest_line(VALID)
        self.assertTrue(self.monitor.check_heartbeat(self.monitor.last_valid_at + 4))
        self.assertEqual(self.monitor.snapshot()["controller_status"], "DISCONNECTED")

    def test_fixture_replays_reconnect_and_malformed_recovery(self):
        fixture = Path(self.temp.name) / "fixture.jsonl"
        fixture.write_text(VALID + "\n__DISCONNECT__\n__RECONNECT__\ncorrupt\n" + VALID + "\n", encoding="utf-8")
        counts = self.monitor.play_fixture(str(fixture), delay_ms=0)
        self.assertEqual(counts, {"valid": 3, "invalid": 1})
        self.assertEqual(self.monitor.snapshot()["controller_status"], "CONNECTED")


if __name__ == "__main__": unittest.main()
