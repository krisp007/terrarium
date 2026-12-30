"use client";

import { useEffect, useState } from "react";
import { Activity, Wifi, WifiOff } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type HistoryItem = { timestamp: number; source: string; values: Record<string, unknown> };
type RuntimeStatus = {
  updatedAt?: number;
  stale?: boolean;
  service?: { status?: string };
  mqtt?: { status?: string };
  esp32?: { status?: string; sensors?: Record<string, number | null> };
  moxa?: { status?: string; outputs?: Record<string, unknown> };
  commands?: Record<string, Record<string, unknown>>;
  climate?: {
    season?: string;
    period?: string;
    temperature_min?: number;
    temperature_max?: number;
    temperature_target?: number;
    humidity_min?: number;
    humidity_max?: number;
    humidity_target?: number;
  };
};

function isActive(value: unknown): boolean {
  return value === true || value === "ON" || Number(value) > 0;
}

function TrendGraph({ history }: { history: HistoryItem[] }) {
  const readings = history.filter((item) => item.source === "esp32_sensors").slice(0, 96).reverse();
  const chartData = readings.map((item, index) => ({
    label: new Date(item.timestamp * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }),
    temperature: Number(item.values.temperature_top),
    humidity: Number(item.values.humidity_top),
    index,
  })).filter((item) => Number.isFinite(item.temperature) || Number.isFinite(item.humidity));
  return <article className="dashboard-panel trend-graph"><div className="trend-graph-heading"><h2><Activity size={17} /> 24-Hour Trends</h2><span>{readings.length ? `${readings.length} readings` : "Waiting for history"}</span></div><div className="recharts-wrap"><ResponsiveContainer width="100%" height={270}><LineChart data={chartData} margin={{ top: 12, right: 12, left: 0, bottom: 4 }}><CartesianGrid stroke="#d8e3ee" strokeDasharray="3 4" /><XAxis dataKey="label" tick={{ fontSize: 10 }} minTickGap={35} /><YAxis yAxisId="temperature" domain={[15, 40]} tick={{ fontSize: 10, fill: "#ff7627" }} /><YAxis yAxisId="humidity" orientation="right" domain={[40, 100]} tick={{ fontSize: 10, fill: "#3b82f6" }} /><Tooltip /><Legend /><Line yAxisId="temperature" type="monotone" dataKey="temperature" name="Temp (°C)" stroke="#ff7627" dot={false} strokeWidth={2.5} connectNulls /><Line yAxisId="humidity" type="monotone" dataKey="humidity" name="Humidity (%)" stroke="#3b82f6" dot={false} strokeWidth={2.5} connectNulls /></LineChart></ResponsiveContainer></div></article>;
}

