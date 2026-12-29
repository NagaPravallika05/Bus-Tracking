# College Bus — Smart Seat Management & Live Tracking System (CampusTransit)

A full-stack **Django + DRF + Channels + Leaflet.js** college bus management web application built for **Tadepalligudem, West Godavari, Andhra Pradesh**.

- **Detailed Database Snapshot:** See [DATABASE_CONTENT.md](DATABASE_CONTENT.md) for every table count, stop, route, fee, bus, driver, student, trip, and reservation currently in the database.

---

## Key Features

### 1. Three User Roles (Password Login — No OTP)
- **Student** — Register online, sign in with **College Email or Student ID + Password**. View matching buses, compare seats/distance/ETA, reserve/cancel seats, track buses live, view My Bookings & profile.
  - Seat reservation requires a **Paid & Verified** transport account (`is_transport_active=True` and assigned `transport_student_id`).
- **Driver** — Mobile-first console (`/driver/`). Sign in with **10-digit Mobile Number + Password** (accounts created only by the Head of Bus Department). Start/Pause/Resume/End trips, share real device GPS (or clearly labelled DEMO simulation), update occupied/reserved seats.
- **Head of Bus Department** — Admin portal (`/admin-panel/`). Sign in with **Admin Email + Password**. Manage students, drivers, buses (`Bus 1`–`Bus 60`), routes, stops, schedules, bookings, reports, live fleet map, and campus settings.

### 2. Core Modules
- **Bus Numbering (`1–60`) & Seat Math:** `Available = Total - Occupied - Reserved` enforced by DB `CheckConstraint`s and atomic `select_for_update()` transactions.
- **Dynamic Routes & Real Geography:** Tadepalligudem & surrounding village/town stops verified via OpenStreetMap Nominatim, with shared stops across routes and OSRM road geometry.
- **Live GPS Tracking & WebSockets:** Leaflet.js + Esri World Topo Map tiles (keyless), Django Channels WebSocket updates, explicit Real GPS vs. DEMO Simulation isolation, freshness badges (`Live` / `Stale` / `Offline`).
- **Distance & ETA Comparison:** Compares all matching buses by fastest ETA, most available seats, or nearest distance with road-distance/straight-line transparency.
- **Location-Based Transport Fees & Payment Verification:** Configurable `TransportFee` per pickup stop/academic year and `TransportPayment` verification workflow (`PENDING`, `PAYMENT_SUBMITTED`, `VERIFICATION_PENDING`, `PAID_VERIFIED`, `REJECTED`, `FAILED`).

---

## Tech Stack

- **Backend:** Python 3.12, Django 6.x, Django REST Framework, Django Channels + Daphne (ASGI)
- **Database:** PostgreSQL (`psycopg[binary]`) for production; SQLite (`USE_SQLITE=1`) for local development
- **Real-Time:** WebSockets (`InMemoryChannelLayer` locally, `RedisChannelLayer` with `REDIS_URL`)
- **Maps & Routing:** Leaflet.js, Esri World Topo Map, OpenStreetMap Nominatim, OSRM
- **Frontend:** HTML5, CSS3, JavaScript (Google Stitch CampusTransit design system)

---

## Quick Start (Windows PowerShell)

```powershell
# 1. Activate virtual environment
.\.venv\Scripts\Activate.ps1

# 2. Configure .env (copy .env.example to .env if needed)
#    For quick local testing: USE_SQLITE=1
#    For PostgreSQL: USE_SQLITE=0 + DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT

# 3. Apply database migrations
python manage.py migrate

# 4. Load Tadepalligudem synthetic test dataset (either option works)
python manage.py seed_transport_test_data
# Or load directly from the committed JSON fixture:
python manage.py loaddata demo_data/transport_demo_data.json

# 5. Start the server (HTTP + WebSockets)
python manage.py runserver 127.0.0.1:8001
```

Open **http://127.0.0.1:8001/login/** in your browser.

### Useful Commands

