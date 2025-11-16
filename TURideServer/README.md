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

The control panel talks exclusively to `http://127.0.0.1:<PORT>`, so the server/client combo works the same way for everyone on the team.

### Adding Users / Mock Data

1. Launch the control panel and make sure **Server: running** is green. If not, click **Start server**.
2. In the **Add User** box, fill in first name, last name, TU Id, password, coordinates, and any optional fields (image URL, verification flags, etc.).
3. Leave “Create validation request” checked if you want the request queue populated automatically.
4. Click **Add User** to create a single rider, or use **Quick Add (Baltimore)** to add 1–50 randomized users with Baltimore coordinates.
5. Manage those users from the table below (select a row, then use “Toggle sharing”, “Set verified”, “Update location”, “Delete selected user”, etc.).

Everything you do via the UI hits the same REST endpoints your mobile/web clients use, so you can immediately try login, validation, or location updates against the newly created accounts.

### Control Panel Highlights

- **Start/stop server** – wraps `npm start` in a subprocess and streams stdout into the client log pane.
- **Auto-refresh** – configure the health/users/validations polling interval, or leave it disabled and mash the buttons manually.
- **User management** – add a single user, toggle verification/sharing, edit a location, delete an entry, or quick-add 1‑50 mock Baltimore riders (random TU IDs + coordinates).
- **Validation tools** – approve/reject pending requests, open ID images, or generate placeholder requests for every unverified rider.
- **Danger zone** – one-click wipe/reset of users + validation queue.
- **Server logs tab** – pulls `/logs` every N seconds (configurable) so you can review HTTP hits, login attempts, validation decisions, etc., directly inside the GUI.
- **Scroll-friendly layout** – the entire control surface lives inside a `QScrollArea`, so nothing gets clipped on smaller laptops.

### API Overview

All endpoints live under `http://127.0.0.1:<PORT>` (default `3000`). Everything is in memory; restarting the Node process resets state unless you click “Fresh wipe”.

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
| `POST /admin/reset` | – | Reset to the built-in Ada + Alan seed data. |
| `POST /login` | `{ "tuId": string, "password": string }` | Verify credentials; useful for the mobile login flow. |
| `GET /logs?limit=200` | – | Returns the most recent server log entries (timestamp + message). This powers the control panel’s log viewer. |

> ⚠️ The server stores everything in memory (maps + arrays). Don’t expect persistence across restarts.

### Example Curl Session

```bash
# Start a dev server (if you are not using the UI)
PORT=3000 npm start

# Create a rider
curl -X POST http://127.0.0.1:3000/users \
  -H "Content-Type: application/json" \
  -d '{"tuId":"1234567","fName":"Jordan","lName":"Miles","password":"secret","verified":false,"isSharing":true,"location":{"latitude":39.3,"longitude":-76.6}}'

# Queue a validation request for that rider
curl -X POST http://127.0.0.1:3000/requests \
  -H "Content-Type: application/json" \
  -d '{"tuId":"1234567"}'

# Approve the request
curl -X POST http://127.0.0.1:3000/validations/1234567/decision \
  -H "Content-Type: application/json" \
  -d '{"verified":true}'

# Tail the in-memory log buffer
curl http://127.0.0.1:3000/logs
```

### Troubleshooting

- **PyQt missing** – install the requirements: `python3 -m pip install -r requirements.txt`.
- **Port already in use** – pick a new port in the control panel before clicking **Start server**.
- **No log output** – make sure the Node server is running; `/logs` only contains entries generated by the running process.
- **State stuck** – use the “Fresh wipe” button to reset to the Ada/Alan seed or restart the Node server to clear everything.
