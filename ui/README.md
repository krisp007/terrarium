# TerraControl UI

Read-only Next.js dashboard for the local Costa Rica rainforest terrarium. It
cannot change settings or switch actuators; do that on the Pi's own pages
(`http://<pi-ip>:8080/settings` and `/override`).

## Run

Requires Node.js 20+ and npm:

```bash
npm install
TERRARIUM_PI_URL=http://192.168.24.166:8080 npm run dev
```

Open `http://localhost:3000`.

Run the app on a PC or another host, not on the Pi, and set `TERRARIUM_PI_URL`
to the Pi's reachable address.

- `/api/status` shows the current Pi, MQTT, ESP32 and Moxa state.
- `/api/history` shows persisted sensor and command history.

Both routes only support `GET`. To publish the dashboard outside your network,
expose this app only, never port 8080 of the Pi: the Pi pages have no password.

In PowerShell, set the backend before starting Next.js:

```powershell
$env:TERRARIUM_PI_URL = "http://192.168.24.166:8080"
npm run dev
```
