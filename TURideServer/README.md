## TURServer

Simple Express server that keeps a small in-memory roster of TUR users and exposes endpoints to:

- fetch a user by numeric `id` (payload includes `fName`, `lName`, numeric TU Id, sharing/verification flags, and last known coordinates)
- update a user's latitude / longitude
- mark a user's account as verified or unverified
- toggle location sharing

### Remote Pi endpoint (team usage)

- Base URL: `https://turideserver.duckdns.org`
- HTTP Basic auth is disabled; hit the endpoints directly.
- TLS terminates on the Raspberry Pi (nginx). If you're on the same eero network as the Pi, add `192.168.5.20 turideserver.duckdns.org` to `/etc/hosts` (or use `https://192.168.5.20`) because eero lacks hairpin NAT.
- SSH for logs/control panel: `anatole@192.168.5.20` (password shared out of band). Use it only for log streaming or service restarts.

### Local development endpoint

- Run `npm start` from this directory and point clients at `http://localhost:3000` (the Express default).
- Never rely on a LAN IP for local testing—`localhost` works on every machine and keeps the experience identical for the iOS/control panel/web clients.
- Override the port by exporting `PORT=4000` (or similar) before `npm start`; update your client `BASE_URL` to match when you do so.

### Setup

```bash
npm install
npm start
```

By default the server listens on port `3000`. Set `PORT` to override (e.g. `PORT=4000 npm start`).

> **Note:** Some sandboxes restrict opening TCP ports. If `npm start` fails with `listen EPERM`, run the server on a machine that allows listening sockets. The code itself does not require any native dependencies.

### Endpoints

| Method & Path | Body | Description |
| --- | --- | --- |
| `GET /users` | _none_ (or `?verified=true&isSharing=true`) | Lists all users. Optional query params let you filter by `verified` and/or `isSharing`. |
| `GET /users/:id` | _none_ | Returns the user payload when the id exists. |
| `GET /users/next-id` | _none_ | Returns `{ "nextId": number }`, the next available integer id for client-side create flows. |
| `GET /users/:id/health` | _none_ | Lightweight probe for a single user (verified/sharing/location info). |
| `GET /health` | _none_ | Basic server heartbeat with uptime and user count. |
| `PATCH /users/:id/location` | `{ "latitude": number, "longitude": number }` | Updates the stored coordinates. |
| `POST /users/:id/validate` | `{ "verified": boolean }` | Marks an account as verified / unverified. |
| `POST /users/:id/toggle-sharing` | _none_ | Flips the `isSharing` flag and returns the user. |
| `GET /validations?status=pending` | _none_ | Lists validation submissions (filter by `status` to show pending/approved/rejected). |
| `POST /validations/:tuId/decision` | `{ "verified": boolean }` | Approves/rejects a validation and mirrors the change to the user with the matching `tuId`. |
| `POST /requests` | `{ "tuId": string, "imageUrl"?: string }` | Creates a validation request separate from user creation. |
| `DELETE /users/:id` | _none_ | Deletes a user and any associated request. |
| `DELETE /users` | _none_ | Deletes all users/requests (used by the “Delete all users” button). |
| `DELETE /requests/:tuId` | _none_ | Deletes a single validation request. |
| `DELETE /requests` | _none_ | Clears every validation request. |
| `POST /admin/reset` | _none_ | Restores the default seed users/requests. |

### Data Objects

The server only exchanges a handful of JSON documents. Use the reference below when wiring clients, seeding data, or building admin tooling.

