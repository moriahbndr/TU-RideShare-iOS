## TURServer

Lightweight Express server + PyQt control panel for TU Ride-Sharing development. The server keeps an in-memory roster of users and validation requests while the desktop client gives the team a single place to start/stop the server, create mock riders, validate accounts, and review logs without touching curl or Postman.

### Quick Start

```bash
# Install Node deps once
npm install

# Install the PyQt control panel deps
python3 -m pip install -r requirements.txt

# Launch the control panel
python3 tools/tur_control_panel.py
```

From the control panel:

1. Set the local port if you need something other than 3000.
2. Click **Start server**. The status label and buttons make it obvious if the Node process is running.
3. Use the action buttons, user table, and validation tools to add/validate/remove accounts, reset the seed data, or push batches of mock Baltimore riders.
4. Switch to the **Logs** tab to watch `/logs` (server logs) or the client-side activity stream. The log tab is scrollable and supports auto-refresh.

The control panel talks exclusively to `http://localhost:<PORT>`, so the server/client combo works the same way for everyone on the team.

All server-side changes (users, validations, chat history, etc.) are persisted automatically to `TURideServer/data.json`, so when you restart `npm start` everything rehydrates from disk. Use **Fresh wipe** to delete that file and reseed a clean slate.
### Adding Users / Mock Data

1. Launch the control panel and make sure **Server: running** is green. If not, click **Start server**.
2. In the **Add User** box, fill in first name, last name, TU Id, password, coordinates, and any optional fields (image URL, verification flags, etc.).
3. Leave “Create validation request” checked if you want the request queue populated automatically.
4. Click **Add User** to create a single rider, or use **Quick Add (Baltimore)** to add 1–50 randomized users with Baltimore coordinates.
5. Manage those users from the table below (select a row, then use “Toggle sharing”, “Set verified”, “Update location”, “Delete selected user”, etc.).

Everything you do via the UI hits the same REST endpoints your mobile/web clients use, so you can immediately try login, validation, or location updates against the newly created accounts.

### Messaging Tab

**Simple chat test (single user):**
- Pick a primary user, click **Load conversations** to see everyone they’ve messaged.
- Click a conversation to open an iMessage-style thread; use the toggle to send as primary/partner and fire a quick reply.

**Advanced chat test (A ↔ B):**
- Choose two users and click **Load conversation** to pull their history.
- Use the direction controls to send either way. Messages auto-expire after 7 days and are cleared on wipe/reset.

### Movement Simulation Tab

1. Open the **Simulation** tab, set an interval (seconds between coordinate pushes), and click **Start simulation**.
2. The control panel continuously generates random Baltimore-friendly coordinates for every user, PATCHes their location, and refreshes `/users` so the table shows simulated vs. server coordinates.
3. The table highlights the lat/lon deltas and the lag (milliseconds) between when a simulated coordinate is sent and when the server reports it back, so you can visualize update latency or throttling.
4. While the simulation is running, destructive UI actions (add/delete users, quick add, fresh wipe) are locked to keep state consistent—click **Stop simulation** to regain those controls. Deleting/wiping users also clears the simulation state.

### Persistence Controls

- The status row under the server/health counters now shows `Persistence: Saved / Pending / Saving…` based on the server’s `/admin/persistence` endpoint.
- Use the **Auto-save** checkbox to toggle whether writes are flushed automatically (default on). When auto-save is disabled, changes accumulate until you click **Save now** (or re-enable auto-save).
- The **Save now** button issues `/admin/save` so you can force a write whenever you’re about to quit or hand off the server.

### Control Panel Highlights

- **Start/stop server** – wraps `npm start` in a subprocess and streams stdout into the client log pane.
- **Auto-refresh** – configure the health/users/validations polling interval, or leave it disabled and mash the buttons manually.
- **User management** – add a single user, toggle verification/sharing, edit a location, delete an entry, or quick-add 1‑50 mock Baltimore riders (random TU IDs + coordinates).
- **Validation tools** – approve/reject pending requests, open ID images, or generate placeholder requests for every unverified rider.
- **Rides** – create waiting rides, auto rides, play routes, force complete/cancel, and inspect ride history (completed/canceled/deleted rides).
- **Events** – bundled Towson event defaults (444+). Refresh/import defaults, create/delete, or add random events.
- **Messaging** – simple (single-user conversations with iMessage-style thread) and advanced (A↔B) chat testing with quick send; auto-refreshes every second.
- **Simulation** – auto-movement for sharers plus ride playback; sharer wander runs on roads unless a ride overrides it.
- **Login heartbeat sim** – start/stop a login pulse for all users and log them out en masse; user table shows logged in/out based on last heartbeat (<2 minutes).
- **Persistence indicator** – watch auto-save status, toggle it on/off, or fire a manual save straight from the UI.
- **Server logs tab** – pulls `/logs` and shows ride history; scroll-friendly layout.

### API Overview

All endpoints live under `http://localhost:<PORT>` (default `3000`). Everything is in memory; restarting the Node process resets state unless you click “Fresh wipe”.

