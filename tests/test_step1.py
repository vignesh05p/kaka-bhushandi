import os
import json
import uuid
import shutil
import unittest
import asyncio
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

from app.config import Config, load_config
from app.day_manager import DayManager
from app.privacy import PrivacyFilter
from app.intake.server import IntakeServer

class TestConfig(unittest.TestCase):
    def test_default_config_resolution(self):
        cfg = load_config()
        self.assertTrue(os.path.isdir(cfg.project_root))
        self.assertTrue(cfg.socket_path.endswith("run/intake.sock"))
        self.assertTrue(cfg.log_file.endswith("logs/kaka-bhushundi.log"))

    def test_custom_config(self):
        custom = {
            "project_root": "/tmp/kaka-test",
            "day_boundary": {"hour": 9, "minute": 30},
            "intake": {
                "socket_path": "{project_root}/test.sock",
                "spool_dir": "{project_root}/spool"
            },
            "privacy": {
                "private_mode": True,
                "excluded_apps": ["secret_app"],
                "excluded_domains": ["secret.com"],
                "excluded_paths": ["/tmp/secret_path"]
            }
        }
        cfg = Config(custom)
        self.assertEqual(cfg.project_root, "/tmp/kaka-test")
        self.assertEqual(cfg.day_boundary_hour, 9)
        self.assertEqual(cfg.day_boundary_minute, 30)
        self.assertEqual(cfg.socket_path, "/tmp/kaka-test/test.sock")
        self.assertTrue(cfg.private_mode)
        self.assertIn("secret_app", cfg.excluded_apps)
        self.assertIn("secret.com", cfg.excluded_domains)
        self.assertEqual(cfg.excluded_paths[0], "/tmp/secret_path")

