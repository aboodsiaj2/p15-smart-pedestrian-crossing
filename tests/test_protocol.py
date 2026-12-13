import unittest

from backend.protocol import ProtocolError, parse_frame


class ProtocolTests(unittest.TestCase):
    def test_parses_canonical_frame_and_optional_measurements(self):
        frame = parse_frame('{"pedestrian_status":"DETECTED","warning_light_status":"ON","fsm_state":"ACTIVE_WARNING","distance_cm":18,"sensor_a_cm":18,"uptime_ms":14200}')
        self.assertEqual(frame.pedestrian_status, "DETECTED")
        self.assertEqual(frame.sensor_a_cm, 18)
        self.assertEqual(frame.fsm_state, "ACTIVE_WARNING")

    def test_parses_configured_aliases_and_key_value_lines(self):
        frame = parse_frame("pedestrian=1|warning=0|state=IDLE|distance=34", aliases={"pedestrian_status": ["pedestrian"], "warning_light_status": ["warning"], "fsm_state": ["state"], "distance_cm": ["distance"]})
        self.assertEqual((frame.pedestrian_status, frame.warning_light_status, frame.distance_cm), ("DETECTED", "OFF", 34))

    def test_rejects_corrupt_or_out_of_range_payload(self):
        with self.assertRaises(ProtocolError):
            parse_frame('{"pedestrian_status":"MAYBE","warning_light_status":"ON"}')
        with self.assertRaises(ProtocolError):
            parse_frame('{"pedestrian_status":"NOT_DETECTED","warning_light_status":"OFF","distance_cm":-8}')
        with self.assertRaises(ProtocolError):
            parse_frame('{"pedestrian_status":"NOT_DETECTED","warning_light_status":"OFF","distance_cm":NaN}')


if __name__ == "__main__":
    unittest.main()