| Method & Path | Body | Description |
| --- | --- | --- |
| `GET /users` | _none_ (supports `?verified=` and `?isSharing=`) | List every user (passwords are omitted). |
| `GET /users/:id` | – | Fetch a single user record. |
| `GET /users/next-id` | – | Small helper for client-side form flows. |
| `GET /users/:id/health` | – | Health summary for one user. |
| `GET /health` | – | Server uptime + user count. |
| `PATCH /users/:id/location` | `{ "latitude": number, "longitude": number }` | Update a user’s stored coordinates. |
| `POST /users` | `{ "tuId": string, "fName": string, "lName": string, "password": string, "isSharing"?: boolean, "verified"?: boolean, "location"?: { ... } }` | Create a user. The control panel can auto-file a validation request at the same time. |
| `POST /users/:id/validate` | `{ "verified": boolean }` | Mark the rider as verified/unverified. |
| `POST /users/:id/toggle-sharing` | – | Flip the `isSharing` flag. |
| `DELETE /users/:id` | – | Remove one user (and any validation request tied to their TU Id). |
| `DELETE /users` | – | Remove every user + validation request. |
| `GET /validations?status=pending` | – | List validation requests (filter by status). |
| `POST /validations/:tuId/decision` | `{ "verified": boolean }` | Approve/reject a validation request; this also updates the linked user. |
| `POST /requests` | `{ "tuId": string, "imageUrl"?: string }` | Create a validation request independent of user creation. |
| `DELETE /requests/:tuId` | – | Remove a single validation request. |
| `DELETE /requests` | – | Clear the entire validation queue. |
| `GET /messages?userA=1&userB=2` | – | Returns every chat message between two users (both directions). |
| `POST /messages` | `{ "senderId": number, "receiverId": number, "message": string }` | Sends a chat message (entries auto-delete after 7 days). |
| `GET /messages/conversations?userId=1` | – | Returns conversation partners + last message for a user (simple chat view). |
| `POST /sessions/heartbeat` | `{ "userId": number, "loggedIn": boolean }` | Records a login heartbeat (used by “Log users in” pulse). |
| `GET /sessions/status` | _none_ | Returns heartbeat status for all users (or `?userId=`). Logged out if last heartbeat > 2 minutes ago. |
| `GET /rides` (+ `?active=true`) | – | List rides (filter active). |
| `GET /rides/history` | – | Completed/canceled/deleted rides. |
| `POST /rides/search` | `{ riderId, pickup, destination, price, forceSearch? }` | Create/search ride; `forceSearch=true` keeps it in `searching`. |
| `POST /rides/:id/accept` / `pickup` / `arrived` / `finish` / `cancel` | – | Ride state transitions; `finish` enforces rider/sharer within 200m. |
| `DELETE /rides` | – | Delete all rides and history. |
| `GET /events` (+ `?start=&end=`) | – | List events (filters by date range). |
| `POST /events` | `{ name, description?, host?, location?, latitude?, longitude?, start?, end? }` | Create event. |
| `POST /events/random` | – | Create a random Towson event. |
| `POST /events/import/towson` / `POST /events/restore-defaults` | – | Reload bundled Towson defaults (444+). |
| `DELETE /events/:id` / `DELETE /events` | – | Delete one or all events. |
| `GET /admin/persistence` | – | Returns `{ autosave, pending, saving }` so the control panel can show status. |
| `POST /admin/persistence` | `{ "autosave": boolean }` | Turns auto-save on/off. |
| `POST /admin/save` | – | Forces an immediate disk write (same result as the **Save now** button). |
| `POST /admin/reset` | – | Reset to the built-in Ada + Alan seed data. |
| `POST /login` | `{ "tuId": string, "password": string }` | Verify credentials; useful for the mobile login flow. |
| `GET /logs?limit=200` | – | Returns the most recent server log entries (timestamp + message). This powers the control panel’s log viewer. |

> ⚠️ The server stores everything in memory (maps + arrays). Don’t expect persistence across restarts, and remember that chat messages automatically disappear seven days after they’re created.

### Example Curl Session

```bash
# Start a dev server (if you are not using the UI)
PORT=3000 npm start

# Create a rider
curl -X POST http://localhost:3000/users \
  -H "Content-Type: application/json" \
  -d '{"tuId":"1234567","fName":"Jordan","lName":"Miles","password":"secret","verified":false,"isSharing":true,"location":{"latitude":39.3,"longitude":-76.6}}'

# Queue a validation request for that rider
curl -X POST http://localhost:3000/requests \
  -H "Content-Type: application/json" \
  -d '{"tuId":"1234567"}'

# Approve the request
curl -X POST http://localhost:3000/validations/1234567/decision \
  -H "Content-Type: application/json" \
  -d '{"verified":true}'

# Tail the in-memory log buffer
curl http://localhost:3000/logs
```

### Troubleshooting

- **PyQt missing** – install the requirements: `python3 -m pip install -r requirements.txt`.
- **Port already in use** – pick a new port in the control panel before clicking **Start server**.
- **No log output** – make sure the Node server is running; `/logs` only contains entries generated by the running process.
- **State stuck** – use the “Fresh wipe” button to reset to the Ada/Alan seed or restart the Node server to clear everything.
- **Reset persistence** – **Fresh wipe** removes and recreates `TURideServer/data.json`. You can also delete it manually if needed.
