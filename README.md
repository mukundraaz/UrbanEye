# URBAN EYE — Smart Urban Road & Traffic Intelligence System

Urban Eye turns raw road footage into auditable, map-ready municipal work orders.

A road video is uploaded, sampled with OpenCV, run through a **trained YOLOv8 road-defect model**, deduplicated over time, scored by a **separate rule-based severity module**, optionally located through a **timestamped GPX track**, and stored in **MySQL**. The React dashboard then exposes interactive Leaflet mapping, detection review with annotated evidence frames, issue assignment/resolution and CSV/JSON exports.

> **Truthfulness rules built into the product**
> - No detection, coordinate, severity or success status is ever fabricated.
> - Only classes that actually exist in the trained weights are enabled.
> - A detection without a matching GPS timestamp stays at `location_status = "unavailable"` with `NULL` coordinates and is **not** plotted.
> - Unsupported categories are reported as `null` / "unavailable", never as zero counts.
> - Missing model weights, corrupt videos, invalid GPX and inference failures surface as explicit errors.

---

## 1. Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 18 (JavaScript, JSX), Vite 5,~ React Router 6, plain **CSS3** (single hand-written stylesheet, no Tailwind/Bootstrap/MUI), Leaflet 1.9 + React-Leaflet 4 + OpenStreetMap tiles |
| Backend | Python 3.10, FastAPI 0.111, SQLAlchemy 2, Pydantic 2, PyMySQL, python-jose (JWT), bcrypt, gpxpy, Uvicorn |
| AI | Ultralytics YOLOv8 (`ultralytics 8.4.x`), OpenCV, NumPy |
| Database | **MySQL 8 only** (no SQLite / PostgreSQL / MongoDB anywhere, including tests) |
| Tests | pytest, FastAPI TestClient, real MySQL test database (`urbaneye_test`) |

---

## 2. Project structure

```
PROJECT/
├─ ai_module/                     # Framework-agnostic AI pipeline
│  ├─ config.yaml                 # model / frames / tracking / GPS / classes / severity rules
│  ├─ config.py                   # YAML loader + env overrides + metadata helpers
│  ├─ detector.py                 # YOLOv8 wrapper (never falls back to another model)
│  ├─ frame_extractor.py          # OpenCV sampling at a configurable interval + timestamps
│  ├─ pipeline.py                 # sampling → inference → tracking/dedup → GPS → annotated JPEGs
│  ├─ gps_sync.py                 # GPX parsing + timestamp alignment (exact / interpolated / unavailable)
│  ├─ severity.py                 # Documented rule-based severity module
│  ├─ models/urbaneye_yolov8.pt   # Trained weights (required, not committed to git)
│  └─ tests/                      # Unit tests (severity, GPS sync, frame extractor, pipeline)
├─ backend/
│  ├─ main.py                     # FastAPI app, routers, error handlers, /api/health, /api/model/info
│  ├─ config.py                   # Pydantic settings (.env)
│  ├─ database/connection.py      # MySQL engine/session, init_db, default departments
│  ├─ models/                     # users, uploaded_videos, detections, issues, departments, gps_records
│  ├─ schemas/                    # Pydantic request/response validation
│  ├─ services/                   # auth, video, ai orchestration, gps re-sync, serializers
│  ├─ api/                        # auth, videos, analysis, detections, map, dashboard, issues, gps, reports, departments
│  └─ tests/                      # Unit + API + full real-YOLO integration tests (MySQL test DB)
├─ frontend/
│  ├─ src/pages/                  # Login, Register, Dashboard, Upload, Results, Map, Issues, Reports
│  ├─ src/components/             # Layout, ProtectedRoute, UI primitives, GPX modal, detection detail modal
│  ├─ src/context/AuthContext.jsx # JWT session handling
│  ├─ src/services/api.js         # Full typed-by-convention API client (XHR upload progress, downloads)
│  ├─ src/styles/index.css        # Complete plain CSS3 design system + responsive layout
│  ├─ Dockerfile / nginx.conf     # Production build + reverse proxy
├─ database/schema.sql            # Reference MySQL schema + seed departments
├─ scripts/init_local_mysql.sql   # Create DBs/user for local MySQL
├─ sample_videos/                 # pothole_video.mp4 (real detections), normal_road_video.mp4 (no detections)
├─ docker-compose.yml             # MySQL + backend + frontend
├─ requirements.txt / requirements-dev.txt / ai_module/requirements.txt
├─ .env.example                   # Configuration template
└─ pytest.ini
```

