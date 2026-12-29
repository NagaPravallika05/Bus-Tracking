# CampusTransit — Database Content Snapshot

Current contents of the local database (`db.sqlite3`) as of **2026-12-29** for the **Tadepalligudem, West Godavari, Andhra Pradesh** College Bus Smart Seat Management & Live Tracking System.

*(No passwords or secret keys are stored in plaintext.)*

---

## 1. Table Record Counts

| App / Model | Records |
| --- | ---: |
| `accounts.User` | 24 |
| `accounts.StudentProfile` | 17 |
| `accounts.DriverProfile` | 6 |
| `accounts.DepartmentHeadProfile` | 1 |
| `accounts.TransportPayment` | 17 |
| `routes.BusStop` | 14 *(11 verified active + 3 unverified inactive)* |
| `routes.Route` | 4 |
| `routes.RouteStop` | 16 |
| `routes.TransportFee` | 10 |
| `routes.TransitConfig` | 1 |
| `buses.Bus` | 8 |
| `buses.Seat` | 320 |
| `seats.SeatOccupancy` | 8 |
| `seats.SeatReservation` | 28 |
| `seats.BookingHistory` | 54 |
| `trips.Trip` | 11 |
| `trips.StudentJourney` | 4 |
| `tracking.BusLocation` | 5 *(all marked `is_simulated=True` DEMO)* |

---

## 2. Database Relationships Overview

- **`User` (1) → (1) `StudentProfile` / `DriverProfile` / `DepartmentHeadProfile`**
- **`StudentProfile` (1) → (N) `TransportPayment`** — `transport_student_id` & `is_transport_active=True` are issued only after payment status is `PAID_VERIFIED`.
- **`BusStop` / `Route` (1) → (N) `TransportFee`** — configurable per academic year (`2026-27`).
- **`Route` (1) → (N) `RouteStop` → `BusStop`** — supports shared stops across routes.
- **`Bus` (1–60) → (1) `DriverProfile` (nullable), (N:1) `Route`, (1) `SeatOccupancy`, (N) `Seat`**
- **`Trip` → `Bus`, `Route`, `DriverProfile`, `journey_date`**
- **`SeatReservation` → `StudentProfile`, `Bus`, `Route`, `Trip`, `Seat`, `pickup_stop`, `destination_stop`** (unique active seat per bus/date)
- **`BusLocation` → `Bus`, `Trip`** (tagged `source` & `is_simulated`)

---

## 3. Bus Stops (OpenStreetMap Nominatim Verified)

### Active Verified Stops (`is_verified=True`, `is_active=True`)

| Code | Name | Village / Town | Latitude | Longitude |
| --- | --- | --- | ---: | ---: |
| `BADAMPUDI` | Badampudi | Badampudi | 16.828330 | 81.474102 |
| `KOMMUGUDEM` | Kommugudem | Kommugudem | 16.916170 | 81.530216 |
| `PADALA` | Padala | Padala | 16.803397 | 81.502368 |
| `PATTEMPALEM` | Pattempalem | Pattempalem | 16.930455 | 81.534360 |
| `PEDATADEPALLI` | Pedatadepalli | Pedatadepalli | 16.844188 | 81.495394 |
| `PENTAPADU` | Pentapadu Agraharam | Pentapadu | 16.785383 | 81.526069 |
| `TPG-APSRTC` | Tadepalligudem APSRTC Bus Station | Tadepalligudem | 16.818692 | 81.523537 |
| `TPG-CAMPUS` | College Campus (Tadepalligudem) | Tadepalligudem | 16.814500 | 81.526900 |
| `TPG-CANAL` | Tadepalligudem Canal Bus Stop | Tadepalligudem | 16.807281 | 81.532108 |
| `TPG-RLY` | Tadepalligudem Railway Station | Tadepalligudem | 16.810244 | 81.526592 |
| `VRGUDEM` | Venkata Ramannagudem | Venkata Ramannagudem | 16.877530 | 81.470187 |

### Unverified Candidate Locations (`is_verified=False`, `is_active=False` — Not Used on Routes)

| Code | Name | Area |
| --- | --- | --- |
| `SKD-STATUE` | Sri Krishna Devarayulu Statue area | Tadepalligudem |
| `SVR-CIRCLE` | S. V. Ranga Rao Statue Circle | Tadepalligudem |
| `VEERAMPALEM` | Veerampalem | West Godavari |

---

## 4. Routes & Ordered Stops

| Route Code | Default Fee (INR) | Ordered Stop Sequence |
| --- | ---: | --- |
| `R-NORTH` | 18,500.00 | Pattempalem → Kommugudem → APSRTC Bus Stn → College Campus |
| `R-WEST` | 16,500.00 | VR Gudem → Pedatadepalli → APSRTC Bus Stn → College Campus |
| `R-SOUTH` | 12,000.00 | Pentapadu → Canal Bus Stop → Railway Station → College Campus |
| `R-SW` | 15,000.00 | Badampudi → Padala → Railway Station → College Campus |