function DashboardView({ status, history }: { status: RuntimeStatus; history: HistoryItem[] }) {
  const sensors = status.esp32?.sensors ?? {};
  const outputs = status.moxa?.outputs ?? {};
  const climate = status.climate ?? {};
  const value = (key: string, fallback = 0) => typeof sensors[key] === "number" ? Number(sensors[key]) : fallback;
  const temperatures = { right: value("temperature_right", 0), middle: value("temperature_top", 0), left: value("temperature_left", 0) };
  const averageTemperature = (temperatures.right + temperatures.middle + temperatures.left) / 3;
  const humiditySensors = { right: value("humidity_right", 0), middle: value("humidity_top", 0), left: value("humidity_left", 0) };
  const averageHumidity = (humiditySensors.right + humiditySensors.middle + humiditySensors.left) / 3;
  const soilSensors = { right: value("soil_right", 0), left: value("soil_left", 0) };
  const averageSoil = (soilSensors.right + soilSensors.left) / 2;
  const temperatureHistory = history.filter((item) => item.source === "esp32_sensors").sort((left, right) => right.timestamp - left.timestamp);
  const latestHistory = temperatureHistory[0];
  const previousHistory = latestHistory ? temperatureHistory.find((item) => latestHistory.timestamp - item.timestamp >= 15 * 60) : undefined;
  const historyAverage = (item: HistoryItem, keys: string[]) => keys.map((key) => Number(item.values[key])).filter((entry) => Number.isFinite(entry)).reduce((sum, entry, _, values) => sum + entry / values.length, 0);
  const temperatureDelta = previousHistory && latestHistory ? historyAverage(latestHistory, ["temperature_right", "temperature_top", "temperature_left"]) - historyAverage(previousHistory, ["temperature_right", "temperature_top", "temperature_left"]) : 0;
  const humidityDelta = previousHistory && latestHistory ? historyAverage(latestHistory, ["humidity_right", "humidity_top", "humidity_left"]) - historyAverage(previousHistory, ["humidity_right", "humidity_top", "humidity_left"]) : 0;
  const soilDelta = previousHistory && latestHistory ? historyAverage(latestHistory, ["soil_right", "soil_left"]) - historyAverage(previousHistory, ["soil_right", "soil_left"]) : 0;
  const temperatureTrend = temperatureDelta > 0.15 ? "Up" : temperatureDelta < -0.15 ? "Down" : "Stable";
  const humidityTrend = humidityDelta > 0.3 ? "Up" : humidityDelta < -0.3 ? "Down" : "Stable";
  const soilTrend = soilDelta > 0.3 ? "Up" : soilDelta < -0.3 ? "Down" : "Stable";
  const zone = (reading: number, min?: number, max?: number) => min !== undefined && reading < min ? "cold" : max !== undefined && reading > max ? "hot" : "zone";
  const temperatureZone = zone(averageTemperature, climate.temperature_min, climate.temperature_max);
  const humidityZone = zone(averageHumidity, climate.humidity_min, climate.humidity_max);
  const soilZone = zone(averageSoil, 65, 80);
  const range = (min: number | undefined, max: number | undefined, unit: string) => min === undefined || max === undefined ? "--" : `${min} - ${max}${unit}`;
  const season = climate.season ? `${climate.season.charAt(0).toUpperCase()}${climate.season.slice(1)} Season` : "--";
  const on = (key: string) => isActive(outputs[key] ?? outputs[`DO@DO-${key.slice(2).padStart(2, "0")}`]);
  const fanCommand = status.commands?.["esp32/cmd/fans"] ?? {};
  const fanChannels = (fanCommand.channels ?? {}) as Record<string, unknown>;
  const leds = (status.commands?.["esp32/cmd/lights"]?.leds ?? {}) as Record<string, unknown>;
  const activeFans = [1, 2, 3, 4, 5, 6].filter((number) => isActive(fanChannels[`fan${number}`] ?? (number >= 2 && number <= 5 ? fanCommand.level : 0))).length;
  const activeLeds = [1, 2, 3, 4].filter((number) => isActive(leds[`led${number}`])).length;
  const active = activeFans + activeLeds + ["do4", "do5", "do6", "do10", "do11"].filter(on).length;
  const zoneLabel = (zone: string) => zone === "cold" ? "Too low" : zone === "hot" ? "Too high" : "In zone";
  const sensorTriplet = (sensors: { right: number; middle: number; left: number }) => <div className="temperature-sensors"><span><b>R</b>{sensors.right.toFixed(1)}</span><span><b>M</b>{sensors.middle.toFixed(1)}</span><span><b>L</b>{sensors.left.toFixed(1)}</span></div>;
  const health = (online: boolean, label: string, value: string) => { const StatusIcon = online ? Wifi : WifiOff; return <span className={`status-pill ${online ? "online" : "offline"}`}><StatusIcon size={14} /> {label} <b>{value}</b></span>; };
  return <div className="dashboard-view"><div className="dashboard-status"><span className="section-kicker">System health</span><div className="health-pills">{health(status.esp32?.status === "online", "ESP32 Sensor", status.esp32?.status === "online" ? "Online" : "Offline")}{health(status.moxa?.status === "online", "Moxa 4510", status.moxa?.status === "online" ? "Online" : "Offline")}{health(status.service?.status === "online", "Pi service", status.service?.status === "online" ? "Online" : "Offline")}{health(status.mqtt?.status === "connected", "MQTT broker", status.mqtt?.status === "connected" ? "Connected" : "Offline")}</div></div><section className="dashboard-metrics"><article className={`dashboard-metric temp temperature-card-${temperatureZone}`}><div className="temperature-heading"><span>Temperature</span><b>{temperatureTrend}</b></div><strong>{averageTemperature.toFixed(1)}°C</strong>{sensorTriplet(temperatures)}<div className="temperature-target"><span>Target: {climate.temperature_target ?? "--"}°C ({range(climate.temperature_min, climate.temperature_max, "°C")})</span><b>{temperatureTrend}</b></div><small className="temperature-zone-label">{zoneLabel(temperatureZone)}</small><div className="temperature-bar"><i className="cold" /><i className="zone" /><i className="hot" /></div></article><article className={`dashboard-metric humidity temperature-card-${humidityZone}`}><div className="temperature-heading"><span>Humidity</span><b>{humidityTrend}</b></div><strong>{averageHumidity.toFixed(1)}%</strong>{sensorTriplet(humiditySensors)}<div className="temperature-target"><span>Target: {climate.humidity_target ?? "--"}% ({range(climate.humidity_min, climate.humidity_max, "%")})</span><b>{humidityTrend}</b></div><small className="temperature-zone-label">{zoneLabel(humidityZone)}</small><div className="temperature-bar"><i className="cold" /><i className="zone" /><i className="hot" /></div></article><article className={`dashboard-metric soil temperature-card-${soilZone}`}><div className="temperature-heading"><span>Soil moisture</span><b>{soilTrend}</b></div><strong>{averageSoil.toFixed(1)}%</strong><div className="temperature-sensors"><span><b>R</b>{soilSensors.right.toFixed(1)}</span><span><b>L</b>{soilSensors.left.toFixed(1)}</span></div><div className="temperature-target"><span>Target: 65 - 80%</span><b>{soilTrend}</b></div><small className="temperature-zone-label">{zoneLabel(soilZone)}</small><div className="temperature-bar"><i className="cold" /><i className="zone" /><i className="hot" /></div></article><article className="dashboard-metric season"><span>Climate profile</span><strong>{season}</strong><small>{climate.period ? `${climate.period} targets` : "Waiting for the Pi"}</small></article></section><TrendGraph history={history} /><section className="dashboard-grid"><article className="dashboard-panel"><h2>Active actuators</h2><div className="actuator-summary"><strong>{active}</strong><span>active now</span></div><div className="health-row"><span>Fans</span><b>{activeFans}/6</b></div><div className="health-row"><span>LEDs</span><b>{activeLeds}/4</b></div><div className="health-row"><span>Heat lamp</span><b>{on("do6") ? "ON" : "OFF"}</b></div></article><article className="dashboard-panel dashboard-wide"><h2>Current outputs</h2><div className="output-grid">{[{ key: "do0", label: "LED 1 power" }, { key: "do1", label: "LED 2 power" }, { key: "do2", label: "LED 3 power" }, { key: "do3", label: "LED 4 power" }, { key: "do4", label: "Irrigation" }, { key: "do5", label: "Mist maker" }, { key: "do6", label: "Heat lamp" }, { key: "do10", label: "Waterfall" }, { key: "do11", label: "Orchid dripper" }].map(({ key, label }) => <div className="output-chip" key={key}><i className={on(key) ? "on" : ""} /><span>{label}</span><b>{on(key) ? "ON" : "OFF"}</b></div>)}</div></article></section></div>;
}