---

## 3. Quick start (Windows, local)

### 3.1 Prerequisites
- Python 3.10+, Node.js 18+ (tested on Node 26 / npm 11), MySQL 8.0 (or Docker Desktop).

### 3.2 Create the virtual environment & install dependencies

```powershell
cd C:\Users\mukun\OneDrive\Desktop\PROJECT
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

`requirements-dev.txt` includes backend + AI + test dependencies (FastAPI, SQLAlchemy, PyMySQL, torch, ultralytics, OpenCV, pytest, httpx, gpxpy).

### 3.3 Start MySQL 8 on port 3307

Two supported options.

**Option A — Docker (easiest):**

```powershell
docker compose up -d mysql
# Applies database/schema.sql automatically on first boot and exposes 127.0.0.1:3307
```

**Option B — existing local MySQL 8 installation** (what was used during development):

```powershell
# 1. Initialise a project-local data directory (once)
& 'C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqld.exe' --no-defaults `
  --basedir='C:\Program Files\MySQL\MySQL Server 8.0' `
  --datadir='C:\Users\mukun\OneDrive\Desktop\PROJECT\.mysql\data' `
  --initialize-insecure --console

# 2. Start the server on 127.0.0.1:3307
& 'C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqld.exe' --no-defaults `
  --basedir='C:\Program Files\MySQL\MySQL Server 8.0' `
  --datadir='C:\Users\mukun\OneDrive\Desktop\PROJECT\.mysql\data' `
  --port=3307 --bind-address=127.0.0.1 --mysqlx=0 --skip-log-bin

# 3. In another terminal: create databases + application user
Get-Content scripts\init_local_mysql.sql | & 'C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe' --no-defaults -h 127.0.0.1 -P 3307 -u root
```

Port **3307** is used to avoid clashing with a default MySQL service on 3306. Any MySQL 8 instance works — just update `DATABASE_URL` / `TEST_DATABASE_URL`.

### 3.4 Configure `.env`

Copy `.env.example` to `.env` and adjust:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | MySQL SQLAlchemy URL for the app, e.g. `mysql+pymysql://urbaneye:urbaneye_pass@127.0.0.1:3307/urbaneye_db` |
| `TEST_DATABASE_URL` | Separate MySQL database used **only** by pytest (`urbaneye_test`) |
| `SECRET_KEY` | Long random string for JWT signing (generate with `python -c "import secrets;print(secrets.token_urlsafe(48))"`) |
| `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT settings (HS256, 1440 min) |
| `UPLOAD_DIR` | Upload storage root (default `uploads`; tests override to `.test-uploads`) |
| `MAX_FILE_SIZE_MB`, `MAX_GPX_SIZE_MB` | Upload limits (500 MB video, 5 MB GPX) |
| `MODEL_PATH` | Path to the trained weights (`ai_module/models/urbaneye_yolov8.pt`) |
| `CONFIDENCE_THRESHOLD`, `FRAME_INTERVAL`, `MAX_FRAMES`, `YOLO_DEVICE` | AI pipeline overrides (`0.25`, `15`, `600`, `cpu`) |
| `CORS_ORIGINS` | Comma-separated frontend origins |

The backend creates all tables automatically on startup (`Base.metadata.create_all`) and seeds four departments. `database/schema.sql` documents the same schema for manual setup.

> **Model weights:** `ai_module/models/urbaneye_yolov8.pt` must exist. It is ignored by git because it is a binary; copy the trained weights into that exact path. If the file is missing or invalid, the API reports `model.ready = false` with the error, `POST /api/analysis/{id}` returns **503**, and the UI shows "AI model not loaded". **No other model is ever substituted.**

### 3.5 Run the backend

```powershell
cd C:\Users\mukun\OneDrive\Desktop\PROJECT
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

