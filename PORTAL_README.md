# CampScout Web Portal — Setup & Operations Guide

**CampScout** is a self-contained Docker web portal built on [`camply`](https://github.com/juftin/camply) for finding campsites, viewing interactive park maps, and managing continuous cancellation watches with **Home Assistant** and **Email (SMTP)** notifications.

---

## Docker Setup (Repo vs. Image)

- **What is in this Git repo:** The Docker build recipe (`Dockerfile`, `docker-compose.yml`, `docker-compose.proxy.yml`, `.env.example`, and `deploy/caddy/`) plus a GitHub Actions workflow (`.github/workflows/docker.yaml`) that tests and publishes multi-arch (`amd64`/`arm64`) images to **`ghcr.io/cjromero/campscout:latest`**.
- **What is NOT in this Git repo:** Compiled image layers and runtime data (`data/`, `secrets.env`, `*.db`, `.env`).

### Option A: Pull the Pre-Built Image (GHCR)

```bash
docker run -d --name camply-portal --restart unless-stopped \
  -p 8080:8080 \
  -e TZ=America/Denver \
  -v "$(pwd)/data:/data" \
  ghcr.io/cjromero/campscout:latest
```

*(Note: After the first workflow run, ensure the package visibility in GitHub → Packages → `campscout` is set to **Public** if others will pull it without logging in.)*

### Option B: Build Locally with Docker Compose

```bash
git clone https://github.com/cjromero/campscout.git
cd campscout
cp .env.example .env   # optional
docker compose up -d --build
```

Open **`http://localhost:8080`** (or `http://<server-ip>:8080`).

### Environment Variables (`.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `TZ` | `America/Denver` | Container timezone for logs, quiet hours, and date checks |
| `CAMPLY_PORT` | `8080` | Host port mapped to container port `8080` |
| `CAMPLY_DATA_DIR` | `./data` | Host directory mounted to `/data` (SQLite DB, secrets, state, logs) |

---

## Optional: Behind Shared Caddy Reverse Proxy (`http://camp.internal`)

1. Create the shared Docker network and copy the Caddy config:
   ```bash
   docker network create proxy
   cp -r deploy/caddy /path/to/services/caddy
   (cd /path/to/services/caddy && docker compose up -d)
   ```
2. Add a local DNS rewrite pointing `camp.internal` → `<your-server-ip>` (e.g., in AdGuard Home or Pi-hole).
3. Start CampScout attached to the `proxy` network:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.proxy.yml up -d --build
   ```
   *(Or run `bash scripts/deploy_proton.sh`, which honors `CAMPLY_REPO_DIR` and `CADDY_DIR`.)*

---

## Configuration (Settings Tab)

### 1. Global Notification Settings
Shared across all enabled channels:
- **Active Channels:** `homeassistant`, `email`, `ntfy`, `pushover`, `webhook`, or `silent`
- **Alert Title / Subject Prefix** (default: `CampScout`)
- **Alert Priority** (`high`, `normal`, `silent`)
- **Add Book Now & CampScout buttons**, **Group multiple sites into 1 alert**
- **Re-alert Hours**, **Notify on First Check**, **Deduplicate (Offline State)**, and **Quiet Hours**
- Saving settings automatically restarts enabled non-expired watches with the new configuration.

### 2. Home Assistant
- Expand **Connection settings (URL, token, SSL)** and enter your Home Assistant URL (e.g. `https://your-ha.example.com` or `http://192.168.1.x:8123`) and a **Long-Lived Access Token** (*HA → Profile → Security → Long-Lived Access Tokens*).
- Select **Target Devices** (individual phones/TVs, **Web Portal** = `persistent_notification`, or **All**).
- Choose **Persistent** (stays until dismissed) vs **Notify & go away**.
- Click **Save Settings**, then **Send Test HA Alert**.

### 3. Email (SMTP)
- For **Gmail**, turn on 2-Step Verification and generate a **16-letter App Password** (*not* your regular account password).
- Set **SMTP Username** to your full email address (`you@gmail.com`).
- Use the **Gmail SSL (465)** or **Gmail STARTTLS (587)** preset button.
- Click **Save Settings**, then **Send Test Email**.

### 4. Home Location (Distance & Driving Directions)
- Enter your **Latitude** and **Longitude** (you can paste a `"lat, lon"` pair directly into **Latitude** to auto-split both fields).
- Use the **Look up by address (LatLong.net) ↗**, **Open Google Maps ↗**, and **Verify pin on Google Maps ↗** links to confirm the right coordinates before saving.

---

## Interactive Maps & Climate Data

- **National Parks (`RecreationDotGov`):** Leaflet satellite/topo map using official RIDB per-campsite GPS pins, attributes, and photos.
- **Colorado State Parks (`ColoradoStateParks`):** Fetches official ReserveAmerica vector SVG maps (`displayGISMap=true`), sanitizes them (stripping Adobe Illustrator private blobs, DTD/entities, scripts, and event handlers), serves them via `GET /api/campgrounds/{provider}/{facility_id}/map.svg` with strict CSP, and overlays interactive campsite & amenity pins using `L.CRS.Simple`. Campsite photos are upgraded from `180×120` to `540×360` when available.
- **Weather Normals:** `GET /api/climate` fetches 5-year daily highs/lows (°F) and elevation from the keyless Open-Meteo Archive API and caches results in SQLite for 30 days.

---

## Data & Backups

Everything persistent lives in `${CAMPLY_DATA_DIR:-./data}`:
- `camply_portal.db` — SQLite database (watches, settings, 7-day campground/SVG cache, 30-day climate cache, portal health results)
- `secrets.env` — API tokens & SMTP password (`chmod 600`)
- `state/` — per-watch `*_found.json` deduplication state
- `logs/` — rotated per-watch log files

Keep `camply_portal.db` on local disk rather than SMB/CIFS shares to avoid SQLite file-locking issues.

---

## Running Unit Tests

```bash
bash scripts/run_tests.sh
```

Runs all 59+ offline mocked tests inside an ephemeral container based on the CampScout image so `pytest` is not bundled into production.
