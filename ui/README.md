# TerraControl UI

Read-only Next.js dashboard for the local Costa Rica rainforest terrarium. It
cannot change settings or switch actuators; do that on the Pi's own pages
(`http://<pi-ip>:8080/settings` and `/override`).

## Run locally

The dashboard reads from Azure Cosmos DB, not from the Pi. Requires Node.js 20.9+.
Copy `.env.example` to `.env.local`, fill in the account URL and a **read-only**
key, then:

```bash
npm install
npm run dev
```

Open `http://localhost:3000`.

## Data

The Pi's `terrarium-cosmos-sync.timer` uploads every 15 minutes: the history and
one current-status document. The dashboard therefore lags up to 15 minutes and
shows **Pi offline** when the status is older than 35 minutes.

- `/api/status`: current status, cached for 1 minute.
- `/api/history`: one reading per 15 minutes over 24 hours, cached for 5 minutes.

Both routes only support `GET` and the dashboard is public. Never expose port
8080 of the Pi: the Pi pages have no password.

## Deploy to Azure App Service

Run once, in PowerShell, after `az login`. The app name must be globally unique.

```powershell
$rg = "rg-terrarium-prod"
$cosmos = "cosmos-terrarium-prod"
$app = "<unique-app-name>"

az appservice plan create --name plan-terrarium --resource-group $rg --is-linux --sku F1
az webapp create --name $app --resource-group $rg --plan plan-terrarium --runtime "NODE:22-lts"
$key = az cosmosdb keys list --name $cosmos --resource-group $rg --type read-only-keys --query primaryReadonlyMasterKey -o tsv
az webapp config appsettings set --name $app --resource-group $rg --settings "COSMOS_URL=https://$cosmos.documents.azure.com:443/" "COSMOS_KEY=$key" COSMOS_DATABASE=db-terrarium HOSTNAME=0.0.0.0 SCM_DO_BUILD_DURING_DEPLOYMENT=false
az webapp config set --name $app --resource-group $rg --startup-file "node server.js"
az webapp update --name $app --resource-group $rg --https-only true
```

Build and publish, also for later updates, from the `ui` folder:

```powershell
npm ci
npm run build
Copy-Item -Recurse .next\static .next\standalone\.next\static
tar -a -c -f .next\dashboard.zip -C .next\standalone .
az webapp deploy --name $app --resource-group $rg --src-path .next\dashboard.zip --type zip
```

The dashboard is then available at `https://<unique-app-name>.azurewebsites.net`.
The free F1 plan sleeps when idle, so the first visit can be slow.