- API docs: <http://127.0.0.1:8000/docs>
- Health: <http://127.0.0.1:8000/api/health> (DB connectivity + model readiness + class list)
- Startup takes ~15 s while the YOLO weights load on CPU.

### 3.6 Run the frontend

```powershell
cd C:\Users\mukun\OneDrive\Desktop\PROJECT\frontend
npm install
npm run dev          # http://127.0.0.1:5173  (proxies /api and /uploads to 127.0.0.1:8000)
# npm run build      # production bundle in frontend/dist
```

Create an account on the **Register** page, sign in, and follow the workflow below.

---

## 4. End-to-end workflow

1. **Upload** (`/upload`) — drag & drop or browse an `.mp4`, `.avi` or `.mov` (≤ 500 MB). The browser validates type/size and shows a local preview; upload progress is tracked via XHR. The server validates the container by decoding a frame with OpenCV, probes duration/FPS/resolution, stores the file, and sets status `uploaded`.
2. **(Optional but required for the map) Attach GPX** — click **Attach GPX**, provide a timestamped `.gpx` track and optionally the **UTC start time of the video's first frame** plus a time offset. The backend replaces that video's GPS records and re-locates every existing detection.
3. **Run AI analysis** — click **Start AI analysis** (or **Re-analyse** with confirmation semantics `?force=true`). Processing runs in the background; the UI polls status/progress every 1.5 s. Statuses: `uploaded → queued → processing → completed | failed`.
4. **Detection Results** (`/results`) — filter by video, severity, class and GPS status; inspect annotated frames, bounding boxes, confidence, severity, coordinates and linked issue in a detail dialog. A per-video view polls until analysis finishes.
5. **Live Map** (`/map`) — React-Leaflet + OpenStreetMap tiles with zoom/pan, auto-fit bounds and severity-coloured markers (Low green, Medium orange, High red, Critical dark red). Only detections with real GPX-backed coordinates are plotted; unmatched detections are stored without coordinates and excluded. Category, severity and defect-class filters run locally without page reloads; the **Mapped Detections** counter and **Visible Coordinate Bounds** reflect the currently visible markers. Popups show category, confidence %, severity, latitude/longitude, video timestamp, frame number, GPS timestamp and video name, with a **View detection frame** action. The interactive empty map shows **"No geolocated detections yet."** with **Attach GPX Track** and **View All Detections** buttons (no blurred/disabled background). **Refresh** reloads detections, statistics and GPS status from the API.
6. **Issue Management** (`/issues`) — every detection automatically creates an `open` issue. Assign/reassign to a department, and move status through `open → assigned → in_progress → resolved`.
7. **Reports** (`/reports`) — download filtered CSV and JSON exports for detections and issues.

### Dashboard (`/`)
All numbers come live from MySQL via `GET /api/dashboard/stats`: total detections, potholes, crack detections, high-severity count, GPS-located count and coverage %, open/resolved issues, severity and class breakdowns, issue pipeline, GPS track points, and unsupported categories (shown as **UNAVAILABLE**, reported as `null` in JSON).

---

## 5. AI pipeline (detailed)

### 5.1 Model & classes
`ai_module/models/urbaneye_yolov8.pt` — YOLOv8 weights trained on RDD2022-style pavement defects. The classes actually present in the loaded weights are read at runtime:

| Class key | Display name | Category | Base severity |
|---|---|---|---|
| `pothole` | Pothole | `pothole` | high |
| `alligator_crack` | Alligator Crack | `road_damage` | high |
| `transverse_crack` | Transverse Crack | `road_damage` | medium |
| `longitudinal_crack` | Longitudinal Crack | `road_damage` | low |

**Unsupported categories** (requested in the product brief but absent from the weights) are disabled everywhere and exposed by the API as unsupported entries: `Waterlogging`, `Missing Zebra Crossing`, `Road Obstruction`. They never produce detections, and dashboard fields `total_waterlogging`, `total_missing_zebra_crossings`, `total_road_obstructions` are `null`.

