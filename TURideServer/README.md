## TURServer

Simple Express server that keeps a small in-memory roster of TUR users and exposes endpoints to:

- fetch a user by numeric `id`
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
| `GET /users/:id` | _none_ | Returns the user payload when the id exists. |
| `PATCH /users/:id/location` | `{ "latitude": number, "longitude": number }` | Updates the stored coordinates. |
| `POST /users/:id/validate` | `{ "verified": boolean }` | Marks an account as verified / unverified. |
| `POST /users/:id/toggle-sharing` | _none_ | Flips the `isSharing` flag and returns the user. |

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