| Object | Required fields | Optional fields | Notes |
| --- | --- | --- | --- |
| `User` | `id: number`, `tuId: string`, `fName: string`, `lName: string`, `password: string`, `isSharing: boolean`, `verified: boolean`, `location.latitude: number`, `location.longitude: number` | `profileImage: string \| null` | Internal in-memory record. Passwords never appear in API responses. |
| `PublicUser` | `id: number`, `tuId: string`, `fName: string`, `lName: string`, `isSharing: boolean`, `verified: boolean`, `location.latitude: number`, `location.longitude: number` | `profileImage: string \| null` | Returned by every `/users` GET/PATCH/POST response (`password` stripped). |
| `ValidationRequest` | `tuId: string`, `status: "pending" \| "approved" \| "rejected"`, `submittedAt: ISO string` | `imageUrl: string \| null`, `completedAt: ISO string` | Keys are TU IDs. `POST /requests` ensures the target user exists and flips `status` after `/validations/:tuId/decision`. |
| `LoginRequest` | `tuId: string`, `password: string` | _none_ | Accepted in the body or query string of `POST /login`. |
| `LoginResponse` | `success: true`, `user: PublicUser` | _none_ | On failure the server responds with `{ error: "Invalid credentials." }` and HTTP 401. |
| `NextIdResponse` | `nextId: number` | _none_ | Returned from `GET /users/next-id` to help clients avoid collisions. |
| `UserHealth` | `status: "ok"`, `id: number`, `verified: boolean`, `isSharing: boolean`, `location: { latitude, longitude }` | _none_ | Response from `GET /users/:id/health`. |
| `ServerHealth` | `status: "ok"`, `uptimeSeconds: number`, `userCount: number` | _none_ | Response from `GET /health`. |

```ts
type Location = {
  latitude: number;
  longitude: number;
};

type ValidationStatus = "pending" | "approved" | "rejected";

interface User {
  id: number;
  tuId: string;
  fName: string;
  lName: string;
  password: string;
  isSharing: boolean;
  verified: boolean;
  location: Location;
  profileImage: string | null;
}

type PublicUser = Omit<User, "password">;

interface ValidationRequest {
  tuId: string;
  imageUrl: string | null;
  status: ValidationStatus;
  submittedAt: string; // ISO-8601
  completedAt?: string; // ISO-8601 when approved/rejected
}

interface LoginRequest {
  tuId: string;
  password: string;
}

interface LoginResponse {
  success: true;
  user: PublicUser;
}

interface HealthResponse {
  status: "ok";
  uptimeSeconds: number;
  userCount: number;
}

interface NextIdResponse {
  nextId: number;
}
```

Example `curl` session:

```bash
# Get user 1
curl http://localhost:3000/users/1

# Update the location
curl -X PATCH http://localhost:3000/users/1/location \
  -H 'Content-Type: application/json' \
  -d '{"latitude":40.7128,"longitude":-74.0060}'

# Validate / toggle sharing
curl -X POST http://localhost:3000/users/1/validate \
  -H 'Content-Type: application/json' \
  -d '{"verified":true}'
curl -X POST http://localhost:3000/users/1/toggle-sharing
```

### Pulling and Updating Users from Client Code

If you prefer to wrap the REST calls in helper functions, the following pseudo-code demonstrates the intent. The helpers assume the server is reachable on `http://localhost:3000`, but you can pass a different base URL as needed.