### 5.2 Frame sampling & inference
- OpenCV reads the uploaded video sequentially; every **Nth frame** (`FRAME_INTERVAL`, default 15 → 2 samples/s at 30 fps) is processed, capped at `MAX_FRAMES` (default 600). Frame timestamp = `frame_index / fps`, preserving the original video timeline.
- Preprocessing: BGR→RGB handled by the predictor; optional letterbox/resizing is done inside Ultralytics at inference size `imgsz: 640` (configurable in `ai_module/config.yaml`).
- YOLO returns class, confidence and pixel bounding box (`x1, y1, x2, y2`) in source-frame coordinates; detections below `confidence_threshold` (default 0.25) or with unsupported classes are dropped.
- Each kept detection gets an **annotated JPEG** saved under `uploads/frames/` (`det_<uuid>.jpg`) drawing the box and `class confidence%` label. The DB stores the relative path `frames/<uuid>.jpg`; the API returns `/uploads/frames/<uuid>.jpg` served statically.

### 5.3 Temporal deduplication
The same physical defect typically appears in many consecutive sampled frames. The pipeline tracks detections of the same class across consecutive sampled frames:
- merge when IoU ≥ `tracking.iou_threshold` (0.30) and the time gap ≤ `tracking.max_gap_seconds` (2.5 s);
- each track is persisted **once**, keeping the highest-confidence observation (its timestamp, bbox and annotated frame);
- the original evidence frame for the best observation is stored on disk and referenced.

This prevents one pothole lasting two seconds from becoming a cluster of map markers.

### 5.4 Severity — separate rule-based module (`ai_module/severity.py`)
**YOLO does not determine severity.** For each detection:

```
score = base[class] + (1 if confidence >= 0.70 else 0) + (1 if bbox_area / frame_area >= 0.03 else 0)
severity = min(score, 3) mapped onto [low, medium, high, critical]
```

Base levels, thresholds and level names live in `ai_module/config.yaml` (`severity:` section), so the rule is documented, testable and configurable. Each result includes machine-readable reasons. Score index: 0 = low, 1 = medium, 2 = high, 3 = critical (capped). Example: `pothole` (base high = 2) with confidence 0.85 and a box covering 6% of the frame → 2 + 1 + 1 = 4 → capped at **critical**.

### 5.5 GPS synchronisation (`ai_module/gps_sync.py`)
Video frames have only relative timestamps. The user supplies an absolute anchor:

```
target_utc = video_start_utc + frame_timestamp + time_offset_seconds
```

- If `video_start_utc` is given in the GPX upload → `alignment = "absolute"`.
- If omitted → `alignment = "first_point"` (video t=0 is aligned to the first GPX point), which is recorded explicitly in the DB and API.
- GPX parsing accepts `<trk>/<trkseg>/<trkpt>`, `<rte>/<rtept>` or `<wpt>` with timestamps; points lacking timestamps are ignored; duplicates collapsed; coordinates range-checked.
- Matching rules:
  - exact timestamp, or within `max_snap_seconds` (1.0 s) of a sample → `gps_exact` (clamped to start/end);
  - strictly between two samples whose gap ≤ `max_interpolation_gap_seconds` (10.0 s) → linear interpolation in time → `gps_interpolated`;
  - otherwise (outside the track, or inside a long GPS dropout) → `unavailable` with `latitude = longitude = NULL`.
- **No extrapolation, no random or hard-coded coordinates, no stamping one point across a moving video.** A moving GPX track produces distinct per-timestamp coordinates.
- Uploading/replacing a GPX for a video re-syncs all its stored detections immediately. Coordinates are stored as `DOUBLE` to keep sub-metre precision.

### 5.6 Failure handling
| Scenario | Behaviour |
|---|---|
| Missing / unreadable model weights | `/api/health` and `/api/model/info` report `ready=false` with the error; `POST /api/analysis/{id}` → **503**; video stays `uploaded`; UI disables analysis and shows the reason. No fallback model. |
| Invalid container / unsupported extension / corrupt file | Upload → **400/415/422** with a clear message, file not stored / row not created. |
| Stored file corrupted after upload | Analysis ends `failed` with `error_message`, no detections fabricated; can be retried. |
| Inference or database error | Job marked `failed` with the error; partial rows rolled back. |
| Invalid GPX / no timestamped points / out-of-range coords | **400/422** with detail; existing GPS data is untouched. |
| Empty detections | Video completes with `detection_count = 0`; results page and map show truthful empty states. |
| Forced re-analysis | Previous detections/issues/frames are replaced atomically; GPX is re-applied to the new detections. |
| Server restart mid-analysis | On startup, videos left in `queued`/`processing` are marked `failed` ("interrupted") so they can be retried. |

