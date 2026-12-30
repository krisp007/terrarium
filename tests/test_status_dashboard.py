import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from raspberry.status_dashboard import DashboardHandler, StatusStore


class StatusDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.settings_path = f"{self.temporary_directory.name}/settings.json"
        with open(self.settings_path, "w", encoding="utf-8") as settings_file:
            json.dump({"schedule": {"sunrise": "07:00"}}, settings_file)
        self.applied_settings = []
        self.store = StatusStore(
            f"{self.temporary_directory.name}/history.db",
            settings_path=self.settings_path,
        )
        handler = type(
            "TestDashboardHandler",
            (DashboardHandler,),
            {
                "store": self.store,
                "override_callback": None,
                "settings_callback": self.applied_settings.append,
            },
        )
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join()
        self.store._database.close()
        self.temporary_directory.cleanup()

    def test_root_serves_temperature_and_humidity_monitor(self):
        with urlopen(self.base_url) as response:
            page = response.read().decode("utf-8")

        self.assertIn("Air temperature", page)
        self.assertIn('id="temperature-target"', page)
        self.assertIn("Aquarium temperature", page)
        self.assertIn('id="aquarium-temperature-target"', page)
        self.assertIn("Humidity", page)
        self.assertIn('id="humidity-target"', page)
        self.assertIn('id="temperature-left"', page)
        self.assertIn('id="temperature-middle"', page)
        self.assertIn('id="temperature-right"', page)
        self.assertIn('id="humidity-left"', page)
        self.assertIn('id="humidity-middle"', page)
        self.assertIn('id="humidity-right"', page)
        self.assertIn("Ventilation", page)
        self.assertIn('id="fan-state"', page)
        self.assertIn('id="fan-sequence"', page)
        self.assertIn('id="fan-feedback"', page)
        self.assertIn("physical fan RPM is not measured", page)
        self.assertIn('id="fan-6-level"', page)
        self.assertIn("F1 -> F6 -> F1", page)
        self.assertIn("Lighting", page)
        self.assertIn('id="light-state"', page)
        self.assertIn('id="led-1-level"', page)
        self.assertIn('id="led-4-level"', page)
        self.assertIn('id="season-status"', page)
        self.assertIn('id="alarm-bar"', page)
        self.assertIn('id="pump-do10"', page)
        self.assertIn('id="pump-do11"', page)
        self.assertIn('id="heat-lamp-status"', page)
        self.assertIn('id="heat-lamp-feedback"', page)
        self.assertIn('class="expected-runtime"', page)
        self.assertIn('id="alarm-bar"', page)
        self.assertIn('id="season-status"', page)
        self.assertIn('id="pump-do10"', page)
        self.assertIn('id="pump-do11"', page)
        self.assertIn('class="expected-runtime"', page)
        self.assertIn("LED2 -> LED2+3 -> all four", page)
        self.assertIn('id="alarm-bar"', page)
        self.assertIn('id="season-status"', page)
        self.assertIn('id="pump-do10"', page)
        self.assertIn('id="pump-do11"', page)
        self.assertIn('class="expected-runtime"', page)
        self.assertIn("/api/status", page)
        self.assertNotIn("Moxa", page)
        self.assertNotIn("/api/history", page)

    def test_status_api_remains_available_for_the_pc_ui(self):
        self.store.update("esp32", {"sensors": {"temperature_top": 24.5}})

        with urlopen(f"{self.base_url}/api/status") as response:
            status = json.load(response)

        self.assertEqual(status["esp32"]["sensors"]["temperature_top"], 24.5)

    def test_settings_api_reads_persisted_settings_and_applies_updates(self):
        with urlopen(f"{self.base_url}/api/settings") as response:
            payload = json.load(response)
        self.assertEqual(payload["settings"]["schedule"]["sunrise"], "07:00")

        updated_settings = {"schedule": {"sunrise": "06:30"}, "safety": {"alarm_enabled": True}}
        request = Request(
            f"{self.base_url}/api/settings",
            data=json.dumps(updated_settings).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with urlopen(request) as response:
            result = json.load(response)

        self.assertEqual(result["settings"], updated_settings)
        self.assertEqual(self.applied_settings, [updated_settings])
        with open(self.settings_path, "r", encoding="utf-8") as settings_file:
            self.assertEqual(json.load(settings_file), updated_settings)

    def test_settings_api_rejects_missing_or_invalid_values(self):
        for invalid in ({}, {"schedule": {"sunrise": "25:00"}}, {"schedule": {"sunrise": 7}}):
            request = Request(
                f"{self.base_url}/api/settings",
                data=json.dumps(invalid).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with self.assertRaises(HTTPError) as context:
                urlopen(request)
            self.assertEqual(context.exception.code, 400)
            context.exception.close()

        self.assertEqual(self.applied_settings, [])
        self.assertEqual(self.store.settings()["schedule"]["sunrise"], "07:00")

    def test_settings_and_override_pages_are_served(self):
        for path, endpoint in (("/settings", "/api/settings"), ("/override", "/api/override")):
            with urlopen(f"{self.base_url}{path}") as response:
                self.assertIn(endpoint, response.read().decode("utf-8"))

    def test_override_requires_json_content_type(self):
        received = []
        self.server.RequestHandlerClass.override_callback = staticmethod(received.append)
        request = Request(f"{self.base_url}/api/override", data=b'{"actor_type":"Fan","actor_name":"fan-1"}')

        with self.assertRaises(HTTPError) as context:
            urlopen(request)

        self.assertEqual(context.exception.code, 415)
        context.exception.close()
        self.assertEqual(received, [])


if __name__ == "__main__":
    unittest.main()