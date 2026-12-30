# ⛺ CampScout

**CampScout** is a self-hosted, mobile-friendly Docker web portal for finding available campsites, exploring interactive park maps, and running continuous cancellation watches with **Home Assistant** and **Email (SMTP)** alerts.

Built on top of [`juftin/camply`](https://github.com/juftin/camply) (`0.34.4`), CampScout extends it with a check-first **Find & Book** workflow, interactive GPS & vector SVG campground maps, Western US & Canadian state/provincial park providers, typical monthly weather normals, distance/driving directions from home, and a full browser-based portal for managing watches and notifications.

---

## Screenshots

### Find & Book — Region Selection & Hybrid Satellite Map
![CampScout Find & Book](docs/screenshots/find-and-book.png)

### Interactive Colorado State Park SVG Map (Mueller State Park)
![CampScout Interactive SVG Park Map](docs/screenshots/svg-park-map.png)

### Watches Dashboard & Mobile View
| Watches Dashboard | Mobile Interactive Map |
| :---: | :---: |
| ![CampScout Watches](docs/screenshots/watches.png) | <img src="docs/screenshots/mobile-map.png" alt="CampScout Mobile Map" width="260" /> |

---

## Quick Start (Docker)

The **SQLite** database runs **inside** the container — no separate database server is required. Persistent data lives outside the container at `${CAMPLY_DATA_DIR:-./data}`:

```bash
git clone https://github.com/cjromero/campscout.git
cd campscout
cp .env.example .env   # optional: set TZ, CAMPLY_PORT, or CAMPLY_DATA_DIR
docker compose up -d --build
```

Open **`http://localhost:8080`** (or `http://<server-ip>:8080`).

> **Pre-built Docker images:** Every push to `main` runs unit tests and publishes a multi-arch (`amd64`/`arm64`) image to **`ghcr.io/cjromero/campscout:latest`** via GitHub Actions. You can either build locally (`docker compose up -d --build`) or pull the pre-built image:
> ```bash
> docker pull ghcr.io/cjromero/campscout:latest
> ```

---

## Key Features

- **Find & Book (Check-First Flow):** Set equipment type/length at the top, pick a **Region → Park Type → searchable Park / Campground**, check live availability for your exact dates, and either **Book Now ↗** or launch a cancellation watch with one click.
- **Interactive Park & Campsite Maps:**
  - **National Parks (`Recreation.gov`):** Hybrid satellite & topo Leaflet map with per-campsite GPS pins, site photos, driveway length, hookups, and click-to-watch selection.
  - **Colorado State Parks (`ReserveAmerica`):** Official vector **SVG park maps** rendered in Leaflet (`L.CRS.Simple`) with exact `(x, y)` campsite pins, amenity markers, loop/hookup/length attributes, and `540×360` per-site photos.
  - **Region Map:** Always-visible square hybrid satellite overview map showing your selected campground.
- **Campground Insights:**
  - **Typical High & Low Temperatures:** 5-year monthly averages (°F) and elevation via the keyless **Open-Meteo Archive API** (cached 30 days in SQLite), with a click-to-expand 12-month grid highlighting your trip month(s).
  - **Distance & Directions from Home:** Configure home **Latitude / Longitude** in Settings (with quick links to look up coordinates by address and verify your pin on Google Maps) for straight-line distance pills and driving directions.
  - **Amenities & Cancellation Policies:** Electric, fresh water, and dump station summaries plus provider-specific cancellation policy notes.
- **Watches Dashboard:** Unified color-coded status cards (`found`, `running`, `stopped`, `error`, `expired`), top-bar clickable status counters, locked campground location on edit, found-site booking links, and live SSE log streaming.
- **Global Notification Controls:**
  - **Home Assistant:** Select specific mobile devices, TVs, and/or **Web Portal** (`persistent_notification`), choose **Persistent** vs **Notify & go away**, Android channel, priority, action buttons, watch error / portal health panel alerts, and optional `campscout_site_found` events.
  - **Email (SMTP):** Multipart **HTML + plain-text** alerts with styled **Book Now ↗** / **Open CampScout** buttons, grouped digests, priority headers, and SSL/STARTTLS presets.
  - **Other channels:** `ntfy`, `Pushover`, `Webhook`, and `silent`.
  - **Shared global options:** Quiet hours, re-alert cooldown, notify on first check, deduplication (offline state), and alert prefix/priority/grouping.
- **Daily Portal Health Checks:** Background check across all 14 campground portals with a live green/red status table and manual **Verify All Portals** button in Settings.
- **Mobile-Friendly UI:** Responsive layouts for phones and tablets with no-cache HTML delivery so updates show up cleanly on reload.

---

## Supported Regions & Providers

| Region | Agencies / Providers |
|---|---|
| **Colorado (CO)** | Recreation.gov (Federal), Colorado State Parks (ReserveAmerica, incl. interactive SVG maps), Larimer County |
| **Arizona (AZ)** | Recreation.gov, Arizona State Parks (UseDirect) |
| **New Mexico (NM)** | Recreation.gov, New Mexico State Parks (ReserveAmerica) |
| **Utah (UT)** | Recreation.gov, Utah State Parks (ReserveAmerica) |
| **Nevada (NV)** | Recreation.gov, ReserveNevada (UseDirect) |
| **California (CA)** | Recreation.gov, ReserveCalifornia (UseDirect) |
| **Oregon (OR)** | Recreation.gov, Oregon State Parks (ReserveAmerica), Oregon Metro (UseDirect) |
| **Idaho (ID)** | Recreation.gov |
| **Wyoming (WY)** | Recreation.gov, Yellowstone, Wyoming State Parks (UseDirect) |
| **Montana (MT)** | Recreation.gov, Montana State Parks (ReserveAmerica) |
| **Washington (WA)** | Recreation.gov, Washington State Parks & Tacoma Power (GoingToCamp) |
| **British Columbia (BC)** | Parks Canada & BC Parks (GoingToCamp) |
| **Alberta (AB)** | Parks Canada (GoingToCamp) |

---

## Persistent Data & Storage

All runtime state is stored under `${CAMPLY_DATA_DIR:-./data}` (mounted to `/data` inside the container) and excluded from Git:
- `camply_portal.db` — SQLite DB (watches, settings, cached campground info, SVG maps, climate normals, portal health)
- `secrets.env` — Home Assistant token, SMTP password, optional provider keys (`0600`)
- `state/` — `*_found.json` deduplication state files
- `logs/` — rotated per-watch `.log` files

> Keep `camply_portal.db` on local disk rather than SMB/CIFS shares to avoid SQLite file-locking issues.

---

## Testing

Offline mocked unit tests run inside an ephemeral container so `pytest` stays out of the production image:

```bash
bash scripts/run_tests.sh
```

Covers Western US & Canada providers, region/park lookup, availability checks, cancellation policies, amenity parsing, Haversine distance & Google Maps directions URLs, geocoding, Open-Meteo climate normals, ReserveAmerica SVG sanitization/parsing, Home Assistant & HTML email notifications, and watch status transitions.

---

## More Documentation

- Detailed deployment, reverse proxy (`http://camp.internal`), Home Assistant, and SMTP setup guide: **[`PORTAL_README.md`](PORTAL_README.md)**
- Upstream `camply` CLI documentation & license: **[`juftin/camply`](https://github.com/juftin/camply)** (MIT License)