---

## 6. Database schema (MySQL 8)

Tables created by SQLAlchemy (see `database/schema.sql` for exact DDL):

- **users**: `id, full_name, email (unique), password_hash, role, created_at`
- **uploaded_videos**: `id, filename, original_filename, file_path, file_size_bytes, duration, fps, width, height, upload_time, processing_status, processing_progress, processed_frames, total_frames, error_message, owner_id, video_start_utc, gps_time_offset_seconds, gps_alignment, gps_source_filename`
- **detections**: `id, video_id → uploaded_videos, class_name, confidence, bbox_x1, bbox_y1, bbox_x2, bbox_y2, frame_timestamp, frame_index, latitude, longitude, location_status, severity, annotated_frame_path, created_at`
- **issues**: `id, detection_id (unique) → detections, issue_status, department_id → departments, created_at, updated_at`
- **gps_records**: `id, video_id → uploaded_videos, timestamp, latitude, longitude, created_at` (unique `(video_id, timestamp)`)
- **departments**: `id, department_name (unique)` — seeded: Public Works Department, Road Maintenance Authority, Traffic Engineering Cell, Municipal Drainage Department

Statuses: video `uploaded | queued | processing | completed | failed`; issue `open | assigned | in_progress | resolved`; location `gps_exact | gps_interpolated | unavailable`.

---

## 7. API reference

Base URL `http://127.0.0.1:8000`. All endpoints except health/model info/register/login/departments require `Authorization: Bearer <token>`.

### Auth
| Method | Path | Description |
|---|---|---|
| POST | `/api/auth/register` | Create account (`full_name, email, password, role?`) → 201 |
| POST | `/api/auth/login` | JSON `{email, password}` → `{access_token, token_type, expires_in, user}` |
| GET | `/api/auth/me` | Current user |

### Videos & analysis
| Method | Path | Description |
|---|---|---|
| POST | `/api/videos/upload` | `multipart/form-data` field `file` → 201 video record |
| GET | `/api/videos` | List (`skip, limit, processing_status`), includes detection/GPS counts |
| GET | `/api/videos/{video_id}` | Single video details |
| POST | `/api/analysis/{video_id}?force=false` | Queue background analysis → 202; 409 if busy/completed; 503 if model missing |
| GET | `/api/analysis/{video_id}/status` | Status, progress, frames processed/total, error, detection count |
| GET | `/api/analysis/{video_id}/results` | Ordered detections with issue info |

### Detections, map, dashboard
| Method | Path | Description |
|---|---|---|
| GET | `/api/detections` | Filters: `video_id, class_name, severity, location_status, issue_status, skip, limit` |
| GET | `/api/detections/{detection_id}` | Full detection + issue + source video + annotated frame URL |
| GET | `/api/map/detections` | Only located detections (`latitude/longitude NOT NULL`, located statuses); filters `category, severity, class_name` |
| GET | `/api/map/detections/{detection_id}` | One mapped detection (404 if missing or not geolocated) |
| GET | `/api/map/statistics` | Mapped/unlocated counts, GPS coverage, severity/class/category breakdown, visible bounds |
| GET | `/api/dashboard/stats` | Aggregated stats from MySQL (unsupported categories = `null`) |

Detection JSON keeps both the existing names and the map field names: `id, video_id, detection_class/class_name, confidence, severity, frame_number/frame_index, video_timestamp/frame_timestamp, gps_timestamp, latitude, longitude, video_name/video_source, created_at`. `gps_timestamp` is the UTC target time (`video_start_utc + video_timestamp + time_offset_seconds`) matched against the GPX track and is `null` for unlocated detections.

