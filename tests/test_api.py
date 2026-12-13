import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

_data = tempfile.TemporaryDirectory()
os.environ["P15_DATA_DIR"] = _data.name
from backend import main  # noqa: E402


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client_context = TestClient(main.app)
        cls.client = cls.client_context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)
        _data.cleanup()

    def test_settings_api_configures_mode_baud_and_port(self):
        response = self.client.post("/api/settings", json={"mode": "simulation", "port": "COM7", "baud_rate": 115200})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["port"], "COM7")
        self.assertEqual(response.json()["baud_rate"], 115200)
        self.assertEqual(response.json()["mode"], "simulation")

    def test_scenario_and_fixture_api_persist_sqlite_and_csv(self):
        response = self.client.post("/api/simulate/scenario")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"valid": 6, "invalid": 1})
        events = self.client.get("/api/events?limit=100").json()["events"]
        self.assertTrue(any(event["event_type"] == "INVALID_FRAME" for event in events))
        self.assertEqual(self.client.get("/api/export.csv").status_code, 200)
        self.assertIn("INVALID_FRAME", Path(main.store.csv_path).read_text(encoding="utf-8"))

    def test_sample_fixture_runs_end_to_end(self):
        response = self.client.post("/api/simulate/fixture")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"valid": 8, "invalid": 1})
        types = {event["event_type"] for event in self.client.get("/api/events?limit=100").json()["events"]}
        self.assertTrue({"PEDESTRIAN_CHANGE", "WARNING_CHANGE", "CONN_ALERT", "INVALID_FRAME"}.issubset(types))

    def test_settings_rejects_unsupported_baud_and_bad_frame_returns_422(self):
        self.assertEqual(self.client.post("/api/settings", json={"mode": "live", "baud_rate": 19200}).status_code, 400)
        response = self.client.post("/api/simulate/frame", json={"pedestrian_status": "MAYBE", "warning_light_status": "OFF"})
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__": unittest.main()