```powershell
# Reset ONLY synthetic test records and re-seed fresh
python manage.py seed_transport_test_data --reset

# Create or update a Head of Bus Department account securely
python manage.py setup_department_head --email admin@college.edu

# Run automated tests
python manage.py test dashboard
```

---

## Project Structure

| App / File | Purpose |
| --- | --- |
| `accounts/` | Custom `User` (`STUDENT`/`DRIVER`/`ADMIN`), `StudentProfile`, `DriverProfile`, `DepartmentHeadProfile`, `TransportPayment`, role auth & APIs |
| `routes/` | `BusStop`, `Route`, ordered `RouteStop`, `TransportFee`, `TransitConfig` |
| `buses/` | `Bus` (`1–60`), individual `Seat` floor-plan records, comparison API |
| `seats/` | `SeatOccupancy`, `SeatReservation`, `BookingHistory`, atomic booking/cancel services + WebSocket broadcast |
| `trips/` | `Trip` lifecycle (`SCHEDULED`, `BOARDING`, `ACTIVE`, `PAUSED`, `DELAYED`, `COMPLETED`, `CANCELLED`), `StudentJourney` |
| `tracking/` | `BusLocation` (Real vs. DEMO GPS), distance/ETA services, Django Channels consumers |
| `dashboard/` | Student, Driver & Head of Bus Department HTML views, templates & automated tests |
| `DATABASE_CONTENT.md` | Current database snapshot (counts, stops, fees, buses, drivers, students, trips, reservations) |

---

## Test Accounts (`http://127.0.0.1:8001/login/`)

| Role | Login Tab | Identifier | Password | Dashboard |
| --- | --- | --- | --- | --- |
| **Head of Bus Dept** | Dept Head | `hod.test@test.campustransit.local` | `HodTest@2026` | `/admin-panel/` |
| **Driver (Bus 1)** | Driver | `9000000101` | `DriverTest@2026` | `/driver/` |
| **Active Student** | Student | `ananya.t01@test.campustransit.local` *(or `24B01A0501`)* | `StudentTest@2026` | `/` |
| **Unpaid Student** | Student | `bhavana.t11@test.campustransit.local` *(or `24B01A0511`)* | `StudentTest@2026` | `/` *(booking blocked)* |

Full list of all drivers and students is in [DATABASE_CONTENT.md](DATABASE_CONTENT.md).

---

## Key Pages & APIs

- **Web Pages:** `/login/`, `/register/`, `/password-reset/`, `/`, `/buses/`, `/seats/`, `/bookings/`, `/tracking/`, `/profile/`, `/driver/`, `/admin-panel/`, `/django-admin/`
- **APIs:**
  - `POST /api/accounts/login/`, `POST /api/accounts/logout/`, `GET /api/accounts/me/`
  - `GET /api/routes/`, `GET /api/routes/stops/`, `GET /api/routes/geocode/?q=...`
  - `GET /api/buses/`, `GET /api/buses/compare/?pickup=<id>&destination=<id>&sort=eta|seats|distance`
  - `GET/POST/PATCH /api/seats/bus/<id>/`, `POST /api/seats/bus/<id>/reserve/`, `GET /api/seats/reservations/`
  - `POST /api/trips/start/`, `POST /api/trips/<id>/pause/`, `POST /api/trips/<id>/resume/`, `POST /api/trips/<id>/end/`
  - `GET /api/tracking/live/`, `POST /api/tracking/update/`, `GET /api/tracking/history/<trip_id>/`
- **WebSockets:** `ws://<host>/ws/tracking/`, `ws://<host>/ws/tracking/bus/<id>/`, `ws://<host>/ws/tracking/route/<id>/`

---

## Deployment Notes

Deployment config files ([render.yaml](render.yaml), [Procfile](Procfile), [build.sh](build.sh)) are ready for Render with PostgreSQL. Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DATABASE_URL`, and `ALLOWED_HOSTS` in your hosting environment. Never commit `.env` or `db.sqlite3`.