```javascript
const BASE_URL = "http://localhost:3000";

async function pullUser(userId) {
  const response = await fetch(`${BASE_URL}/users/${userId}`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function updateUser(userId, body) {
  const response = await fetch(`${BASE_URL}/users/${userId}/location`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function updateUserLocation(userId, latitude, longitude) {
  return updateUser(userId, { latitude, longitude });
}

async function updateUserVerification(userId, verified) {
  const response = await fetch(`${BASE_URL}/users/${userId}/validate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verified }),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function toggleSharing(userId) {
  const response = await fetch(`${BASE_URL}/users/${userId}/toggle-sharing`, {
    method: "POST",
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function pullVerifiedRiders() {
  const response = await fetch(`${BASE_URL}/users?verified=true`);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function nextAvailableUserId() {
  const response = await fetch(`${BASE_URL}/users/next-id`);
  if (!response.ok) throw new Error(await response.text());
  const data = await response.json();
  return data.nextId;
}

async function fetchValidations(status = "pending") {
  const url = new URL(`${BASE_URL}/validations`);
  if (status) {
    url.searchParams.set("status", status);
  }
  const response = await fetch(url);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function decideValidation(tuId, verified) {
  const response = await fetch(`${BASE_URL}/validations/${tuId}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verified }),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function addUser(payload) {
  const response = await fetch(`${BASE_URL}/users`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function randomBetween(min, max) {
  return min + Math.random() * (max - min);
}

async function quickAddUser() {
  const nextId = await nextAvailableUserId();
  const firstNames = ["Grace", "Katherine", "Virginia", "Thurgood", "Billie"];
  const lastNames = ["Hopper", "Johnson", "Hall", "Marshall", "Holiday"];
  const randomFirst = firstNames[Math.floor(Math.random() * firstNames.length)];
  const randomLast = lastNames[Math.floor(Math.random() * lastNames.length)];
  const tuId = String(Math.floor(1000000 + Math.random() * 9000000));
  const latitude = Number(randomBetween(39.20, 39.38).toFixed(6));
  const longitude = Number(randomBetween(-76.75, -76.45).toFixed(6));

  return addUser({
    id: nextId,
    tuId,
    fName: randomFirst,
    lName: randomLast,
    password: `pass${tuId}`,
    isSharing: Math.random() > 0.5,
    verified: Math.random() > 0.5,
    location: { latitude, longitude },
  });
}
```

`pullUser` wraps `GET /users/:id`. `updateUser` (and the convenience wrappers) hit the `PATCH /users/:id/location`, `POST /users/:id/validate`, and `POST /users/:id/toggle-sharing` endpoints, giving you a single place to pull the current record and push any updates—including fresh coordinates—back to the server. `pullVerifiedRiders` demonstrates filtering on the `GET /users` collection by adding `?verified=true` (combine with `&isSharing=true` if you only want active sharers). `nextAvailableUserId` calls `GET /users/next-id`, which asks the server for the next integer id so new-user flows don’t rely on stale local state. `fetchValidations` / `decideValidation` let the admin tooling list pending submissions and mark them approved or rejected, which simultaneously flips the `verified` flag on the associated user. Compose these helpers inside your Swift/Kotlin/JS clients as needed.

#### Creating new users

1. Call `GET /users/next-id` to reserve the next numeric id (or provide your own positive integer).
2. Submit the payload to `POST /users`:

```jsonc
{
  "id": 5,                // optional; auto-generated if omitted or invalid
  "tuId": "1234567",      // required and must be unique
  "fName": "Grace",       // required
  "lName": "Hopper",      // required
  "password": "secret",   // required
  "isSharing": false,
  "verified": false,
  "profileImage": "https://example.com/avatars/grace.png", // optional
  "location": { "latitude": 0, "longitude": 0 }
}
```

The server stores the record in memory, returning the created user minus the `password`. `profileImage` is optional—omit the field or set it to `null` if you don’t have one yet. Duplicate ids or TU IDs yield a 409 response.

Use the `addUser` helper above to send a custom payload from your app, or call `quickAddUser()` during testing—it fetches the next id, fills in random Baltimore-area coordinates (lat 39.20–39.38, lon −76.75 to −76.45), invents TU Ids/names, and POSTs the result so you can seed the database quickly. The PyQt control panel exposes the same behavior via its “Add User” form and “Quick Add (Baltimore)” button if you’d rather click instead of script. For a full set of Swift wrappers, see `swiftGuideForServer.md` in this directory. For cURL samples and control-panel tips that cover the latest request workflow, read `serverClientGuide.md`.

### PyQt Control Panel (PyCharm-friendly GUI)

Run the desktop panel from PyCharm (Run ▶︎) or any terminal; it opens a PyQt window that wraps the common dev tasks:

```bash
python3 tools/tur_control_panel.py \
  --base-url https://turideserver.duckdns.org
```

What you get:

- **Remote monitoring only:** the panel assumes the server already runs on the provided base URL and never tries to launch/stop local processes.
- **Auto-refresh every 30 s (configurable down to 1 s):** the panel hits `/health` and `/users` so the status banner and user table stay up to date.
- **Manual curls:** buttons for `/health`, `/users`, plus a text box + button for `/users/:id/health`.
- **Validation queue:** filter pending/approved/rejected submissions, view their metadata, and click Approve/Reject to call `/validations/:tuId/decision` (which automatically flips the corresponding user's `verified` flag).
- **User browser:** a table showing id, TU Id, name, sharing state, verification, and coordinates pulled from the server response.
- **SSH log streaming:** one click tails `journalctl -u turserver.service` over SSH (defaults to `anatole@192.168.5.20`) and pipes it into the log pane so you can watch the Pi in real time.
- **Activity log:** combines control-panel actions, API responses, and the streamed journal output so the whole team can see what happened.
- **User creation tools:** enter TU Id/name/password + coordinates to create a rider, or hit “Quick Add (Baltimore)” to auto-fill random people with locations constrained to the Baltimore metro area (lat 39.20–39.38, lon −76.75 to −76.45).
- **Generate requests:** one click loops through unverified riders and submits `POST /requests` for anyone missing a pending validation.
- **Image preview:** select a user/request and click “View profile image” or “View request image” to open the attachment in a dialog without leaving the app.
- **Danger zone controls:** delete selected/all users or requests, or trigger a full seed reset (“Fresh wipe”) with a two-step confirmation.

Use the `--refresh` flag to change the polling interval, and adjust `--base-url` when targeting different environments. Because the Raspberry Pi deployment currently serves a self-signed certificate, the panel connects over HTTPS without validating the certificate chain; keep that risk in mind if you point the tooling at another host.

SSH settings sit near the top of the window—edit the host/port/username/password, then click “Connect logs” (or pass `--no-auto-log-stream` if you’d rather connect manually). The panel runs `journalctl -u turserver.service -n 200 -f --no-pager`, so make sure the chosen user can read the system journal (e.g., add them to the `systemd-journal` group or grant the service-specific permissions you prefer). If your router does not support hairpin NAT (e.g., eero), keep the Base URL pointed at `https://turideserver.duckdns.org` for remote teammates but fill in the new **Fallback Base URL** field with the LAN address (e.g., `http://192.168.5.21`). The client will try the public host first and automatically fall back to the LAN URL when you’re on the local Wi‑Fi, so you never have to expose the IP to everyone else.

#### Local testing behind routers that don’t support hairpin NAT

Some home routers (e.g., eero) don’t loop back traffic that targets your public hostname. If a Mac/iOS device on the same Wi‑Fi tries to open `https://turideserver.duckdns.org`, the TLS handshake fails even though clients off-network work fine. Two quick fixes for development:

1. Add a hosts entry on your Mac so the hostname resolves to the Pi’s LAN IP:
   ```bash
   sudo nano /etc/hosts
   192.168.5.20 turideserver.duckdns.org
   ```
   Remove the line when you need to test the public path again.
2. Alternatively, point the app/control panel at `https://192.168.5.20` while you’re on the local network (and keep `https://turideserver.duckdns.org` for external builds).

Either approach keeps local previews/simulators stable while production users continue to hit the DuckDNS hostname through the public IP.

#### Deploying server changes to the Raspberry Pi

1. Edit the source locally (e.g., add the `POST /users` route in `server.js`).
2. Copy the updated file to the Pi:

   ```bash
   scp TURideServer/server.js anatole@192.168.5.20:/home/anatole/TURideServer/server.js
   ```

   Adjust the destination path if the repo lives elsewhere on the Pi.
3. SSH into the Pi and restart the service:

   ```bash
   ssh anatole@192.168.5.20
   sudo systemctl restart turserver
   sudo systemctl status turserver -n 20   # optional sanity check
   ```

4. Watch the control panel’s SSH log stream (or run `journalctl -u turserver.service -n 50` over SSH) to confirm the service restarted without errors.

### Python Environment

Install a recent Python from python.org or via `pyenv`, then create a lightweight env in-project. PyQt5 and Paramiko are the only dependencies listed in `requirements.txt`, so the env stays small:

```bash
# 1) Install a Python from python.org or pyenv (ensures GUI support).
# 2) Create & activate the env at the repo root.
python3 -m venv turpanel-env
source turpanel-env/bin/activate  # On Windows: turpanel-env\Scripts\activate

# 3) Upgrade pip and install the requirements (PyQt + Paramiko).
pip install --upgrade pip
pip install -r requirements.txt
```

Launch PyCharm using that interpreter (Preferences ▸ Python Interpreter ▸ Add ▸ Existing environment) and run `tools/tur_control_panel.py` from the IDE. If you need multiple environments (e.g., QA vs. prod), duplicate the folder with a descriptive name—PyQt and Paramiko are the only packages installed.

> **PyCharm tip:** When the IDE prompts to “Install requirements,” let it run `pip install -r requirements.txt`. It will pull `PyQt5`, not `python-qt5` (that legacy package fails on macOS). If PyCharm is still pointing at `/usr/bin/python3`, switch it to the `turpanel-env` interpreter first; the system CLT Python cannot install GUI wheels in this sandbox.

#### Let PyCharm create/manage the env

If you prefer not to manage the venv manually:

1. `PyCharm ▸ Settings ▸ Project ▸ Python Interpreter ▸ Add Interpreter ▸ Virtualenv`.
2. Choose “New environment,” set the location to `<repo>/turpanel-env` (or any path inside the project), and make sure the base interpreter is a python.org/pyenv build with GUI support.
3. After PyCharm finishes creating the env it will offer to install dependencies—select "requirements.txt" so it installs `PyQt5` and `paramiko`.
4. Run `tools/tur_control_panel.py` from the IDE (Run ▶︎). PyCharm handles activation automatically whenever that interpreter is selected.

### Updating Location from Swift (iOS 18+, MapKit + Core Data)

Below is a lightweight pattern you can drop into an iOS client that tracks the user's coordinate with MapKit / Core Location, persists the last known value in Core Data, and syncs it to `PATCH /users/:id/location`.

1. Define a Core Data entity (e.g. `UserLocation`) with `userId: Int64`, `latitude: Double`, `longitude: Double`, and `updatedAt: Date`.
2. Request `whenInUse` or `always` authorization and start significant-change updates so the OS gives you a new coordinate whenever the user moves.
3. Persist the latest coordinate, then push it to the server:

```swift
import MapKit
import CoreData

struct CoordinatePayload: Codable {
    let latitude: Double
    let longitude: Double
}

final class LocationSyncService: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private let context: NSManagedObjectContext
    private let baseURL = URL(string: "https://your-server.example.com")!
    private let userId: Int

    init(context: NSManagedObjectContext, userId: Int) {
        self.context = context
        self.userId = userId
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyNearestTenMeters
        manager.startMonitoringSignificantLocationChanges()
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let coordinate = locations.last?.coordinate else { return }
        persist(coordinate)
        Task { try await sync(coordinate) }
    }

    private func persist(_ coordinate: CLLocationCoordinate2D) {
        let request = UserLocation.fetchRequest()
        request.predicate = NSPredicate(format: "userId == %d", userId)
        let record = (try? context.fetch(request).first) ?? UserLocation(context: context)
        record.userId = Int64(userId)
        record.latitude = coordinate.latitude
        record.longitude = coordinate.longitude
        record.updatedAt = .now
        try? context.save()
    }

    private func sync(_ coordinate: CLLocationCoordinate2D) async throws {
        var request = URLRequest(url: baseURL.appendingPathComponent("/users/\(userId)/location"))
        request.httpMethod = "PATCH"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(
            CoordinatePayload(latitude: coordinate.latitude, longitude: coordinate.longitude)
        )
        _ = try await URLSession.shared.data(for: request)
    }
}
```

The only server requirement is that you send JSON such as:

```json
{ "latitude": 40.7436, "longitude": -73.9225 }
```

If you run the Express server locally, change `baseURL` to `http://localhost:3000`. In production you will usually host it behind HTTPS and add authentication before calling the endpoint.