### Issues & departments
| Method | Path | Description |
|---|---|---|
| GET | `/api/issues` | Filters: `issue_status, department_id, severity, skip, limit` |
| GET | `/api/issues/{issue_id}` | Single issue with embedded detection |
| PUT | `/api/issues/{issue_id}/status` | `{issue_status}` ∈ open/assigned/in_progress/resolved |
| PUT | `/api/issues/{issue_id}/assign` | `{department_id}`; assigning an `open` issue moves it to `assigned` |
| GET | `/api/departments` | Public list of departments |
| POST | `/api/departments` | Create department (validated, unique name) |

### GPS
| Method | Path | Description |
|---|---|---|
| POST | `/api/gps/upload` | `multipart/form-data`: `file` (.gpx), `video_id`, optional `video_start_utc` (ISO-8601), `time_offset_seconds`; replaces track and re-syncs detections |
| GET | `/api/gps/status` | GPS coverage across all videos (optional `?video_id=` for one video): track counts, alignment, located/unlocated detections |
| GET | `/api/gps/{video_id}` | Track summary, alignment metadata, sync counts, records |

### Reports
| Method | Path | Description |
|---|---|---|
| GET | `/api/reports/detections.csv` / `.json` | Filters `video_id, severity, class_name` |
| GET | `/api/reports/issues.csv` / `.json` | Filter `issue_status`; JSON embeds the full detection per issue |

### System
| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | DB + model readiness |
| GET | `/api/model/info` | Model path, ready/error, supported classes, unsupported categories, pipeline settings |

---

## 8. Frontend pages

| Route | Page |
|---|---|
| `/login`, `/register` | Authenticated split-screen auth pages (protected routes redirect unauthenticated users to `/login`) |
| `/` | Dashboard — stat cards, severity/class breakdowns, issue pipeline, unsupported categories, recent detections |
| `/upload` | Upload with drag & drop, preview, validation, progress, video library, status polling, analyze/re-analyse, GPX modal |
| `/results` | Detection results with filters, pagination, per-video view, annotated frame cards and full detail dialog |
| `/map` | Leaflet map with OSM tiles, severity-coloured markers, local filters, visible count/bounds, popup metadata + frame viewer, attach-GPX dialog, and interactive empty state |
| `/issues` | Issue management: filter, assign/reassign department, update status, mark resolved, detail dialog |
| `/reports` | Live counts + CSV/JSON downloads with filters |
| `*` | 404 page |

State is handled with React hooks and an `AuthContext` (JWT + user persisted in `localStorage`); API calls live in `src/services/api.js`. Styling is entirely plain CSS in `src/styles/index.css` (responsive down to mobile widths).

---

## 9. Tests

Tests run against a **real MySQL 8 database** (`TEST_DATABASE_URL`, normally `urbaneye_test`); SQLite is never used. The backend test bootstrap points `DATABASE_URL` at `TEST_DATABASE_URL` and `UPLOAD_DIR` at `.test-uploads` before importing the app.

```powershell
cd C:\Users\mukun\OneDrive\Desktop\PROJECT
.\.venv\Scripts\python.exe -m pytest                     # everything
.\.venv\Scripts\python.exe -m pytest ai_module/tests     # AI unit tests
.\.venv\Scripts\python.exe -m pytest backend/tests       # API + integration tests
```

Coverage highlights:
- **AI unit tests** — severity rules, GPX parsing and alignment (exact/snap/interpolation/gap/window/unavailable), frame sampling & timestamps, pipeline with a deterministic fake detector and GPS sync, real weight metadata.
- **Backend unit tests** — Pydantic validation, auth helpers, serializer logic, pipeline integration helpers.
- **API tests** — auth (register/login/me, duplicate email, bad password, weak password, invalid token), upload validation (bad extension, empty file, corrupt video, unauthenticated), videos, detections, map emptiness, dashboard, issues, departments, validation errors, 404s, reports empty cases.
- **Integration test (`test_analysis_integration.py`)** — real trained YOLO on a real 12 s trimmed clip of `sample_videos/pothole_video.mp4`: upload → analyze → poll → results & annotated frame bytes decode to the right resolution → issue auto-creation → GPX upload with absolute start time → per-timestamp moving coordinates → map filters → dashboard numbers → assign/in-progress/resolved → CSV/JSON exports → out-of-window GPX clears coordinates → GPX restore → forced re-analysis replaces rows without duplicates; plus corrupted stored file → failed status, missing model → 503 with recovery, interrupted-job recovery.