export default function Home() {
  const [now, setNow] = useState<Date | null>(null);
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<RuntimeStatus>({});
  const [history, setHistory] = useState<HistoryItem[]>([]);
  useEffect(() => { setNow(new Date()); const timer = window.setInterval(() => setNow(new Date()), 1000); return () => window.clearInterval(timer); }, []);
  useEffect(() => {
    const refresh = async () => {
      try {
        const [statusResponse, historyResponse] = await Promise.all([fetch("/api/status", { cache: "no-store" }), fetch("/api/history", { cache: "no-store" })]);
        if (!statusResponse.ok) { setConnected(false); return; }
        const nextStatus = await statusResponse.json() as RuntimeStatus;
        const historyPayload = historyResponse.ok ? await historyResponse.json() : [];
        setHistory(Array.isArray(historyPayload) ? historyPayload : []);
        setStatus(nextStatus);
        setConnected(true);
      } catch {
        // Keep the last known readings while the database is unavailable.
        setConnected(false);
      }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), 30000);
    return () => window.clearInterval(timer);
  }, []);
  const time = (date: Date | null) => date ? date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "--:--";
  return <main className="shell"><aside className="sidebar"><div className="brand"><span className="brand-mark">◒</span><div><h1>Terrarium</h1><p>Climate Control</p></div></div><nav className="nav"><button className="active">⌂ <span>Dashboard</span></button></nav><div className="sidebar-footer"><span className="live-dot" /> {!connected ? "No cloud data" : status.stale ? "Pi offline" : "System online"}<br /><small>Last Pi update {time(status.updatedAt ? new Date(status.updatedAt * 1000) : null)}</small></div></aside><section className="main"><header className="topbar"><div><span className="eyebrow">Terrarium control center</span><h1>Live dashboard</h1><p>Read-only monitoring and actuator status.</p></div><time className="clock">{time(now)}<small> Local time</small></time></header><DashboardView status={status} history={history} /></section></main>;
}
