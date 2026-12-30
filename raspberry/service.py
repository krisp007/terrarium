"""Long-running MQTT service for the Pi-side terrarium rules."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import threading
import time
from datetime import datetime
from typing import Any, Callable, Optional

from .mqtt_controller import TerrariumMQTTController
from .serial_bridge import SerialBridge
from .status_dashboard import StatusStore, start_dashboard


LOGGER = logging.getLogger("terrarium.service")
SUBSCRIPTIONS = ("esp32/sensors", "esp32/status", "moxa/status")
MQTT_SUCCESS = 0
MOXA_OUTPUT_TOPIC = "moxa/cmd/output"
MOXA_READ_TOPIC = "ioThinx_4510/read/#"


class TerrariumMQTTService:
    """Connect the rule engine to MQTT and keep it running."""

    def __init__(
        self,
        broker: str,
        port: int = 1883,
        settings: Optional[dict[str, object]] = None,
        status_port: Optional[int] = None,
        client_factory: Optional[Callable[[], Any]] = None,
        settings_path: Optional[str] = None,
    ) -> None:
        self.broker = broker
        self.port = port
        self.status_port = status_port if status_port is not None else int(
            os.getenv("TERRARIUM_STATUS_PORT", "8080")
        )
        if client_factory is None:
            import paho.mqtt.client as mqtt

            client_factory = mqtt.Client
        self.client = client_factory()
        self.controller = TerrariumMQTTController(broker=broker, settings=settings)
        self.controller.publish = self._publish
        self.serial_bridge: Optional[SerialBridge] = None
        if os.getenv("TERRARIUM_ESP32_SERIAL", "0") == "1":
            self.serial_bridge = SerialBridge(
                self._on_message,
                port=os.getenv("TERRARIUM_ESP32_PORT") or None,
            )
        self.status = StatusStore(settings_path=settings_path)
        self.status_server = None
        self._pump_scheduler_stop = threading.Event()
        self._pump_scheduler_thread: Optional[threading.Thread] = None
        self._last_scheduled_pump_outputs: dict[str, Optional[str]] = {
            "do10": None,
            "do11": None,
        }
        self._last_timed_climate_outputs: dict[str, Optional[str]] = {
            "do4": None,
            "do5": None,
        }
        self.status.update("service", {"status": "online", "started_at": int(time.time())})
        self._refresh_dashboard_status()

        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def _publish(self, topic: str, payload: dict[str, Any]) -> None:
        """Publish controller output as a JSON MQTT message."""
        result = self.client.publish(topic, json.dumps(payload))
        if topic.startswith("esp32/cmd/") and self.serial_bridge is not None:
            if not self.serial_bridge.send(topic, payload):
                LOGGER.warning("ESP32 serial link down, dropped %s", topic)
        self.status.update_nested("commands", topic, payload)
        self.status.record("command", payload, topic=topic)
        if hasattr(result, "rc") and result.rc != MQTT_SUCCESS:
            LOGGER.warning("MQTT publish failed for %s (rc=%s)", topic, result.rc)

        if topic == MOXA_OUTPUT_TOPIC:
            self._publish_moxa_outputs(payload)

    def _publish_moxa_outputs(self, payload: dict[str, Any]) -> None:
        """Translate logical DO commands to the ioThinx MQTT write topics."""
        for key, state in payload.items():
            if not key.startswith("do") or not key[2:].isdigit():
                continue

            output = int(key[2:])
            if output < 0 or output > 15 or state not in ("ON", "OFF"):
                continue

            topic = f"ioThinx_4510/write/DO@DO-{output:02d}/doStatus"
            value = {"value": 1 if state == "ON" else 0}
            result = self.client.publish(topic, json.dumps(value))
            self.status.record(
                "moxa_write",
                {
                    **value,
                    "logical_topic": MOXA_OUTPUT_TOPIC,
                    "logical_state": state,
                    "publish_rc": getattr(result, "rc", MQTT_SUCCESS),
                },
                topic=topic,
            )
            LOGGER.info("Moxa DO%02d <- %s", output, state)

    def apply_override(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Apply a UI override or re-publish the current automatic state."""
        result = self.controller.apply_override(payload)
        if payload.get("mode") == "auto":
            self._publish_automatic_state(datetime.now())
        else:
            result["mode"] = "manual"
        self._resync_timed_outputs()
        self._refresh_dashboard_status()
        return result

    def apply_settings(self, settings: dict[str, object]) -> dict[str, str]:
        """Persisted UI settings update the live rules and current outputs."""
        self.controller.update_settings(settings)
        now = datetime.now()
        self._publish_automatic_state(now)
        self._resync_timed_outputs()
        self._refresh_dashboard_status(now.timestamp())
        return {"status": "applied"}

    def _publish_automatic_state(self, now: datetime) -> None:
        current_time = now.strftime("%H:%M")
        self._publish("esp32/cmd/fans", self.controller.logic.evaluate_fan_command(climate_time=now))
        self._publish("esp32/cmd/lights", self.controller.logic.evaluate_light_command(current_time))
        outputs = {
            **self.controller.logic.evaluate_moxa_light_outputs(current_time),
            **self.controller.logic.evaluate_moxa_outputs(now=now, allow_random_rain=False),
        }
        self._publish("moxa/cmd/output", self.controller.apply_output_overrides(outputs))

    def _resync_timed_outputs(self) -> None:
        """Make the scheduler republish, because another path may have switched its outputs."""
        self._last_scheduled_pump_outputs = dict.fromkeys(self._last_scheduled_pump_outputs)
        self._last_timed_climate_outputs = dict.fromkeys(self._last_timed_climate_outputs)

    def _on_connect(self, client: Any, userdata: Any, flags: Any, rc: int) -> None:
        if rc != MQTT_SUCCESS:
            LOGGER.error("MQTT connection failed (rc=%s)", rc)
            return

        for topic in SUBSCRIPTIONS:
            client.subscribe(topic)
        client.subscribe(MOXA_READ_TOPIC)
        self.status.update("mqtt", {"status": "connected", "broker": f"{self.broker}:{self.port}"})
        self.controller.publish_current_state(now=datetime.now())
        self._start_pump_scheduler()
        self._refresh_dashboard_status()
        LOGGER.info("Connected to MQTT broker %s:%s", self.broker, self.port)

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        try:
            payload = message.payload.decode("utf-8")
            if message.topic == "ioThinx_4510/read/lastwill":
                self.status.update("moxa", {"status": "offline", "last_seen": int(time.time())})
                self.status.record("moxa_status", {"status": "offline"}, topic=message.topic)
                self._refresh_dashboard_status()
                return
            if message.topic.startswith("ioThinx_4510/read/"):
                self._update_moxa_reading(message.topic, payload)
                self._handle_moxa_input(message.topic, payload)
                self._refresh_dashboard_status()
                return
            if message.topic == "esp32/sensors":
                sensor_data = json.loads(payload)
                received_at = int(time.time())
                self.status.update("esp32", {
                    "status": "online",
                    "sensors": sensor_data,
                    "last_seen": received_at,
                    "last_sensor_seen": received_at,
                })
                self.status.record("esp32_sensors", sensor_data, topic=message.topic)
            elif message.topic == "esp32/status":
                esp_status = json.loads(payload)
                received_at = int(time.time())
                self.status.update("esp32", {
                    **esp_status,
                    "last_seen": received_at,
                    "last_status_seen": received_at,
                })
                self.status.record("esp32_status", esp_status, topic=message.topic)
            elif message.topic == "esp32/fans/status":
                fan_output = json.loads(payload)
                if not isinstance(fan_output, dict):
                    raise ValueError("ESP32 fan status payload must be a JSON object")
                self.status.update("esp32", {
                    "fan_output": fan_output,
                    "last_fan_output_seen": int(time.time()),
                })
                self.status.record("esp32_fan_status", fan_output, topic=message.topic)
            elif message.topic == "moxa/status":
                moxa_status = json.loads(payload)
                if not isinstance(moxa_status, dict):
                    raise ValueError("Moxa status payload must be a JSON object")
                current_inputs = self.status.snapshot()["moxa"].get("inputs", {})
                digital_inputs = {key: value for key, value in moxa_status.items() if key.startswith("di")}
                self.status.update("moxa", {
                    "status": "online",
                    "inputs": {**current_inputs, **digital_inputs},
                    "last_seen": int(time.time()),
                })
                self.status.record("moxa_status", moxa_status, topic=message.topic)
            result = self.controller.handle_message(message.topic, payload)
            self._refresh_dashboard_status()
            LOGGER.debug("Handled %s: %s", message.topic, result)
        except Exception:
            LOGGER.exception("Failed to handle MQTT message on %s", message.topic)

    def _update_moxa_reading(self, topic: str, payload: str) -> None:
        reading = json.loads(payload)
        value = reading.get("value")
        self.status.record("moxa_read", reading, topic=topic)
        channel = topic.split("/")[-2]
        target = "inputs" if "@DI-" in channel else "outputs"
        self.status.update_nested("moxa", target, {**self.status.snapshot()["moxa"].get(target, {}), channel: value})
        self.status.update("moxa", {"status": "online", "last_seen": int(time.time())})

    def _handle_moxa_input(self, topic: str, payload: str) -> None:
        """Feed retained ioThinx DI feedback into the safety rules."""
        channel = topic.split("/")[-2]
        if "@DI-" not in channel:
            return
        try:
            value = json.loads(payload).get("value")
            input_number = int(channel.split("@DI-")[-1])
            current = dict(self.controller.logic.moxa_state or {})
            current[f"di{input_number}"] = bool(value)
            actions = self.controller.logic.evaluate_moxa_state(current)
            self._publish("moxa/cmd/output", self.controller.apply_output_overrides(actions))
        except (ValueError, TypeError, json.JSONDecodeError):
            LOGGER.warning("Invalid Moxa DI message on %s", topic)

    def _start_pump_scheduler(self) -> None:
        if self._pump_scheduler_thread is not None and self._pump_scheduler_thread.is_alive():
            return
        # Always runs: besides the schedules it ends expired manual overrides.
        self._pump_scheduler_stop.clear()
        self._pump_scheduler_thread = threading.Thread(
            target=self._pump_scheduler_loop,
            name="aux-pump-scheduler",
            daemon=True,
        )
        self._pump_scheduler_thread.start()

    def _pump_scheduler_loop(self) -> None:
        while not self._pump_scheduler_stop.is_set():
            try:
                self._release_expired_overrides()
                self._publish_scheduled_pumps()
                self._publish_timed_climate_outputs()
            except Exception:
                LOGGER.exception("Scheduled actuator evaluation failed")
            self._pump_scheduler_stop.wait(1)

    def _release_expired_overrides(self) -> None:
        released = self.controller.release_expired_output_overrides()
        if released:
            # Off first; the schedules and the next sensor reading restore automatic state.
            self._publish("moxa/cmd/output", dict.fromkeys(released, "OFF"))
            self._resync_timed_outputs()

    def _with_overrides(self, outputs: dict[str, str]) -> dict[str, str]:
        merged = self.controller.apply_output_overrides(outputs)
        return {key: merged[key] for key in outputs}

    def _publish_scheduled_pumps(self, now: Optional[float] = None) -> None:
        moxa_online = self.status.snapshot().get("moxa", {}).get("status") == "online"
        outputs = self._with_overrides(self.controller.logic.evaluate_scheduled_pump_outputs(
            now=now,
            moxa_online=moxa_online,
        ))
        changed = {
            key: value
            for key, value in outputs.items()
            if self._last_scheduled_pump_outputs.get(key) != value
        }
        self._last_scheduled_pump_outputs.update(outputs)
        if changed:
            self._publish("moxa/cmd/output", changed)

    def _publish_timed_climate_outputs(self, now: Optional[datetime] = None) -> None:
        current = now or datetime.now()
        snapshot = self.status.snapshot()
        moxa_online = snapshot.get("moxa", {}).get("status") == "online"
        esp32 = snapshot.get("esp32", {})
        sensor_seen = esp32.get("last_sensor_seen")
        sensor_fresh = (
            isinstance(sensor_seen, (int, float))
            and time.time() - sensor_seen <= self.controller.logic.sensor_stale_timeout_seconds
        )
        if moxa_online and sensor_fresh:
            climate_outputs = self.controller.logic.evaluate_moxa_outputs(
                now=current,
                allow_random_rain=False,
            )
            outputs = {key: climate_outputs[key] for key in ("do4", "do5")}
        else:
            outputs = {"do4": "OFF", "do5": "OFF"}

        outputs = self._with_overrides(outputs)
        changed = {
            key: value
            for key, value in outputs.items()
            if self._last_timed_climate_outputs.get(key) != value
        }
        self._last_timed_climate_outputs.update(outputs)
        if changed:
            self._publish("moxa/cmd/output", changed)
        self._refresh_dashboard_status(now=current.timestamp())

    def _refresh_dashboard_status(self, now: Optional[float] = None) -> None:
        now_seconds = time.time() if now is None else now
        current = datetime.fromtimestamp(now_seconds)
        logic = self.controller.logic
        targets = logic._active_climate_targets(current)
        snapshot = self.status.snapshot()
        moxa = snapshot.get("moxa", {})
        esp32 = snapshot.get("esp32", {})
        last_status_seen = esp32.get("last_status_seen")
        heartbeat_timed_out = (
            not isinstance(last_status_seen, (int, float))
            or now_seconds - last_status_seen > logic.heartbeat_timeout_seconds
        )
        if (
            esp32.get("status") == "online"
            and heartbeat_timed_out
        ):
            self.status.update("esp32", {"status": "offline"})
            esp32["status"] = "offline"
        moxa_online = moxa.get("status") == "online"
        pump_schedule = logic.scheduled_pump_status(moxa_online=moxa_online)
        for output, schedule in (("do10", "DO@DO-10"), ("do11", "DO@DO-11")):
            feedback = moxa.get("outputs", {}).get(schedule)
            if feedback in (0, 1, False, True):
                pump_schedule[output]["state"] = "ON" if bool(feedback) else "OFF"
            pump_schedule[output]["feedback"] = feedback

        messages = []
        if snapshot.get("mqtt", {}).get("status") != "connected":
            messages.append("MQTT disconnected")
        if esp32.get("status") != "online":
            messages.append("ESP32 heartbeat timeout" if heartbeat_timed_out else "ESP32 offline")
        sensor_seen = esp32.get("last_sensor_seen", last_status_seen)
        if not isinstance(sensor_seen, (int, float)) or now_seconds - sensor_seen > logic.sensor_stale_timeout_seconds:
            messages.append("ESP32 sensor data stale")
        if not moxa_online:
            messages.append("Moxa offline")
        inputs = moxa.get("inputs", {})
        leak = inputs.get("DI@DI-02", inputs.get("di2"))
        command = snapshot.get("commands", {}).get(MOXA_OUTPUT_TOPIC, {})
        leak_active = leak is True or leak == 1
        command_alarm = command.get("alarm") is True
        if leak_active or (command_alarm and command.get("reason") == "leak_detected"):
            messages.append("Leak alarm active")
        elif command_alarm and command.get("reason") not in ("startup_safe_state", "moxa_status_unknown"):
            messages.append(str(command.get("reason", "Safety alarm active")))

        self.status.update("control", {"overrides": self.controller.active_overrides()})
        self.status.update("climate", {
            "season": targets["season"],
            "period": targets["period"],
            "temperature_min": targets["temperature_min"],
            "temperature_max": targets["temperature_max"],
            "temperature_target": targets["temperature_target"],
            "aquarium_temperature_target": targets["aquarium_temperature_target"],
            "humidity_min": targets["humidity_min"],
            "humidity_max": targets["humidity_max"],
            "humidity_target": targets["humidity_target"],
            "sensor_stale_timeout_seconds": logic.sensor_stale_timeout_seconds,
            "heartbeat_timeout_seconds": logic.heartbeat_timeout_seconds,
            "sunrise": targets["sunrise"].strftime("%H:%M"),
            "sunset": targets["sunset"].strftime("%H:%M"),
        })
        self.status.update("pump_schedule", pump_schedule)
        self.status.update("alarms", {
            "active": bool(messages),
            "severity": "warning" if messages else "ok",
            "messages": messages,
        })

    def stop(self, *_signals: int) -> None:
        LOGGER.info("Stopping terrarium MQTT service")
        self._pump_scheduler_stop.set()
        if self._pump_scheduler_thread is not None:
            self._pump_scheduler_thread.join(timeout=2)
        if self.serial_bridge is not None:
            self.serial_bridge.stop()
        self.status.update("service", {"status": "stopping"})
        if self.status_server is not None:
            self.status_server.shutdown()
        self.client.disconnect()

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        self.status_server = start_dashboard(
            self.status,
            port=self.status_port,
            override_callback=self.apply_override,
            settings_callback=self.apply_settings,
        )
        if self.serial_bridge is not None:
            self.serial_bridge.start()
        self.client.connect(self.broker, self.port, keepalive=60)
        self.client.loop_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the terrarium MQTT rule engine")
    parser.add_argument("--broker", default=os.getenv("TERRARIUM_MQTT_BROKER", "192.168.24.166"))
    parser.add_argument("--port", type=int, default=int(os.getenv("TERRARIUM_MQTT_PORT", "1883")))
    parser.add_argument(
        "--settings",
        default=os.getenv("TERRARIUM_SETTINGS_FILE", "terrarium_settings_template.json"),
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=os.getenv("TERRARIUM_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings: dict[str, object] = {}
    try:
        with open(args.settings, "r", encoding="utf-8") as settings_file:
            loaded_settings = json.load(settings_file)
        if isinstance(loaded_settings, dict):
            settings = loaded_settings
        else:
            LOGGER.warning("Settings file is not a JSON object: %s", args.settings)
    except (OSError, json.JSONDecodeError) as error:
        LOGGER.warning("Could not load settings file %s: %s", args.settings, error)

    import paho.mqtt.client as mqtt

    TerrariumMQTTService(
        args.broker,
        args.port,
        settings=settings,
        client_factory=mqtt.Client,
        settings_path=args.settings,
    ).run()


if __name__ == "__main__":
    main()