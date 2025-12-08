# TU Ride Share (iOS + Server)
Local-only Towson University ride sharing (rider + sharer) with chat, heartbeats, and simulation tooling.

- Server: Node/Express in `TURideServer` (runs at `http://localhost:3000`).
- iOS: SwiftUI app in `TURideApp` (iOS **18.0+**).
- Server client: PyQt control panel in `TURideServer/tools` for starting/stopping the server and seeding mock data.

We no longer use DuckDNS or remote hosts—everything is localhost.

---
IMPORTANT NOTE!!! as stated in quickstart, you can cd into TURideServer , npm install and npm start (our package.json should point to it)
if that doesnt work you will need to just 'node server.js'
I implemented approval via just curling an endpoint and setting the approval value to either true or false. You can check all pending
registrations at http://localhost:3000/registrations?status=pending
To approve or deny an account, you will curl it using this as an example:
curl -X POST 'http://localhost:3000/registrations/TU-ID/decision' \
    -H 'Content-Type: application/json' \
    -d '{"approved": true}'
Replace TU-ID with the tuid of the account trying to gain access, and to deny it of course just change "approved": false

I had trouble storing the image in the json so its stored as a base64, to view the image you can just go to the endpoint of
http://localhost:3000/registrations/TU-ID/photo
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

## iOS Architecture (SwiftUI)
- **State managers**
  - `UserManager`: auth, saved credentials, server health, heartbeats (`/sessions/heartbeat`), presence (`/sessions/status`), users cache, mode locks.
  - `RideManager`: ride search/accept/arrived/finish/cancel; current ride tracking.
  - `ChatManager`: threads list, message fetch/send, optimistic send states.
  - `AppState`: app-wide flags (UI locks, banners).
  - `LocationManager`: user location + heading updates.
  - `OfficialEventManager`: fetches today’s official Towson events (`/events?start=&end=`) and keeps the Events tab up to date.
- **Key views**
  - `MainView`: tabs (Home, Events, Chat, Account); rider/sharer mode toggle.
  - Rider home: stats (nearby sharers, avg wait, avg price), “Start Ride Search”, map with you + destination annotations, ride accepted popup → ride status card with cancel + message.
  - Sharer home: “Offer rides” button, accepts first waiting request, ride controls (arrived/finish), map shows assigned rider only when active.
  - Chat tab: thread list (auto-refresh), conversation view (1s polling, presence indicator).
  - Login + relogin screens: saved-credential retry with server health banner.
  - Event tab: featured/custom events + “Official Towson Events Today”, the latter fetched via the new manager and decorated with “Get a ride” buttons that reuse the rider search flow.
- **Navigation**: NavigationStack; conversation can be opened from chat tab or ride card (pushes a stack without leaving Home).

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

## Core Flows (iOS ↔ Server)
- **Login / relogin**
  - POST `/login` with TU ID/password. On success, save credentials and start heartbeat task (3s cadence). On logout, cancel heartbeat and optionally send heartbeat loggedIn:false.
  - On app launch, try saved credentials → if fail, show relogin screen with auto-retry + health indicator.
  - Presence: GET `/sessions/status?userId=`; user is “online” if last heartbeat < 2 minutes.
- **Rider**
  - Start search: sheet with MKLocalSearch autocomplete; choose destination + passengers → POST `/rides/search` (price forced to “free” for now).
  - While searching: loading bar + cancel button (DELETE `/rides/:id/cancel`).
  - Accepted: popup then ride status card showing driver name, ETA, ride id, cancel (DELETE `/rides/:id/cancel`). Mode toggle locked.
  - Active map: annotations for you + assigned driver + destination; “fit all” zoom is user-controlled (no forced re-zoom).
- **Sharer**
  - Offer rides: starts polling waiting rides (`/rides?active=true` filtering waiting). On first waiting ride, show rider pin + ride request card with Accept/Decline.
  - Accept: POST `/rides/:id/accept`; then controls for Arrived (`/rides/:id/arrived`) and Finish (`/rides/:id/finish`).
  - No rider annotations when idle.
- **Chat**
  - Threads: list comes from fetching peers’ conversations (poll every second in chat tab).
  - Conversation: GET `/messages?userA&userB` every second; POST `/messages` on send.
  - Message states: sending → sent after server echo → failed after 5s timeout with retry/delete.
  - Presence badge uses `/sessions/status` for peer.
- **Heartbeats**
  - Runs only when logged in; guarded to avoid duplicate tasks; fires every 3s. Presence updates reuse the same session status endpoint (conversation and chat list poll presence separately).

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
- Dev mode hooks in-app mirroring control-panel simulations (spawn waiting rider/sharer).
- Server-side auth hardening + real persistence (DB) and JWT/session tokens.

---

## Troubleshooting Checklist
- **No messages appearing / “sending” forever:** Confirm `/messages` requests hit the server; ensure conversation view is visible (poll running) and heartbeat task isn’t duplicated. Check ATS/localhost reachability.
- **Presence always gray:** Verify heartbeats are firing (server log `/sessions/heartbeat`); ensure `/sessions/status?userId=` responses are parsed and the polling task is running.
- **Ride search stuck:** Make sure `/rides/search` is called with destination and price “free”; cancel via `/rides/:id/cancel`.
- **Cannot switch modes:** If in searching/active ride, mode toggle is intentionally locked; cancel ride to unlock.
- **Server health banner shows:** Start the local server on port 3000 or adjust the base URL in managers.