class TestDayManager(unittest.TestCase):
    def setUp(self):
        class FakeConfig:
            day_boundary_hour = 8
            day_boundary_minute = 0
            data_dir = "/tmp/kaka-test-data"
        self.cfg = FakeConfig()
        self.dm = DayManager(self.cfg)

    def test_day_start_calculations(self):
        # 1. Before 8 AM
        dt_before = datetime(2026, 6, 12, 7, 59, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        start_before = self.dm.get_day_start(dt_before)
        self.assertEqual(start_before.year, 2026)
        self.assertEqual(start_before.month, 6)
        self.assertEqual(start_before.day, 11)
        self.assertEqual(start_before.hour, 8)
        self.assertEqual(start_before.minute, 0)
        
        # 2. After 8 AM
        dt_after = datetime(2026, 6, 12, 8, 1, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        start_after = self.dm.get_day_start(dt_after)
        self.assertEqual(start_after.year, 2026)
        self.assertEqual(start_after.month, 6)
        self.assertEqual(start_after.day, 12)
        self.assertEqual(start_after.hour, 8)
        self.assertEqual(start_after.minute, 0)

    def test_folder_name(self):
        dt = datetime(2026, 6, 12, 12, 0, 0, tzinfo=timezone.utc)
        start = self.dm.get_day_start(dt)
        folder = self.dm.get_folder_name(start)
        self.assertEqual(folder, "2026-06-12_0800_to_2026-06-13_0800")

    def test_same_tracking_day(self):
        dt1 = datetime(2026, 6, 12, 7, 59, 59, tzinfo=timezone.utc)
        dt2 = datetime(2026, 6, 12, 8, 0, 0, tzinfo=timezone.utc)
        self.assertFalse(self.dm.is_same_tracking_day(dt1, dt2))
        
        dt3 = datetime(2026, 6, 12, 15, 0, 0, tzinfo=timezone.utc)
        dt4 = datetime(2026, 6, 13, 7, 59, 59, tzinfo=timezone.utc)
        self.assertTrue(self.dm.is_same_tracking_day(dt3, dt4))

    def test_rollover_detection(self):
        now = datetime(2026, 6, 12, 8, 5, 0, tzinfo=timezone.utc)
        self.dm.current_start = self.dm.get_day_start(now)
        
        # No rollover
        later_same_day = datetime(2026, 6, 12, 20, 0, 0, tzinfo=timezone.utc)
        rollover, old_start = self.dm.check_rollover(later_same_day)
        self.assertFalse(rollover)
        
        # Rollover to next tracking day
        next_day = datetime(2026, 6, 13, 8, 5, 0, tzinfo=timezone.utc)
        rollover, old_start = self.dm.check_rollover(next_day)
        self.assertTrue(rollover)
        self.assertEqual(old_start, self.dm.get_day_start(now))
        self.assertEqual(self.dm.current_start, self.dm.get_day_start(next_day))

class TestPrivacyFilter(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.raw_config = {
            "project_root": self.temp_dir,
            "privacy": {
                "private_mode": False,
                "excluded_apps": ["keepassxc", "gnome-keyring"],
                "excluded_domains": ["bank.com", "login.secure.com"],
                "excluded_paths": ["/tmp/secret"]
            },
            "file_watcher": {
                "exclude_patterns": ["*.tmp", "node_modules"]
            }
        }
        self.cfg = Config(self.raw_config)
        self.filter = PrivacyFilter(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_excluded_apps(self):
        # Window tracker event matching excluded app
        evt1 = {
            "source": "window_tracker",
            "event_type": "active_window_changed",
            "payload": {"app": "KeePassXC"}
        }
        self.assertTrue(self.filter.should_drop(evt1))

        # Process monitor event matching excluded app name
        evt2 = {
            "source": "process_monitor",
            "event_type": "process_started",
            "payload": {"name": "gnome-keyring"}
        }
        self.assertTrue(self.filter.should_drop(evt2))

        # Safe app
        evt3 = {
            "source": "window_tracker",
            "event_type": "active_window_changed",
            "payload": {"app": "Firefox"}
        }
        self.assertFalse(self.filter.should_drop(evt3))

    def test_excluded_domains(self):
        # Excluded exact domain
        evt1 = {
            "source": "browser_extension",
            "payload": {"url": "https://bank.com/dashboard"}
        }
        self.assertTrue(self.filter.should_drop(evt1))

        # Excluded subdomain
        evt2 = {
            "source": "browser_extension",
            "payload": {"url": "https://auth.login.secure.com/oauth"}
        }
        self.assertTrue(self.filter.should_drop(evt2))

        # Safe domain
        evt3 = {
            "source": "browser_extension",
            "payload": {"url": "https://github.com/vignesh"}
        }
        self.assertFalse(self.filter.should_drop(evt3))

    def test_excluded_paths_and_patterns(self):
        # Excluded absolute path
        evt1 = {
            "source": "file_watcher",
            "payload": {"path": "/tmp/secret/subfolder/file.txt"}
        }
        self.assertTrue(self.filter.should_drop(evt1))

        # Excluded glob pattern
        evt2 = {
            "source": "file_watcher",
            "payload": {"path": "/home/vigzz/Projects/node_modules/package.json"}
        }
        self.assertTrue(self.filter.should_drop(evt2))

        # Excluded extension pattern
        evt3 = {
            "source": "file_watcher",
            "payload": {"path": "/home/vigzz/document.tmp"}
        }
        self.assertTrue(self.filter.should_drop(evt3))

    def test_private_mode_behavior(self):
        self.cfg.private_mode = True
        
        # Input counter must be dropped completely
        evt_input = {"source": "input_counter", "event_type": "key_count", "payload": {}}
        self.assertTrue(self.filter.should_drop(evt_input))

        # Browser extension must be dropped completely
        evt_browser = {"source": "browser_extension", "event_type": "tab_activated", "payload": {}}
        self.assertTrue(self.filter.should_drop(evt_browser))

        # Unredacted window tracker event must be dropped
        evt_window_unredacted = {
            "source": "window_tracker",
            "event_type": "active_window_changed",
            "payload": {"app": "Firefox", "window_title": "Sensitive Page"}
        }
        self.assertTrue(self.filter.should_drop(evt_window_unredacted))

        # Redacted window tracker event is allowed
        evt_window_redacted = {
            "source": "window_tracker",
            "event_type": "active_window_changed",
            "payload": {"app": "PRIVATE", "window_title": None, "pid": None}
        }
        self.assertFalse(self.filter.should_drop(evt_window_redacted))

class TestIntakeServer(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.socket_path = os.path.join(self.temp_dir, "intake.sock")
        self.raw_config = {
            "project_root": self.temp_dir,
            "intake": {
                "socket_path": self.socket_path,
                "spool_dir": os.path.join(self.temp_dir, "spool")
            },
            "data_dir": os.path.join(self.temp_dir, "data"),
            "privacy": {
                "private_mode": False,
                "excluded_apps": ["malware"],
                "excluded_domains": [],
                "excluded_paths": []
            }
        }
        self.cfg = Config(self.raw_config)
        self.dm = DayManager(self.cfg)
        self.server = IntakeServer(self.cfg, self.dm)

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_validation(self):
        valid_event = {
            "event_id": str(uuid.uuid4()),
            "collector_instance_id": str(uuid.uuid4()),
            "source_seq": 42,
            "timestamp": "2026-06-12T10:00:00+05:30",
            "source": "test_collector",
            "event_type": "dummy_event",
            "schema_version": 1,
            "payload": {"data": "value"}
        }
        is_valid, err = self.server.validate_event(valid_event)
        self.assertTrue(is_valid, err)

        # Missing field
        invalid_evt = valid_event.copy()
        del invalid_evt["source_seq"]
        is_valid, err = self.server.validate_event(invalid_evt)
        self.assertFalse(is_valid)
        self.assertIn("Missing required field", err)

        # Naive timestamp (no tz offset)
        invalid_evt = valid_event.copy()
        invalid_evt["timestamp"] = "2026-06-12T10:00:00"
        is_valid, err = self.server.validate_event(invalid_evt)
        self.assertFalse(is_valid)
        self.assertIn("timezone-aware", err)

        # Invalid UUID
        invalid_evt = valid_event.copy()
        invalid_evt["event_id"] = "not-a-uuid"
        is_valid, err = self.server.validate_event(invalid_evt)
        self.assertFalse(is_valid)
        self.assertIn("Invalid UUID format", err)

    async def test_server_socket_communication(self):
        # Start server
        await self.server.start()
        self.assertTrue(os.path.exists(self.socket_path))
        
        # Verify permissions: 600 (owner read/write only)
        mode = os.stat(self.socket_path).st_mode & 0o777
        self.assertEqual(mode, 0o600)

        # Create valid event to send
        evt = {
            "event_id": str(uuid.uuid4()),
            "collector_instance_id": str(uuid.uuid4()),
            "source_seq": 1,
            "timestamp": "2026-06-12T10:15:00+05:30",
            "source": "test_collector",
            "event_type": "dummy_event",
            "schema_version": 1,
            "payload": {"message": "hello"}
        }
        
        # Send event to Unix Socket
        reader, writer = await asyncio.open_unix_connection(self.socket_path)
        writer.write(json.dumps(evt).encode("utf-8") + b"\n")
        await writer.drain()
        
        # Wait briefly for server to process
        await asyncio.sleep(0.1)
        
        writer.close()
        await writer.wait_closed()
        
        # Verify event was queued
        self.assertEqual(self.server.event_queue.qsize(), 1)
        queued_event = await self.server.event_queue.get()
        self.assertEqual(queued_event["event_id"], evt["event_id"])
        self.assertIn("received_at", queued_event)
        
        # Verify event was written to raw_events.jsonl in the correct day folder
        day_folder = self.dm.get_day_folder(datetime.fromisoformat(evt["timestamp"]))
        raw_file = day_folder / "raw_events.jsonl"
        self.assertTrue(raw_file.exists())
        
        with open(raw_file, "r") as f:
            lines = f.readlines()
            self.assertEqual(len(lines), 1)
            saved_event = json.loads(lines[0])
            self.assertEqual(saved_event["event_id"], evt["event_id"])
            self.assertIn("received_at", saved_event)

        # Stop server
        await self.server.stop()
        self.assertFalse(os.path.exists(self.socket_path))

if __name__ == "__main__":
    unittest.main()
