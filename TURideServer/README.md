## Registration approval endpoints

These endpoints support the photo-based registration flow.

- List registrations (optionally filter):  
  `GET /registrations?status=pending`

- Submit registration (used by the app):  
  `POST /registrations`

- Approve/reject a TU ID:  
  `POST /registrations/:tuId/decision` with body `{"approved": true}` or `false`

Example approve via curl:
```
curl -X POST 'http://localhost:3000/registrations/1234567/decision' \
  -H 'Content-Type: application/json' \
  -d '{"approved": true}'
```

Server must be running from the updated TURideServer folder (`node server.js`).
