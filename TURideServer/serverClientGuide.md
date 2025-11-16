# TURServer Client Guide

This reference is for anyone writing clients (Swift, Python, web, etc.) against the production API running on the Raspberry Pi.

## Base URLs

| Scenario | URL |
| --- | --- |
| Production / remote teammates | `https://turideserver.duckdns.org` |
| Local development (running `npm start` on your machine) | `http://localhost:3000` |
| LAN testing (same Wi‑Fi as the Pi w/o hairpin NAT) | `https://192.168.5.21` or add `192.168.5.21 turideserver.duckdns.org` to `/etc/hosts` |

HTTPS uses a self-issued certificate; add an ATS exception (iOS) or pass `-k` to `curl` while testing on the LAN.

## Core Endpoints

| Method & Path | Purpose |
| --- | --- |
| `GET /users` (+ `?verified=true&isSharing=true`) | List users. |
| `GET /users/:id` | Fetch a single user. |
| `GET /users/next-id` | Obtain the next numeric id for manual create flows. |
| `POST /users` | Create a user (see payload below). |
| `PATCH /users/:id/location` | Update latitude/longitude. |
| `POST /users/:id/validate` / `POST /users/:id/toggle-sharing` | Flip verification & sharing flags. |
| `GET /validations?status=pending&hasImage=false` | List validation requests. `hasImage` filters requests with/without an attachment. |
| `POST /requests` | Create a validation request for a TU Id. |
| `POST /validations/:tuId/decision` | Approve/reject a request. |
| `DELETE /users/:id` | Remove a single user (and any request linked to their TU Id). |
| `DELETE /users` | Delete *all* users/requests (control panel “Delete all users”). |
| `DELETE /requests/:tuId` | Remove an individual validation request. |
| `DELETE /requests` | Clear the entire validation queue. |
| `POST /admin/reset` | Fresh wipe – reseeds the in-memory data. |
| `GET /health` | Service heartbeat. |

## JSON Payloads

### Create User
```jsonc
{
  "id": 5,                // optional; server auto-assigns if omitted
  "tuId": "1234567",      // required, must be unique
  "fName": "Grace",
  "lName": "Hopper",
  "password": "secret",
  "isSharing": false,
  "verified": false,
  "profileImage": "https://example.com/avatar.png",   // optional
  "location": { "latitude": 39.30, "longitude": -76.61 }
}
```

### Validation Request
```json
{
  "tuId": "1234567",
  "imageUrl": "https://example.com/upload.png"   // optional/null
}
```

If you call `/requests` immediately after `/users`, you have a “create + send request” workflow. The control panel mirrors this behavior when the “Create verification request” checkbox is ticked.

## cURL Examples

```bash
BASE_URL=http://localhost:3000   # switch to https://turideserver.duckdns.org when targeting prod

# 1) Create a user
curl -X POST "$BASE_URL/users" \
  -H 'Content-Type: application/json' \
  -d '{
        "tuId":"6543210",
        "fName":"Test",
        "lName":"User",
        "password":"pass123",
        "isSharing":false,
        "verified":false,
        "location":{"latitude":39.32,"longitude":-76.63},
        "profileImage":null
      }'

# 2) Submit a validation request without an image
curl -X POST "$BASE_URL/requests" \
  -H 'Content-Type: application/json' \
  -d '{"tuId":"6543210","imageUrl":null}'

# 3) Approve the request
curl -X POST "$BASE_URL/validations/6543210/decision" \
  -H 'Content-Type: application/json' \
  -d '{"verified":true}'

# 4) Delete the user (and request)
curl -X DELETE "$BASE_URL/users/99"

# 5) Fresh wipe (reseeds defaults)
curl -X POST "$BASE_URL/admin/reset" -d '{}'
```

## Control Panel Tips

- **Quick Add (Baltimore)** creates a user with randomized coordinates and auto-submits a request if the checkbox is enabled.
- **Generate missing requests** scans all unverified users and calls `POST /requests` for anyone lacking a pending entry or image.
- **View profile/request image** downloads the attachment and displays it in-app, with a link to open it in your browser.

## Swift Reference

If you’re building the iOS client, check [`swiftGuideForServer.md`](./swiftGuideForServer.md) for ready-made URLSession helpers covering all of the endpoints above.