**Last executed results in this workspace:**
- `pytest -q` → **67 passed** (AI unit + backend unit/API + real-YOLO integration; 50.6 s on the final re-run, up to ~2 min 20 s under concurrent CPU load).
- A live end-to-end HTTP check against the running backend with `sample_videos/pothole_video.mp4`: register/login → upload → real inference (19 detections in ~37 s) → annotated frames served → truthful empty map → GPX upload (36 points) located 19/19 detections with 15 distinct coordinates following frame timestamps → map/dashboard/issues/reports all verified → issue resolved and reflected in CSV export.
- The production frontend build (`npm run build`) succeeds, and the live UI was exercised in the in-app browser: login, dashboard, results + detail dialog (annotated frame loaded 474×854), Leaflet map (19 markers on OSM tiles, popup populated), issue assign → in-progress → resolved, GPX modal, upload with preview/progress, and UI-triggered analysis of a second clip completing with 2 detections and no coordinates (no GPS attached).
- **Cleanup after verification:** the synthetic verification GPX track and the second verification clip were deleted from `urbaneye_db`, and coordinates on the remaining detections were cleared. The current demo state therefore holds one analysed sample video (`pothole_video.mp4`, 19 detections, 19 issues — 18 open, 1 resolved) and **no GPS records**; the map stays truthfully empty until a real GPX track is uploaded.

---

## 10. Docker Compose

```powershell
docker compose up --build
```

- MySQL 8 on host port **3307** (data volume + `database/schema.sql` init)
- Backend on <http://127.0.0.1:8000>
- Frontend (nginx) on <http://127.0.0.1:5173> proxying `/api` and `/uploads` to the backend

The backend image expects the weights under `ai_module/models/` (mounted read-only). Set a real `SECRET_KEY` and passwords in `.env` before any shared deployment.

---

## 11. Configuration reference (`ai_module/config.yaml`)

- `model`: `path`, `confidence_threshold: 0.25`, `iou_threshold: 0.45`, `imgsz: 640`, `device: cpu`
- `frames`: `frame_interval: 15`, `max_frames: 600`
- `tracking`: `iou_threshold: 0.30`, `max_gap_seconds: 2.5`
- `gps`: `max_interpolation_gap_seconds: 10.0`, `max_snap_seconds: 1.0`
- `classes`: per-class `display_name, category, base_severity, color, description`
- `unsupported_categories`: `waterlogging`, `missing_zebra_crossing`, `road_obstruction`
- `severity`: `levels`, `confidence_boost_threshold: 0.70`, `large_bbox_ratio: 0.03`

Environment variables (`MODEL_PATH`, `CONFIDENCE_THRESHOLD`, `FRAME_INTERVAL`, `MAX_FRAMES`, `YOLO_DEVICE`) override the model/frame settings at backend startup.

---

## 12. Honest limitations & notes

- **Model scope:** the trained weights detect only potholes and three crack types. Waterlogging, missing zebra crossings and road obstructions are *not* detectable by this model and are shown as unsupported rather than faked.
- **Map needs real GPX data:** `sample_gpx/sample_road_track.gpx` is illustrative sample data only and must be explicitly attached to a video. Without a timestamped `.gpx` aligned to the video, every detection stays `unavailable` and the map truthfully shows its empty state. Coordinates come only from uploaded GPX files.
- **CPU inference speed:** on CPU the 27 s sample video takes roughly 35–45 s to analyse (one YOLOv8 pass per sampled frame). Set `YOLO_DEVICE=0` to use a CUDA GPU when available.
- **Timestamp alignment is only as good as the supplied anchor:** GPX samples are matched/interpolated in time; spatial position is never inferred from the frame image itself.
- **Single-process background jobs:** analysis runs as in-process FastAPI background tasks guarded by a lock (one job at a time per server process). For multi-worker production deployments, replace this with a task queue; interrupted jobs are detected and marked failed on startup.
- **Local development secrets:** the checked-out `.env` contains development credentials (local MySQL user/password and a generated JWT secret). Replace them for any real deployment.
- **Model weights & sample videos are excluded from git** by `.gitignore`; keep them in place locally.