---

## 5. Location-Based Transport Fees (`2026-27`, Test Data Only)

| Pickup Stop | Route | Fee (INR) |
| --- | --- | ---: |
| Tadepalligudem Railway Station | `R-SOUTH` | 8,500.00 |
| Tadepalligudem APSRTC Bus Station | `R-NORTH` | 9,000.00 |
| Tadepalligudem Canal Bus Stop | `R-SOUTH` | 9,500.00 |
| Pentapadu Agraharam | `R-SOUTH` | 12,000.00 |
| Padala | `R-SW` | 12,500.00 |
| Pedatadepalli | `R-WEST` | 13,500.00 |
| Badampudi | `R-SW` | 15,000.00 |
| Venkata Ramannagudem | `R-WEST` | 16,500.00 |
| Kommugudem | `R-NORTH` | 17,500.00 |
| Pattempalem | `R-NORTH` | 18,500.00 |

---

## 6. Fleet Buses & Seat Availability

| Bus | Registration | Capacity | Occupied | Reserved | Available | Status | Driver | Route |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| Bus 1 | `AP-37-T-1001` | 40 | 8 | 12 | 20 | `ON_TIME` | `DRV-T01` | `R-NORTH` |
| Bus 2 | `AP-37-T-1002` | 35 | 5 | 30 | 0 | `FULL` | `DRV-T02` | `R-WEST` |
| Bus 3 | `AP-37-T-1003` | 45 | 15 | 10 | 20 | `ARRIVING` | `DRV-T03` | `R-SOUTH` |
| Bus 4 | `AP-37-T-1004` | 50 | 0 | 8 | 42 | `ON_TIME` | `DRV-T04` | `R-SW` |
| Bus 5 | `AP-37-T-1005` | 30 | 10 | 12 | 8 | `DELAYED` (10m) | `DRV-T05` | `R-NORTH` |
| Bus 6 | `AP-37-T-1006` | 40 | 0 | 0 | 40 | `OFFLINE` (unbookable) | *None* | `R-SOUTH` |
| Bus 7 | `AP-37-T-1007` | 35 | 0 | 0 | 35 | `MAINTENANCE` (unbookable) | *None* | `R-WEST` |
| Bus 8 | `AP-37-T-1008` | 45 | 0 | 0 | 45 | `ON_TIME` | *None* | `R-SW` |

---

## 7. Head of Bus Department & Drivers

### Head of Bus Department
- **Employee ID:** `HOD-TEST-001` | **Email:** `hod.test@test.campustransit.local` | **Test Password:** `HodTest@2026`

### Drivers *(all synthetic accounts use password `DriverTest@2026`)*

| Driver ID | Name | Mobile (Login) | Licence Ref | Assigned Bus | Active |
| --- | --- | --- | --- | --- | --- |
| `DRV-T01` | Ramesh Babu | `9000000101` | `AP37-TEST-2019-001` | Bus 1 | Yes |
| `DRV-T02` | Suresh Naidu | `9000000102` | `AP37-TEST-2020-002` | Bus 2 | Yes |
| `DRV-T03` | Venkatesh Rao | `9000000103` | `AP37-TEST-2018-003` | Bus 3 | Yes |
| `DRV-T04` | Mahesh Varma | `9000000104` | `AP37-TEST-2021-004` | Bus 4 | Yes |
| `DRV-T05` | Prasad Reddy | `9000000105` | `AP37-TEST-2017-005` | Bus 5 | Yes |
| `DRV-T06` | Kiran Kumar | `9000000106` | `AP37-TEST-2022-006` | *None* | No |

---

## 8. Students (17 Total: 13 Active / 4 Inactive)

*(Seeded test accounts `@test.campustransit.local` use password `StudentTest@2026`. Locally registered accounts keep their own passwords.)*

