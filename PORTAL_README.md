# Camply Colorado Web Portal

Self-contained Docker web portal for managing continuous `camply` campsite searches (including `ColoradoStateParks`, `LarimerCounty`, `ReserveAmerica`, `RecreationDotGov`, and `Yellowstone`) with built-in **Home Assistant** and **Email (SMTP)** notification controls.

## Quick Start (Any Machine)

The database engine (**SQLite**) runs **inside the container** — no separate database server or container is required:

```bash
git clone https://github.com/cjromero/camply-colorado.git
cd camply-colorado
docker compose up -d --build
```

Open **`http://localhost:8080`** (or `http://<server-ip>:8080`).

## Data & Storage
All persistent files live **outside the container** at `${CAMPLY_DATA_DIR:-./data}` (mounted to `/data`), so rebuilding or upgrading the container preserves everything and you can point `CAMPLY_DATA_DIR` to high-volume storage:
- `camply_portal.db` — SQLite database (searches, notification settings, preferences)
- `secrets.env` — Home Assistant token, SMTP password, optional API keys (`0600`)
- `state/` — `*_found.json` deduplication state files
- `logs/` — rotated per-search `.log` files

To use a custom/high-volume path, copy `.env.example` to `.env` and set:
```bash
CAMPLY_DATA_DIR=/path/to/your/storage/camply
```
*(Note: Keep `camply_portal.db` on local disk rather than SMB/CIFS shares to avoid SQLite file-locking issues.)*

## Optional: Behind Shared Caddy Reverse Proxy (`http://camp.internal`)

```bash
docker network create proxy
cp -r deploy/caddy /path/to/services/caddy
(cd /path/to/services/caddy && docker compose up -d)
docker compose -f docker-compose.yml -f docker-compose.proxy.yml up -d --build
```

## Features
- **Search Dashboard**: Start, stop, restart, edit, clone, archive, and monitor searches with live status and found-site counts.
- **Campground Lookup**: Live search across all supported providers plus Colorado park presets.
- **Per-Search Notification Controls**: Choose channels (`homeassistant`, `email`, `ntfy`, `pushover`, `webhook`, `silent`), Home Assistant `notify.*` targets, grouped digest vs. individual alerts, email recipients, quiet hours, and re-alert cooldowns.
- **Found Sites & Live Logs**: Clickable booking links from `*_found.json` and real-time Server-Sent Events (SSE) log streaming.
