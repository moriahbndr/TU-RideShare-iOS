## TURServer

Simple Express server that keeps a small in-memory roster of TUR users and exposes endpoints to:

- fetch a user by numeric `id` (payload includes `fName`, `lName`, numeric TU Id, sharing/verification flags, and last known coordinates)
- update a user's latitude / longitude
- mark a user's account as verified or unverified
- toggle location sharing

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
```

`pullUser` wraps `GET /users/:id`. `updateUser` (and the convenience wrappers) hit the `PATCH /users/:id/location`, `POST /users/:id/validate`, and `POST /users/:id/toggle-sharing` endpoints, giving you a single place to pull the current record and push any updates—including fresh coordinates—back to the server. `pullVerifiedRiders` demonstrates filtering on the `GET /users` collection by adding `?verified=true` (combine with `&isSharing=true` if you only want active sharers). `nextAvailableUserId` calls `GET /users/next-id`, which asks the server for the next integer id so new-user flows don’t rely on stale local state. `fetchValidations` / `decideValidation` let the admin tooling list pending submissions and mark them approved or rejected, which simultaneously flips the `verified` flag on the associated user. Compose these helpers inside your Swift/Kotlin/JS clients as needed.

### PyQt Control Panel (PyCharm-friendly GUI)

Run the desktop panel from PyCharm (Run ▶︎) or any terminal; it opens a PyQt window that wraps the common dev tasks:

```bash
python3 tools/tur_control_panel.py \
  --base-url http://localhost:3000 \
  --server-dir "$(pwd)"
```

What you get:

- **Start/Stop buttons:** launch or terminate `npm start` in the configured server directory. Logs from the Node process stream into the bottom pane.
- **Auto-refresh every 30 s (configurable down to 1 s):** the panel hits `/health` and `/users` so the status banner and user table stay up to date.
- **Manual curls:** buttons for `/health`, `/users`, plus a text box + button for `/users/:id/health`.
- **Validation queue:** filter pending/approved/rejected submissions, view their metadata, and click Approve/Reject to call `/validations/:tuId/decision` (which automatically flips the corresponding user's `verified` flag).
- **User browser:** a table showing id, TU Id, name, sharing state, verification, and coordinates pulled from the server response.
- **Activity log:** combines control-panel actions and server stdout so the whole team can see what happened.

Use the `--refresh` flag to change the polling interval, and adjust `--base-url` when targeting remote environments. Closing the window automatically stops any server process the panel started.

### Python Environment

Install a recent Python from python.org or via `pyenv`, then create a lightweight env in-project. PyQt5 is the only dependency listed in `requirements.txt`, so the env stays small:

```bash
# 1) Install a Python from python.org or pyenv (ensures GUI support).
# 2) Create & activate the env at the repo root.
python3 -m venv turpanel-env
source turpanel-env/bin/activate  # On Windows: turpanel-env\Scripts\activate

# 3) Upgrade pip and install PyQt.
pip install --upgrade pip
pip install -r requirements.txt
```

Launch PyCharm using that interpreter (Preferences ▸ Python Interpreter ▸ Add ▸ Existing environment) and run `tools/tur_control_panel.py` from the IDE. If you need multiple environments (e.g., QA vs. prod), duplicate the folder with a descriptive name—the only dependency is PyQt.

> **PyCharm tip:** When the IDE prompts to “Install requirements,” let it run `pip install -r requirements.txt`. It will pull `PyQt5`, not `python-qt5` (that legacy package fails on macOS). If PyCharm is still pointing at `/usr/bin/python3`, switch it to the `turpanel-env` interpreter first; the system CLT Python cannot install GUI wheels in this sandbox.

#### Let PyCharm create/manage the env

If you prefer not to manage the venv manually:

1. `PyCharm ▸ Settings ▸ Project ▸ Python Interpreter ▸ Add Interpreter ▸ Virtualenv`.
2. Choose “New environment,” set the location to `<repo>/turpanel-env` (or any path inside the project), and make sure the base interpreter is a python.org/pyenv build with GUI support.
3. After PyCharm finishes creating the env it will offer to install dependencies—select “requirements.txt” so it installs `PyQt5`.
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
