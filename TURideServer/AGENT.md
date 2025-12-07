# TURServer / Control Panel – Agent Guide

This is the current snapshot of the server and PyQt control panel, with every major UI control, endpoint, and behavior.

## Server (Node/Express)
- Data: in-memory with autosave to `data.json` (DATA_VERSION=4). Seeds Ada/Alan; events default to 444 Towson events from `events-defaults.json`.
- Persistence: `/admin/persistence` (autosave on/off), `/admin/save`, `/admin/reset` (fresh seed).
- Users: `/users`, `/users/:id`, `/users/next-id`, `/users/:id/health`, `/users/:id/location`, `/users/:id/validate`, `/users/:id/toggle-sharing`, `/users` DELETE (all), `/users/:id` DELETE.
- Validations: `/validations`, `/validations/:tuId/decision`, `/requests`, `/requests/:tuId` DELETE, `/requests` DELETE.
- Auth: `/login` (tuId/password).
- Messaging: `/messages?userA&userB`, `/messages` POST, messages auto-purge after 7 days.
- Messaging (conversation list): `/messages/conversations?userId` (partners + last message).
- Rides: `/rides` (+`?active=true`), `/rides/:id`, `/rides/history`, `/rides/search` (supports `forceSearch=true`), `/rides/:id/accept`, `/rides/:id/pickup`, `/rides/:id/arrived`, `/rides/:id/finish` (requires rider/sharer within 200m), `/rides/:id/cancel`, `/rides/:id` DELETE, `/rides` DELETE.
- Ride history: archived on finish/cancel/delete; persisted separately from active rides.
- Events: `/events` (+`?start&end`), `/events` POST, `/events/random`, `/events/import/towson` + `/events/restore-defaults` (reload bundled defaults), `/events/:id` DELETE, `/events` DELETE.
- Sessions/heartbeat: `/sessions/heartbeat` (userId, loggedIn) stores last heartbeat; `/sessions/status` returns heartbeats (stale >2 min counts as logged out). User objects are untouched.
- Logs: `/logs?limit=200`, `/health`.

## Control Panel (PyQt)
- Launch: `python3 tools/tur_control_panel.py` (wraps `npm start` for server).
- Navigation: Users, Simulation (rides), Events, Messaging (subnav: Simple/Advanced), Logs.
- Auto-refresh: configurable interval; refresh timer also pulls ride/messaging/heartbeat state. Initial fetch loads health/users/validations/rides/events.

### Users Page
- Add User: fields for name/TU Id/password/image/coords; flags for verified, sharing, create validation request, simulated. Quick Add (Baltimore) for 1–50 random users.
- User Management Tools: select user id (or use selected row), toggle sharing, set/unset verified, update location.
- Login Tester: tuId/password, `/login` test.
- Login heartbeat (sim):
  - Log ALL users in (start pulse) / Stop ALL pulse (sends `/sessions/heartbeat` loggedIn:true every second).
  - Log out all users (sends loggedIn:false once and stops).
  - Start/Stop single pulse: enter user id or use selected row, send heartbeat every second for that user.
- Table columns: ID, TU Id, Password, Name, Sharing, Verified, Logged in (heartbeat-based), Sim, Latitude, Longitude.
- Filters: include simulated toggle; refresh users button. Buttons: View profile image, Delete user, Delete all users. Danger Zone: Fresh wipe.

### Simulation / Rides Page
- Create/Search Ride: select rider, set pickup/destination (use rider location/random), price/free, Start ride search.
- Sharer/Ride Actions: select sharer + ride id; Accept, Complete (finish), Cancel, Play route (roads), Stop playback, Quick auto ride, Create waiting sharer, Create waiting ride, ▶ Play all / ‖ Pause all, Delete ride, Delete all rides.
- Force controls: Force complete, Force cancel on selected ride.
- Ride Table: shows status, rider/sharer names, price, pickup/destination/target, timestamps, distances; map view if available.
- Ride History: in Logs tab.
- Playback: calls /pickup -> /arrived -> /finish; sim overrides sharer wander.
- Sharer wander: auto-move verified sharers along roads when idle; paused when ride playback runs.

### Events Page
- Controls: Refresh events, Import Towson (reload defaults), Create event (form), Create random, Delete selected, Delete all.
- Form fields: name, host, location, latitude, longitude, start/end (ISO), description.
- Table: ID, Name, Host, Start, End, Lat, Lon, Source.
- Defaults: 444 Towson events load on startup if none persisted.

### Messaging Page
- Subnav: Simple chat test (single-user) and Advanced chat test (A↔B).
- Simple:
  - Primary user selector + Load conversations (auto-selects first if empty).
  - Conversation list (partner, last message, when) auto-selects first row.
  - iMessage-style thread (blue = primary, gray = partner), quick reply box with sender toggle (primary/partner).
- Advanced:
  - User A/B selectors, Swap A/B, Load conversation.
  - Direction controls (A→B or B→A), message composer, send; history shows both directions.
- Auto-refresh: conversation list/thread refreshed every second to show messages from other apps.

### Logs Page
- Server logs viewer (filters: info/warn/error/other/login/rides), pause/resume, auto-refresh interval.
- Ride history table (completed/canceled/deleted rides).

### Simulation Page (Users’ movement)
- Movement simulation (legacy jitter) and sharer wander (road-based) coexist; ride playback overrides wander.

### Heartbeats / Logged-in indicator
- User table “Logged in” column uses `/sessions/status` data; stale >2 min => logged out.
- Login pulse controls send `/sessions/heartbeat` every second for all or one user; logout-all sends loggedIn:false.

## Dev Notes
- Storage: `data.json` holds users, validations, messages, rides, rideHistory, events, heartbeats, next ids.
- Cleanup: messages purge after 7 days; wipe/reset clears users/validations/messages/rides/history/events/heartbeats.
- Defaults: events loaded from `events-defaults.json` if none found on startup.

## Quick Endpoints Cheat Sheet
- Heartbeats: `POST /sessions/heartbeat` { userId, loggedIn }; `GET /sessions/status[?userId=]`.
- Messaging: `GET /messages?userA&userB`; `POST /messages`; `GET /messages/conversations?userId`.
- Rides: `/rides` (active filter), `/rides/history`, `/rides/search` (forceSearch), `/rides/:id/accept|pickup|arrived|finish|cancel`, `/rides` DELETE.
- Events: `/events`, `/events/random`, `/events/import/towson`, `/events/restore-defaults`, `/events/:id` DELETE, `/events` DELETE.
- Users/Validations/Auth: `/users`, `/users/:id/location`, `/users/:id/validate`, `/users/:id/toggle-sharing`, `/validations/:tuId/decision`, `/login`.
- Persistence/Admin: `/admin/persistence`, `/admin/save`, `/admin/reset`, `/logs`, `/health`.