| Roll No | Name | Email | Dept / Year | Pickup Stop | Status | Transport ID |
| --- | --- | --- | --- | --- | --- | --- |
| `24B01A0501` | Ananya Test | `ananya.t01@test.campustransit.local` | CSE Y2 | Pattempalem | `ACTIVE` | `TRN-2026-001` |
| `24B01A0502` | Karthik Test | `karthik.t02@test.campustransit.local` | ECE Y3 | Kommugudem | `ACTIVE` | `TRN-2026-002` |
| `24B01A0503` | Divya Test | `divya.t03@test.campustransit.local` | IT Y1 | APSRTC Bus Stn | `ACTIVE` | `TRN-2026-003` |
| `24B01A0504` | Sai Test | `sai.t04@test.campustransit.local` | MECH Y4 | VR Gudem | `ACTIVE` | `TRN-2026-004` |
| `24B01A0505` | Lakshmi Test | `lakshmi.t05@test.campustransit.local` | CSE Y2 | Pedatadepalli | `ACTIVE` | `TRN-2026-005` |
| `24B01A0506` | Rohan Test | `rohan.t06@test.campustransit.local` | EEE Y3 | Pentapadu | `ACTIVE` | `TRN-2026-006` |
| `24B01A0507` | Sneha Test | `sneha.t07@test.campustransit.local` | CSE Y1 | Canal Bus Stop | `ACTIVE` | `TRN-2026-007` |
| `24B01A0508` | Arjun Test | `arjun.t08@test.campustransit.local` | CIVIL Y4 | Badampudi | `ACTIVE` | `TRN-2026-008` |
| `24B01A0509` | Kavya Test | `kavya.t09@test.campustransit.local` | ECE Y2 | Padala | `ACTIVE` | `TRN-2026-009` |
| `24B01A0510` | Nikhil Test | `nikhil.t10@test.campustransit.local` | IT Y3 | Railway Station | `ACTIVE` | `TRN-2026-010` |
| `24B01A0511` | Bhavana Test | `bhavana.t11@test.campustransit.local` | CSE Y1 | Pattempalem | `PENDING_PAYMENT` | — |
| `24B01A0512` | Harsha Test | `harsha.t12@test.campustransit.local` | ECE Y2 | VR Gudem | `PENDING_PAYMENT` | — |
| `24B01A0513` | Meghana Test | `meghana.t13@test.campustransit.local` | IT Y2 | Pentapadu | `ACTIVE` | `TRN-2026-012` |
| `24B01A0514` | Pranav Test | `pranav.t14@test.campustransit.local` | MECH Y3 | Badampudi | `ACTIVE` | `TRN-2026-013` |
| `24B01A0515` | Swathi Test | `swathi.t15@test.campustransit.local` | EEE Y1 | Pedatadepalli | `REJECTED` | — |
| `24B01A0516` | Tarun Test | `tarun.t16@test.campustransit.local` | CIVIL Y2 | Padala | `FAILED` | — |
| `77` | vyshnavi n | `vyshnavi@gmail.com` | Computer Science Y2 | Badampudi | `ACTIVE` | `TRN-2026-011` |

---

## 9. Trips (11)

| ID | Date | Bus | Route | Time | Status | Driver | Mode |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| #19 | 2026-12-28 | Bus 1 | `R-NORTH` | 07:30–08:15 | `COMPLETED` | `DRV-T01` | DEMO |
| #20 | 2026-12-28 | Bus 3 | `R-SOUTH` | 07:50–08:25 | `COMPLETED` | `DRV-T03` | DEMO |
| #12 | 2026-12-29 | Bus 1 | `R-NORTH` | 07:30–08:15 | `ACTIVE` | `DRV-T01` | DEMO |
| #13 | 2026-12-29 | Bus 2 | `R-WEST` | 07:35–08:20 | `ACTIVE` | `DRV-T02` | DEMO |
| #18 | 2026-12-29 | Bus 7 | `R-WEST` | 07:45–08:30 | `CANCELLED` | *None* | Live |
| #14 | 2026-12-29 | Bus 3 | `R-SOUTH` | 07:50–08:25 | `BOARDING` | `DRV-T03` | DEMO |
| #15 | 2026-12-29 | Bus 4 | `R-SW` | 08:15–08:50 | `SCHEDULED` | `DRV-T04` | DEMO |
| #16 | 2026-12-29 | Bus 5 | `R-NORTH` | 13:30–14:15 | `DELAYED` | `DRV-T05` | DEMO |
| #17 | 2026-12-29 | Bus 8 | `R-SW` | 17:15–17:55 | `SCHEDULED` | *None* | Live |
| #21 | 2026-12-30 | Bus 1 | `R-NORTH` | 07:30–08:15 | `SCHEDULED` | `DRV-T01` | Live |
| #22 | 2026-12-30 | Bus 2 | `R-WEST` | 07:35–08:20 | `SCHEDULED` | `DRV-T02` | Live |

---

## 10. Seat Reservations Summary (28 Total)

| Status | Count |
| --- | ---: |
| `CONFIRMED` | 20 |
| `PENDING` | 2 |
| `CANCELLED` *(seat released)* | 3 |
| `COMPLETED` *(yesterday)* | 3 |

---

## 11. Commands to Regenerate / Reset Test Data

```powershell
# Re-seed idempotently (no duplicates)
.\.venv\Scripts\python.exe manage.py seed_transport_test_data

# Clear ONLY synthetic test records and re-seed fresh
.\.venv\Scripts\python.exe manage.py seed_transport_test_data --reset
```
