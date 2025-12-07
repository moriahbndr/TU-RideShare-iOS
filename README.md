# TU Ride Share (iOS + Server)
Local-only Towson University ride sharing (rider + sharer) with chat, heartbeats, and simulation tooling.

- Server: Node/Express in `TURideServer` (runs at `http://localhost:3000`).
- iOS: SwiftUI app in `TURideApp` (iOS **18.0+**).
- Server client: PyQt control panel in `TURideServer/tools` for starting/stopping the server and seeding mock data.

We no longer use DuckDNS or remote hosts—everything is localhost.

---

## Repository Layout
- `TURideApp/` – SwiftUI client (MainApp, Map, Models).
- `TURideServer/` – Express server + data.json persistence.
- `TURideServer/tools/` – PyQt control panel (movement sim, user admin, ride and chat testing).
- `TURideServer/server.js` – REST API (users, rides, chat, sessions/heartbeats, events).

---

## Quick Start (iOS)
1) Start the local server: `cd TURideServer && npm install && npm start` (or launch `tools/tur_control_panel.py`).
2) Open `TURideApp/TURideApp.xcodeproj` in Xcode (target iOS 18+).
3) Build/run on device or simulator (network to `http://localhost:3000`).

Environment assumptions:
- Server URL: `http://localhost:3000`
- Heartbeats: POST `/sessions/heartbeat` every 3s while logged in; GET `/sessions/status?userId=` for presence.

---

## iOS App Overview
- **Auth**: TU ID + password; saves credentials locally and auto-retries login on launch. Heartbeat runs while logged in; logout stops it and sends a final heartbeat.
- **Modes**: Rider vs Sharer (driver). Toggle is locked when searching/active ride.
- **Rider flow**:
  - Start ride search (sheet with MKLocalSearch autocomplete).
  - Shows nearby drivers, driver stats, and a single “Start Ride Search” button.
  - Ride accepted popup → Ride status card (swipe/long-press to cancel).
  - Map annotations for you + destination (no route drawing; drivers previously pinned).
- **Sharer flow**:
  - Offer rides button (blue). Polls for waiting rides; accept/decline; mark arrived/finish.
  - Shows assigned rider on map; no rider annotations when idle.
- **Chat**:
  - Tab lists threads; conversation view polls messages every second.
  - Presence indicator (green/gray) from `/sessions/status`.
  - Message states: sending/sent/failed with retry/delete for failed sends; offline retries up to 30s.
  - Message button on ride card opens conversation sheet with driver.
- **Relogin**:
  - If saved credentials fail, shows relogin view with auto-retry + server health indicator.
- **UI bits**:
  - Animated search bar for searching/offering states.
  - Connectivity banner when server health fails.

---

## Server Overview (TURideServer)
- REST API at `http://localhost:3000` (see `TURideServer/README.md` for full table).
- Persistence: `data.json` (auto-saved; reset via control panel “Fresh wipe”).
- Key endpoints:
  - Users: `/users`, `/users/:id/location`, `/login`
  - Rides: `/rides/search`, `/rides/:id/accept|arrived|finish|cancel`, `/rides?active=true`
  - Chat: `/messages?userA=&userB=`
  - Sessions: `/sessions/heartbeat`, `/sessions/status`
  - Events: `/events`, `/events/random`, `/events/import/towson`
  - Admin: `/admin/save`, `/admin/reset`, `/requests` (validations)
- Control panel (PyQt) can:
  - Start/stop server; watch logs.
  - Add/validate users, quick-add mock riders, toggle sharing/verify.
  - Simulate movement/polling, create test rides, force ride state changes.
  - Chat testing (simple/advanced), login pulse simulator, persistence toggles, event seeding.

---

## Running the Server Client (Control Panel)
```bash
cd TURideServer
npm install
python3 -m pip install -r requirements.txt
python3 tools/tur_control_panel.py
```
- Set port (default 3000), Start server, then use tabs for Users, Rides, Messages, Events, Simulation, Logs.
- “Fresh wipe” resets data.json and reseeds Ada/Alan.

---

## Threading/Polling Notes (what bit us, how we fixed it)
- **Symptom:** Messages stuck on “sending”, incoming chats not appearing, and server logs showing only heartbeats because overlapping timers/publishers were fighting each other.
- **Root causes:** Multiple `Timer.publish().autoconnect()` subscriptions per view, detached tasks stacking on each appear, and shared heartbeat/tasks running at the same cadence as chat polling (causing race/overload).
- **Fixes we applied:**
  - Moved to explicit, cancellable background tasks per concern:
    - Heartbeat/presence stays in `UserManager` with its own repeating task (3s cadence, guarded to avoid duplicates).
    - Chat list has its own 1s poll loop for conversation threads.
    - Conversation view has its own 1s loop for messages + presence; send runs on a separate task.
  - On `onAppear`, start the loop; on `onDisappear`, cancel it—no lingering publishers.
  - After a send succeeds, we immediately reload the thread and reconcile pending bubbles; failed sends flip to failed in 5s with retry/delete.
- **Takeaway:** Keep each repeating network concern in its own Task, always cancel on disappear, and avoid stacking multiple `.autoconnect()` timers in SwiftUI views.

## Known Behaviors
- Presence: user considered logged out if last heartbeat > 2 minutes old.
- Chat: failed sends remain local-only and disappear on app relaunch (not persisted).
- Map: currently annotations only (paths removed to stabilize build).
- Messages expire server-side after 7 days.

---

## Future Work
- Reinstate route drawing with throttled MKDirections and caching.
- Structured chat content (location/payment stubs) with custom bubble rendering.
- Driver payouts (Stripe/Adyen) instead of text-based payment stubs.
- Push notifications for ride acceptance/cancel and chat messages.
- Background heartbeat/presence sync tuned for battery.
- Better offline caching for rides/chats and conflict resolution.
- Automated UI tests for ride flows and chat presence.
