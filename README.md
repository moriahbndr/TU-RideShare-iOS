# TU Ride Share (iOS + Server)
Local-first Towson University ride sharing with rider/sharer modes, chat, heartbeats, ride history, and a PyQt control panel for sim/testing.

Originally developed as a collaborative group project at Towson University from September 2025 - December 2025. This repository is an independent mirror of the original repository, where I was a collaborator, preserving the original commit history, branches, and contributor attribution.

| Component | Tech |
| --- | --- |
| SwiftUI iOS client | `TURideApp/TURideApp` (iOS 18+, modern SwiftUI + MapKit) |
| Node/Express server | `TURideServer/server.js` (REST API + `data.json` persistence) |
| Control panel | `TURideServer/tools/tur_control_panel.py` (PyQt GUI for users/rides/chat/simulations) |

Everything runs against `http://localhost:3000`.

---

## Repository layout
- `TURideApp/` – SwiftUI app with MainApp, Map views, ride/chat managers, account history, and shared models.
- `TURideServer/` – Express REST API plus persistent `data.json` storage and the `rideHistory` archive.
- `TURideServer/tools/` – PyQt control panel for spins, user/rides management, and simulation auxiliaries.

---

## Quick start
1. From `TURideServer`: `npm install && npm start` (or `python3 tools/tur_control_panel.py`).
2. Open `TURideApp/TURideApp.xcodeproj` in Xcode 18+, build, and run (simulator/device keep `http://localhost:3000`).
3. Use the control panel to seed users/rides, inspect logs, and watch persistence state.

Heartbeats are emitted every 3 seconds (`/sessions/heartbeat`), and presence is polled from `/sessions/status?userId=`.

---

## Latest highlights
- **Ride history**: “View Account Details” now shows “Your Previous Rides”, fetches `/rides/history`, shows a `ProgressView`, errors, and renders padded ride cards with pickup/destination/time labels.
- **Driver cues**: Mapdriver annotations pulse with distance labels, and the destination pin now says “Pickup spot” when a ride is waiting.
- **Server ordering**: `/rides/history` is registered before `/rides/:id`, so the literal `history` path is served by the archive instead of being treated as an ID.
- **RideStatusCard preview**: The card provides a dedicated preview with a toggle to expose the cancel overlay because long-pressing doesn’t work reliably in Canvas.

---

## iOS architecture quick notes
- **State managers**: `UserManager` (auth/heartbeats), `RideManager` (search/current ride/history cache), `ChatManager` (threads/messages + optimistic send), `AppState`, `LocationManager`, `OfficialEventManager` for events.
- **Key views**: `MainView` (tabs + share mode toggle), rider/sharer home screens, chat tab with polling, account tab with ride history, events tab for Towson events, login/relogin flows.
- **Navigation**: `NavigationStack` with deep links (chat, history, ride card actions).
- **Map behavior**: Rider mode shows nearby sharers, driver mode highlights the matched rider with animated annotation, and the destination pin’s label adapts (pickup vs. drop-off).

---

## Server overview
- **Routes**: Express API with endpoints for users, validations, rides, history, chat, sessions, events, logs, and admin persistence.
- `GET /rides/history` returns completed/canceled/deleted rides (this now routes before `/rides/:id`).
- Control panel (PyQt) can start/stop the Node server, manage users, generate simulations, and watch log/persistence streams.
- Persistence: `data.json` + `rideHistory` arrays are auto-saved; “Fresh wipe” resets everything.

See `TURideServer/README.md` for a full API table, control-panel walkthrough, and troubleshooting tips.

---

## Additional ops notes
- Each repeating concern (heartbeats, chat threads, conversations) runs in its own cancellable Task rather than stacking `.autoconnect()` publishers.
- Chat sends are optimistic—after 5 seconds, they mark themselves failed and offer retry/delete.
- Drivers cannot switch to rider mode while a ride or search is active.
- Account details screen eagerly loads ride history so the progress indicator, errors, and empty states behave consistently.

---

## Next steps to verify
1. Open **View Account Details** in the app, wait for the ride history cards to load, and confirm the loading indicator/error state if the server is offline.
2. Accept a ride as a driver and observe the animated rider annotation + pickup pin label on the map.
3. Complete/cancel a ride, then hit the control panel’s log/history view and confirm `/rides/history` shows the archive entry.
