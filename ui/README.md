# TerraControl UI

Next.js dashboard for the local Costa Rica rainforest terrarium.

## Run

Requires Node.js 20+ and npm:

```bash
npm install
TERRARIUM_PI_URL=http://192.168.24.166:8080 npm run dev
```

Open `http://localhost:3000`.

During development, run the app on your PC and set `TERRARIUM_PI_URL` to the Pi's reachable address. For production, the UI can also run on the Pi; its API routes then use the local controller API at `127.0.0.1:8080`.

- `/api/status` shows the current Pi, MQTT, ESP32 and Moxa state.
- `/api/history` shows persisted sensor and command history.
- **Terrarium Settings** loads the Pi's `TERRARIUM_SETTINGS_FILE`. Saving writes
  the complete configuration back to that file and applies it to the running
  climate controller immediately. The Pi service account must be able to write
  to the settings file's directory.
- **Seasonal Schedule** continues to edit monthly UI profiles separately from
  the live climate settings.

In PowerShell, set the backend before starting Next.js:

```powershell
$env:TERRARIUM_PI_URL = "http://192.168.24.166:8080"
npm run dev
```

## Production on the Raspberry Pi

The production server requires Node.js 20+ and runs on port 3000. Build it on
the Pi so Next.js includes native dependencies for the Pi's architecture. The
first build uses extra CPU and memory; do it when temporary load on the
controller is acceptable.

From the project directory on the Pi:

```bash
cd ~/terrarium-project/ui
node --version
npm ci
npm run build
mkdir -p .next/standalone/.next
cp -a .next/static .next/standalone/.next/static
if [ -d public ]; then cp -a public .next/standalone/public; fi
sudo install -m 0644 ../services/terrarium-ui.service /etc/systemd/system/terrarium-ui.service
sudo systemctl daemon-reload
sudo systemctl enable --now terrarium-ui.service
```

Open `http://<pi-ip>:3000`. The service starts the UI on boot and connects its
API routes to the Pi's local controller. Keep port 3000 on a trusted network;
the UI exposes settings and actuator controls.

For later updates, stop the UI before rebuilding, then start it again:

```bash
sudo systemctl stop terrarium-ui.service
cd ~/terrarium-project
git pull
cd ui
npm ci
npm run build
mkdir -p .next/standalone/.next
cp -a .next/static .next/standalone/.next/static
if [ -d public ]; then cp -a public .next/standalone/public; fi
sudo systemctl start terrarium-ui.service
```
