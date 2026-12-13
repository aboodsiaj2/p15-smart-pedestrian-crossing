import os
import unittest
from unittest.mock import patch

from backend.config import load_config


class ConfigTests(unittest.TestCase):
    def test_environment_selects_serial_settings_and_custom_aliases(self):
        with patch.dict(os.environ, {"P15_SERIAL_PORT": "COM9", "P15_BAUD_RATE": "115200", "P15_HEARTBEAT_MS": "4200", "P15_DATA_DIR": "demo-data", "P15_FIELD_ALIASES": '{"pedestrian_status":["presence_flag"]}'}, clear=False):
            config = load_config()
        self.assertEqual((config.serial_port, config.baud_rate, config.heartbeat_ms), ("COM9", 115200, 4200))
        self.assertEqual(config.field_aliases["pedestrian_status"], ["presence_flag"])
        self.assertTrue(config.data_dir.is_absolute())

    def test_environment_rejects_baud_rate_outside_documented_choices(self):
        with patch.dict(os.environ, {"P15_BAUD_RATE": "19200"}, clear=False):
            with self.assertRaises(ValueError): load_config()


if __name__ == "__main__": unittest.main()
