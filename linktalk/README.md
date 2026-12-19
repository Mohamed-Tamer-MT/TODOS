# LinkTalk

**LinkTalk** is a production-minded, full-stack FastAPI application that combines a
URL shortener with click analytics and a real-time team chat workspace in one
cohesive product.

Create an account once, shorten and track links, then drop those links into chat
rooms where messages, presence, and typing indicators are delivered live over
WebSockets. Everything ships in a single repository with a polished dark-mode
single-page frontend, a documented REST + WebSocket API, an automated test suite,
and Docker/PostgreSQL deployment files.

---

## Table of contents

- [Highlights](#highlights)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Using LinkTalk](#using-linktalk)
- [REST API reference](#rest-api-reference)
- [WebSocket protocol](#websocket-protocol)
- [Frontend architecture](#frontend-architecture)
- [Project structure](#project-structure)
- [Data model](#data-model)
- [Testing](#testing)
- [Docker and PostgreSQL](#docker-and-postgresql)
- [Production notes and limitations](#production-notes-and-limitations)

---

## Highlights

### URL shortener and analytics

- Shorten any valid `http://` or `https://` URL (up to 2048 characters).
- Optional custom aliases (3–32 characters: letters, digits, `_`, `-`) with
  reserved-path protection and case-sensitive, globally unique codes.
- Optional titles and expiry timestamps; inactive or expired links reply
  `410 Gone` instead of redirecting.
- Atomic click counting (`UPDATE links SET click_count = click_count + 1`) so
  concurrent redirects never lose clicks.
- Recent click analytics per link (last 20 clicks) with referrer, user agent,
  timestamp, and total counts. Incoming metadata is truncated and sanitized.
- Every link and its analytics are private to the account that created it.
  Accessing another user's link returns `404` to avoid leaking existence.

### Real-time chat

- Publicly discoverable rooms; any signed-in user can see all rooms and who owns
  them, then join with one click.
- Room creators become the `owner` and cannot leave — they can rename/update or
  delete the room (which removes memberships and message history and closes live
  sockets with code `4004`).
- Live messaging over WebSocket with a REST fallback that fans out through the
  same in-process broadcast manager.
- Typing indicators, deduplicated online-user presence across multiple tabs, and
  member join/leave/rename notifications.
- Stored message history with cursor pagination (`before_id`) and a "load earlier
  messages" control in the UI.
- Membership is enforced on history, sending, and WebSocket connections; leaving
  a room immediately closes that user's open sockets (code `4003`).

### Security and reliability

- **Argon2id** password hashing (`argon2-cffi`) executed in a threadpool so the
  event loop stays responsive; transparent rehash on login when parameters change.
  Unknown usernames verify against a dummy hash to reduce timing-based enumeration.
- Signed **JWT** access tokens (`HS256` by default, issuer `linktalk`, subject =
  user id, type `access`) with configurable lifetime.
- Consistent JSON error envelope for every failure: HTTP, validation, auth, and
  unexpected errors.
- Strict request/response validation with Pydantic v2, including rejecting
  embedded URL credentials (`https://user:pass@host`), NUL bytes in messages, and
  explicit nulls for non-nullable update fields.
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`), request IDs, and `Cache-Control: no-store` on redirects.
- Async SQLAlchemy 2.x with SQLite (`aiosqlite`) for local use and PostgreSQL
  (`asyncpg`) for production. Portable timezone-aware UTC timestamps.
- Single-page frontend built with vanilla HTML/CSS/JS — no build step, no CDN,
  and no third-party runtime dependencies. All user-provided strings are rendered
  with DOM APIs (`textContent`), never interpolated into HTML.
- Responsive UI with an auto-reconnecting WebSocket client, load-older history,
  accessible dialogs/toasts, and graceful expired-session handling.

---

## Tech stack

| Layer | Choice |
| --- | --- |
| Web framework | FastAPI 0.1xx / Starlette |
| Validation and settings | Pydantic v2, pydantic-settings, email-validator |
| Database | SQLAlchemy 2.x async ORM; SQLite (`aiosqlite`) or PostgreSQL (`asyncpg`) |
| Auth | PyJWT (HS256) + Argon2id via `argon2-cffi` |
| Real-time | Native WebSocket endpoint with an in-process `ConnectionManager` |
| Frontend | Vanilla HTML, CSS, and JavaScript served from `app/static/` |
| Tests | pytest + FastAPI/Starlette `TestClient` |
| Tooling | `uv` for dependency management and locking |

---

## Quick start

### Prerequisites

- Python **3.11+** (the project pins 3.12 in `.python-version`)
- [`uv`](https://docs.astral.sh/uv/) (recommended), or an equivalent Python
  environment with the dependencies from `pyproject.toml`

### Run locally

```bash
cd linktalk

# Install dependencies from the lockfile into .venv
uv sync

# Optional: create a local .env and set your own secret key
cp .env.example .env

# Start the app (SQLite database ./linktalk.db is created automatically)
uv run uvicorn app.main:app --reload --port 8000
```

Then open:

- **App UI:** http://127.0.0.1:8000/
- **Swagger UI:** http://127.0.0.1:8000/docs
- **ReDoc:** http://127.0.0.1:8000/redoc
- **OpenAPI schema:** http://127.0.0.1:8000/openapi.json
- **Health check:** http://127.0.0.1:8000/api/v1/health

The database schema is created on startup with `Base.metadata.create_all`.
No seed data is needed — register the first account directly in the UI.

> **Note:** The UI uses the browser's origin and `/api/v1` paths, so serve it
> from the same FastAPI process (as shown above) for the simplest setup.

---

## Configuration

All settings are read from environment variables prefixed with `LINKTALK_`
(and optionally from a local `.env` file). See [`.env.example`](.env.example).

| Variable | Default | Description |
| --- | --- | --- |
| `LINKTALK_ENVIRONMENT` | `development` | One of `development`, `test`, `production`. Production refuses to start with the built-in development secret. |
| `LINKTALK_DEBUG` | `false` | Enables debug logging/behavior. |
| `LINKTALK_DATABASE_URL` | `sqlite+aiosqlite:///./linktalk.db` | Async SQLAlchemy URL. PostgreSQL example: `postgresql+asyncpg://linktalk:linktalk@db:5432/linktalk`. |
| `LINKTALK_SECRET_KEY` | development default | JWT signing secret, minimum 32 characters. **Change before deploying.** |
| `LINKTALK_JWT_ALGORITHM` | `HS256` | JWT signing algorithm. |
| `LINKTALK_ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` (24 h) | Token lifetime, 1 minute to 30 days. |
| `LINKTALK_PUBLIC_BASE_URL` | unset | Public origin used when generating `short_url` values, e.g. `https://sho.rt`. When unset, the request's base URL is used. Trailing slash is stripped. |
| `LINKTALK_CORS_ORIGINS` | `*` | Comma-separated allowed browser origins, or `*`. Set explicit origins in production if the API is called cross-origin. |
| `LINKTALK_SHORT_CODE_LENGTH` | `7` | Random short-code length, 4–16. |
| `LINKTALK_APP_NAME` | `LinkTalk` | Display name used in API metadata. |
| `LINKTALK_VERSION` | `1.0.0` | Version reported by `/api/v1/health` and OpenAPI. |

Generate a strong secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

In production (`LINKTALK_ENVIRONMENT=production`) the app raises a configuration
error at startup if `LINKTALK_SECRET_KEY` is left at the development default.
URLs and headers can carry secrets only to the extent you secure the transport —
always terminate TLS in front of LinkTalk.

---

## Using LinkTalk

1. **Create an account** with a username (`3–30` characters: letters, digits,
   underscores; stored lowercase), email, and password (8–128 characters).
2. **Shorten a link** from the *Links* view:
   - Paste an `http(s)` destination.
   - Optionally add a title, a custom alias (e.g. `launch-day`), and/or an expiry.
   - Copy the generated short link or share it anywhere.
3. **Track clicks** by opening **Details** on a link card:
   - Total clicks, last click time, and the 20 most recent clicks with referrer
     host, full referrer URL, user agent, and timestamp.
   - Edit destination/title/expiry, toggle *Active* (inactive links return
     `410 Gone`), or delete the link and its click history.
4. **Open the Chat view**:
   - Create a room or select any existing room from the room list.
   - Non-members see a **Join room** gate; joining is instant.
   - Send messages with **Enter** (Shift+Enter adds a newline). Messages are
     persisted and delivered live to everyone connected to the room.
   - The header shows member count and a connection pill (`Live`,
     `Connecting…`, `Reconnecting…`). The right pane shows members, online
     state, and room actions.
   - Owners can delete the room; members (not owners) can leave it.
   - When the owner deletes a room, connected members see the room disappear and
     their sockets close with code `4004`. If you are removed (leave), your
     sockets close with code `4003`.
5. **Session behavior**:
   - The token is stored in `localStorage` under `linktalk_token`; the last
     opened room is remembered under `linktalk_last_room`.
   - A `401` on an authenticated request or WebSocket close `4401` expires the
     session, clears local state, and returns you to the sign-in screen.
   - If the WebSocket drops, the client refreshes room state, history, and
     members, then reconnects with exponential backoff (capped at ~12 s with
     jitter). `online` and page refresh also trigger recovery.

---

## REST API reference

Base path: **`/api/v1`** (the public redirect lives at the site root).

- **Authentication:** `Authorization: Bearer <access_token>` on all endpoints
  except `/auth/register`, `/auth/login`, `/health`, the SPA/static assets, and
  the public redirect `GET /{code}`.
- **Content type:** JSON request/response bodies (`Content-Type: application/json`).
- **Pagination:** list endpoints accept `page` (≥ 1, default 1) and `page_size`
  (1–100, default 20) and return:

  ```json
  { "items": [], "total": 0, "page": 1, "page_size": 20, "pages": 0 }
  ```

- **Error envelope:** every error response has the same shape:

  ```json
  {
    "error": {
      "code": "validation_error",
      "message": "Request validation failed.",
      "details": [
        { "field": "original_url", "message": "URL scheme must be http or https", "type": "..." }
      ]
    }
  }
  ```

  `details` is `null` unless additional context is available. Validation errors
  return `422` with one entry per invalid field.

### Endpoints

| Method | Path | Auth | Description | Success | Common errors |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/health` | – | Database-backed health check | `200` | `503 database_unavailable` |
| `POST` | `/api/v1/auth/register` | – | Create account and receive a token | `201` | `409 username_taken`, `409 email_taken`, `422` |
| `POST` | `/api/v1/auth/login` | – | Sign in with username and password | `200` | `401 invalid_credentials`, `422` |
| `GET` | `/api/v1/auth/me` | Bearer | Current account profile | `200` | `401 unauthorized` |
| `POST` | `/api/v1/links` | Bearer | Create a short link | `201` | `409 alias_taken`, `422 reserved_alias`/validation |
| `GET` | `/api/v1/links` | Bearer | List your links (newest first) | `200` | `401`, `422` |
| `GET` | `/api/v1/links/{code}` | Bearer | Get one owned link | `200` | `404 link_not_found` |
| `PATCH` | `/api/v1/links/{code}` | Bearer | Partial update (destination, title, active flag, expiry) | `200` | `404 link_not_found`, `422` |
| `DELETE` | `/api/v1/links/{code}` | Bearer | Delete link and click history | `204` | `404 link_not_found` |
| `GET` | `/api/v1/links/{code}/stats` | Bearer | Click totals and 20 most recent clicks | `200` | `404 link_not_found` |
| `POST` | `/api/v1/rooms` | Bearer | Create room (creator becomes owner/member) | `201` | `409 room_name_taken`, `422` |
| `GET` | `/api/v1/rooms` | Bearer | List all rooms with your membership state | `200` | `401`, `422` |
| `GET` | `/api/v1/rooms/{room_id}` | Bearer | Get room details | `200` | `404 room_not_found` |
| `PATCH` | `/api/v1/rooms/{room_id}` | Bearer | Rename/redescribe room (owner only) | `200` | `403 not_room_owner`, `404`, `409 room_name_taken` |
| `DELETE` | `/api/v1/rooms/{room_id}` | Bearer | Delete room, memberships, messages (owner only) | `204` | `403 not_room_owner`, `404` |
| `POST` | `/api/v1/rooms/{room_id}/join` | Bearer | Join a room (idempotent) | `200` | `404 room_not_found` |
| `POST` | `/api/v1/rooms/{room_id}/leave` | Bearer | Leave a room (members only, not owner) | `204` | `403 not_a_member`, `409 owner_cannot_leave` |
| `GET` | `/api/v1/rooms/{room_id}/members` | Bearer | List members with owner first | `200` | `404 room_not_found` |
| `GET` | `/api/v1/rooms/{room_id}/messages` | Bearer | Read history (members only) | `200` | `403 not_a_member`, `404 room_not_found`, `422` |
| `POST` | `/api/v1/rooms/{room_id}/messages` | Bearer | Send message via REST + broadcast | `201` | `403 not_a_member`, `404`, `422` |
| `GET` | `/{code}` | – | Public redirect with click tracking | `302` | `404 link_not_found`, `410 link_inactive`, `410 link_expired` |
| `GET` | `/` | – | Single-page frontend | `200` | – |
| `GET` | `/docs`, `/redoc`, `/openapi.json` | – | Interactive API documentation | `200` | – |

### Example walkthrough with `curl`

```bash
BASE=http://127.0.0.1:8000

# 1. Register and capture the token
TOKEN=$(curl -sS -X POST "$BASE/api/v1/auth/register" \
  -H 'Content-Type: application/json' \
  -d '{"username":"ada_lovelace","email":"ada@example.com","password":"correct-horse-9"}' \
  | python -c "import sys, json; print(json.load(sys.stdin)['access_token'])")

AUTH="Authorization: Bearer $TOKEN"

# 2. Create a short link with a custom alias
curl -sS -X POST "$BASE/api/v1/links" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"original_url":"https://example.com/articles/launch?utm=linktalk","title":"Launch day","custom_alias":"launch-day"}'

# 3. Visit the short link (302 + click recorded)
curl -i "$BASE/launch-day"

# 4. Inspect click analytics
curl -sS "$BASE/api/v1/links/launch-day/stats" -H "$AUTH"

# 5. Create a room, join with another account, send a message
curl -sS -X POST "$BASE/api/v1/rooms" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"name":"Design crew","description":"Share work in progress."}'

curl -sS -X POST "$BASE/api/v1/rooms/1/messages" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"content":"Hello from LinkTalk!"}'

# 6. Read history (paginated, oldest → newest within the page)
curl -sS "$BASE/api/v1/rooms/1/messages?limit=50" -H "$AUTH"
```

### Request and response shapes

<details>
<summary><strong>Auth</strong></summary>

`POST /api/v1/auth/register` request:

```json
{ "username": "ada_lovelace", "email": "ada@example.com", "password": "correct-horse-9" }
```

`POST /api/v1/auth/login` request:

```json
{ "username": "ada_lovelace", "password": "correct-horse-9" }
```

Both return:

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "expires_in": 86400,
  "user": { "id": 1, "username": "ada_lovelace", "email": "ada@example.com", "created_at": "..." }
}
```

`GET /api/v1/auth/me` returns the `user` object above.

- Usernames are trimmed and lowercased. Uniqueness of username and email is
  case-insensitive.
- Wrong password and unknown username return the exact same `401` body with code
  `invalid_credentials`.
- Access tokens are stateless; there is no server-side logout or refresh token.

</details>

<details>
<summary><strong>Links</strong></summary>

`POST /api/v1/links` request fields:

| Field | Type | Rules |
| --- | --- | --- |
| `original_url` | string | Required. `http`/`https` only, max 2048 chars, no embedded username/password. |
| `title` | string \| null | Optional, max 120 chars; trimmed; blank becomes `null`. |
| `custom_alias` | string \| null | Optional; after trimming, matches `^[A-Za-z0-9_-]{3,32}$`; not reserved; globally unique (case-sensitive); blank becomes random code. |
| `expires_at` | ISO 8601 datetime \| null | Optional; must be in the future; naive datetimes are treated as UTC and normalized to UTC. |

`LinkRead` (also returned by `GET`, `PATCH`, and each item in the list):

```json
{
  "id": 1,
  "code": "launch-day",
  "short_url": "http://127.0.0.1:8000/launch-day",
  "original_url": "https://example.com/articles/launch?utm=linktalk",
  "title": "Launch day",
  "click_count": 1,
  "is_active": true,
  "expired": false,
  "expires_at": null,
  "created_at": "...",
  "updated_at": "..."
}
```

`PATCH /api/v1/links/{code}` accepts any subset of `original_url`, `title`,
`is_active`, and `expires_at`. Explicit `null` is rejected for `original_url`
and `is_active`; `title: null` or `expires_at: null` clears the field. The code
itself is immutable and any `code` sent in the body is ignored.

`GET /api/v1/links/{code}/stats`:

```json
{
  "id": 1,
  "code": "launch-day",
  "short_url": "http://127.0.0.1:8000/launch-day",
  "original_url": "https://example.com/articles/launch?utm=linktalk",
  "title": "Launch day",
  "click_count": 2,
  "is_active": true,
  "expired": false,
  "expires_at": null,
  "created_at": "...",
  "last_clicked_at": "...",
  "recent_clicks": [
    { "clicked_at": "...", "referrer": null, "user_agent": "curl/8.5.0" },
    { "clicked_at": "...", "referrer": "https://news.example.com/story", "user_agent": "Mozilla/5.0 ..." }
  ]
}
```

`recent_clicks` is newest-first, capped at 20. Stored referrers are truncated to
1024 characters and user agents to 512. `click_count` counts every successful
`302` redirect, including repeat visits; `no-store` on redirects prevents
browsers/proxies from bypassing tracking via caching.

**Reserved aliases** (case-insensitive) cannot be used as custom aliases:
`api`, `docs`, `redoc`, `openapi`, `openapi.json`, `health`, `static`,
`favicon.ico`, `favicon.svg`, `robots.txt`, `ws`, `r`, `app`, `login`,
`register`, `admin`, `assets`, `well-known`.

**Redirect behavior (`GET /{code}`, root path):**

- `302 Found` with `Location: <original_url>`, `Cache-Control: no-store`, and
  `Referrer-Policy: no-referrer`, and an atomically incremented click count + click record.
- `404 link_not_found` if no link matches (codes are case-sensitive).
- `410 link_inactive` if `is_active` is false.
- `410 link_expired` if `expires_at` is in the past.

Errors are returned as JSON using the standard envelope.

</details>

<details>
<summary><strong>Rooms and members</strong></summary>

`POST /api/v1/rooms` request:

```json
{ "name": "Design crew", "description": "Share work in progress." }
```

- `name`: 2–60 characters after collapsing internal whitespace runs and trimming.
  Uniqueness is case-insensitive, enforced by both the service and a database
  functional unique index (`lower(name)`).
- `description`: optional, max 280 characters; trimmed; blank becomes `null`.

`RoomRead` (returned by create/join/get/update and list items):

```json
{
  "id": 1,
  "name": "Design crew",
  "description": "Share work in progress.",
  "owner": { "id": 1, "username": "ada_lovelace", "created_at": "..." },
  "member_count": 2,
  "is_member": true,
  "role": "member",
  "created_at": "...",
  "updated_at": "..."
}
```

- All authenticated users can list and fetch every room and its member list
  (the room list is public within the workspace). `is_member` and `role`
  (`"owner"`, `"member"`, or `null`) are computed for the requesting user.
- `PATCH /api/v1/rooms/{room_id}` accepts any subset of `name` and `description`;
  `name: null` is rejected; `description: null` clears it. Only the owner may
  update the room. On success, connected members receive a `room_updated` event.
- `POST /api/v1/rooms/{room_id}/join` is idempotent and returns the room. A new
  membership broadcasts `member_joined`. The owner calling join keeps the
  `owner` role.
- `POST /api/v1/rooms/{room_id}/leave` returns `204`. Non-members get
  `403 not_a_member`; owners get `409 owner_cannot_leave` and must delete the
  room instead. Leaving closes that user's sockets in the room with code
  `4003`, broadcasts updated presence, and broadcasts `member_left`.
- `DELETE /api/v1/rooms/{room_id}` deletes messages, memberships, and the room
  in one transaction, sends `room_deleted`, and closes every socket in the room
  with code `4004`. The owner-only restriction returns `403 not_room_owner`.
- `GET /api/v1/rooms/{room_id}/members` returns `[{ "user", "role", "joined_at" }]`
  with the owner first, then members ordered by join time and user id. It is
  visible to any authenticated user.

</details>

<details>
<summary><strong>Messages</strong></summary>

`POST /api/v1/rooms/{room_id}/messages` request:

```json
{ "content": "Hello from LinkTalk!" }
```

- Requires room membership (`403 not_a_member`) and an existing room
  (`404 room_not_found`).
- Content is trimmed, must contain 1–2000 characters after trimming, and must
  not contain NUL (`\x00`) bytes. Multi-line messages are supported. Literal
  markup is allowed and rendered safely as text by the bundled UI.
- Returns `201` with:

```json
{
  "id": 10,
  "room_id": 1,
  "content": "Hello from LinkTalk!",
  "created_at": "...",
  "author": { "id": 1, "username": "ada_lovelace", "created_at": "..." }
}
```

- The same `MessageRead` payload is broadcast as a `message` event to every
  WebSocket connected to the room (including the sender's sockets). The bundled
  UI deduplicates by message id and uses WebSocket sending when connected, REST
  otherwise.

`GET /api/v1/rooms/{room_id}/messages` query parameters:

| Parameter | Default | Rules |
| --- | --- | --- |
| `limit` | `50` | Integer `1–100` |
| `before_id` | unset | Integer ≥ `1`; returns messages with `id < before_id` |

Response:

```json
{
  "items": [ { "id": 11, "...": "oldest first within this page" } ],
  "has_more": true,
  "next_before_id": 11
}
```

The server selects the newest `limit` messages matching `before_id`, then returns
them in chronological order (oldest → newest). When more history exists,
`next_before_id` is the id of the oldest item in the returned page — pass it as
`before_id` to load the next older page. When there is no more history, or the
room is empty, `has_more` is `false` and `next_before_id` is `null`.

</details>

---

## WebSocket protocol

**Endpoint:** `GET /api/v1/ws/rooms/{room_id}` (WebSocket upgrade)

**Authentication** (checked in this priority order):

1. `Authorization: Bearer <token>` header (non-browser clients).
2. Subprotocol pair `["bearer", "<token>"]` via `Sec-WebSocket-Protocol` — the
   bundled browser UI uses this so tokens never appear in URLs or access logs.
   The server selects the `bearer` subprotocol in the handshake.
3. Query parameter `?token=<token>` (quick CLI/debug clients).

The token must decode successfully, refer to an existing account, and that
account must be a member of `room_id`. The server accepts the WebSocket first so
authentication/access failures are reported with explicit close codes.

**Frames:** text frames only, up to 64 KiB of UTF-8 text. Binary frames and
oversized frames receive an `error` event (`invalid_frame` / `frame_too_large`);
the connection stays open after those errors.

### Client → server events

| `type` | Payload example | Behavior |
| --- | --- | --- |
| `message` | `{"type":"message","content":"Hello"}` | Validates/normalizes content like REST, persists it, broadcasts `message` to all room sockets. Invalid content returns `error` with `validation_error` and details; the connection remains open. |
| `typing` | `{"type":"typing","is_typing":true}` | `is_typing` must be a boolean. Broadcasts `typing` to the room excluding the sending socket. |
| `ping` | `{"type":"ping"}` | Replies directly with `pong` and a UTC ISO timestamp. |

Malformed input handling (the socket remains open unless noted):

- Invalid JSON → `error` (`invalid_json`).
- JSON that is not an object → `error` (`invalid_event`).
- Unknown `type` → `error` (`unsupported_event`, includes the unknown type).
- Validation failure → `error` (`validation_error`) with `details: [{field, message, type}]`.
- If a message cannot be persisted because the room was deleted or membership
  was revoked mid-flight, the server sends an `error` event and closes with
  `4404` / `4403` respectively.

### Server → client events

All events use the envelope `{"type": "<event>", "data": {...}}`.

| `type` | `data` | When / recipients |
| --- | --- | --- |
| `connected` | `{"room_id", "user", "online_users"}` | Sent once to a newly connected socket after registration. `online_users` lists unique online users in the room. |
| `presence` | `{"room_id", "online_users"}` | Sent to all sockets in the room when someone connects or disconnects. Online users are deduplicated per user (multiple tabs count once) and sorted by username. |
| `message` | `MessageRead` | Sent to all sockets in the room when a message is persisted via WebSocket or REST. |
| `typing` | `{"room_id", "user", "is_typing"}` | Sent to room sockets other than the sending socket. |
| `pong` | `{"timestamp"}` | Direct reply to `ping` (UTC ISO 8601). |
| `error` | `{"code", "message", "details"?}` | Direct reply for invalid events/frames or failed persistence. |
| `room_updated` | `{"id", "name", "description", "updated_at"}` | Broadcast to room sockets after the owner updates the room. |
| `room_deleted` | `{"room_id"}` | Sent to all sockets in the room immediately before they are closed with `4004`. |
| `member_joined` | `{"room_id", "member_count", "user"}` | Broadcast when a user newly joins the room (idempotent re-joins do not broadcast). |
| `member_left` | `{"room_id", "member_count", "user"}` | Broadcast to remaining sockets after a member leaves via REST. |

`user` objects always use the public shape
`{"id", "username", "created_at"}` — never email or password hashes.

### Close codes

| Code | Meaning | Typical trigger |
| --- | --- | --- |
| `1000` | Normal closure | Client closes intentionally (switching rooms, page hide, logout). |
| `4401` | Unauthorized | Missing, malformed, forged, or expired token; deleted account. The UI expires the session. |
| `4403` | Forbidden | Authenticated user is not a member of the room. |
| `4404` | Room not found | Room does not exist (or was deleted before connecting). |
| `4004` | Room deleted | Owner deleted the room; a `room_deleted` event precedes the close. |
| `4003` | Removed / left | Member left the room; their open sockets are closed. |

### WebSocket quick check with Python

Using the optional [`websockets`](https://websockets.readthedocs.io/) package for a
manual smoke test (not a project dependency):

```python
import asyncio, json
from websockets.asyncio.client import connect

ROOM_ID = 1
TOKEN = "<access_token>"

async def main():
    url = f"ws://127.0.0.1:8000/api/v1/ws/rooms/{ROOM_ID}"
    # Browser-style auth via subprotocol pair; or append ?token=<TOKEN>
    async with connect(url, subprotocols=["bearer", TOKEN]) as ws:
        print(json.loads(await ws.recv()))        # connected
        print(json.loads(await ws.recv()))        # presence
        await ws.send(json.dumps({"type": "message", "content": "Hello over WS"}))
        print(json.loads(await ws.recv()))        # message
        await ws.send(json.dumps({"type": "ping"}))
        print(json.loads(await ws.recv()))        # pong

asyncio.run(main())
```

---

## Frontend architecture

The frontend is served directly by FastAPI from `app/static/`:

| File | Purpose |
| --- | --- |
| `index.html` | Semantic page shell: auth screen, app workspace (Links and Chat views), link details `<dialog>`, confirm `<dialog>`, toast region. |
| `styles.css` | Complete dark design system: custom properties, responsive grid, cards, forms, modals, chat panes, typing indicator, toasts, reduced-motion support. |
| `app.js` | All client logic in one IIFE: session persistence, REST wrapper, link/analytics UI, room/member/message rendering, WebSocket client with reconnect, event bindings, and boot sequence. |
| `favicon.svg` | Inline SVG favicon. |

Key behaviors:

- **No build step, no CDN, no external requests:** open the page and it works
  offline from the FastAPI server.
- **XSS-safe rendering:** user content (`username`, room names/descriptions,
  messages, URLs, titles, click metadata) is inserted with `textContent` and DOM
  nodes instead of `innerHTML`.
- **WebSocket lifecycle:** connects to
  `ws(s)://<host>/api/v1/ws/rooms/<id>` with subprotocols `["bearer", token]`.
  On unexpected close it re-fetches room details, refreshes history and members,
  and reconnects using exponential backoff (`1s, 2s, 4s, 8s, 12s` cap + jitter).
  Close code `4401` expires the session; `4403`/`4404` refresh rooms; `4004`
  removes the active room; `4003` clears membership state. The `online` event and
  manual refresh also recover the connection.
- **Typing throttle:** sends `typing: true` once per composition burst and resets
  it after ~2.2 s of inactivity or on send/blur, using `typing: false`.
- **Messages:** deduplicated by id, grouped by day with date dividers, rendered
  with "You" for the current user, unread badge increments when a message arrives
  while viewing Links, and older history loads with scroll-position preservation.
- **Links modal:** loads live analytics, edits only changed fields via PATCH
  (diff against the initial values), and deletes with a confirmation dialog.
- **Accessibility:** skip link, labeled form fields, focus-visible styles,
  `aria-live` regions for toasts/log/typing, dialog labels, and `prefers-reduced-motion`
  handling.

---

## Project structure

```text
linktalk/
├── app/
│   ├── main.py                  # App factory, lifespan, middleware, static + redirect wiring
│   ├── api/
│   │   ├── deps.py              # DB session, settings, Bearer auth dependency
│   │   ├── router.py            # Aggregates /api/v1 routers
│   │   └── routes/
│   │       ├── auth.py          # /api/v1/auth/*
│   │       ├── health.py        # /api/v1/health
│   │       ├── links.py         # /api/v1/links/*
│   │       ├── rooms.py         # /api/v1/rooms/* (+ REST → WS broadcasts)
│   │       ├── messages.py      # /api/v1/rooms/{id}/messages
│   │       ├── ws.py            # WebSocket endpoint & event loop
│   │       └── redirect.py      # Public GET /{code} redirect + click tracking
│   ├── core/
│   │   ├── config.py            # Pydantic Settings (LINKTALK_* env vars)
│   │   ├── exceptions.py        # Domain errors + unified JSON error envelope
│   │   └── security.py          # Argon2id hashing + JWT encode/decode
│   ├── db/
│   │   ├── base.py              # Declarative Base, UTC datetime type, utcnow
│   │   └── session.py           # Async engine/session factory, create_all init
│   ├── models/                  # SQLAlchemy models: User, Link, Click, Room, RoomMember, Message
│   ├── realtime/
│   │   └── manager.py           # ConnectionManager, per-socket locks, presence, close helpers
│   ├── schemas/                 # Pydantic request/response models
│   ├── services/                # Business logic: auth, links, chat
│   └── static/                  # Vanilla SPA (index.html, styles.css, app.js, favicon.svg)
├── tests/
│   ├── conftest.py              # Temp SQLite DB + TestClient fixtures per test
│   ├── utils.py                 # Shared test helpers
│   ├── test_config.py           # Settings validation + security unit tests
│   ├── test_auth.py             # Register/login/me, hashing, tokens
│   ├── test_links.py            # Link CRUD, aliases, validation, redirects, analytics
│   ├── test_rooms.py            # Room lifecycle, membership, permissions
│   ├── test_messages.py         # History, pagination, validation, isolation
│   ├── test_websocket.py        # WS auth, presence, typing, fan-out, close codes
│   └── test_health_and_errors.py# Health, SPA/static, docs, errors, headers
├── .dockerignore
├── .env.example
├── .gitignore
├── .python-version
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── uv.lock
└── README.md
```

### Request flow

```text
Browser SPA / API client
        │  REST (Bearer JWT)                WebSocket (subprotocol / header / query token)
        ▼                                          ▼
 FastAPI routes ──► services ──► async SQLAlchemy session ──► SQLite / PostgreSQL
        │                                          │
        │  REST mutations in rooms/messages        │
        └──────────────► ConnectionManager ◄───────┘  (presence, fan-out, room closures)
                              │
                              ▼
                 Connected room WebSocket clients
```

REST endpoints that change room state (`room_updated`, `room_deleted`,
`member_joined`, `member_left`) or persist REST messages broadcast through the
same `ConnectionManager` instance, so REST and WebSocket clients stay in sync.

---

## Data model

| Table | Key columns | Notes |
| --- | --- | --- |
| `users` | `id`, `username` (unique, indexed), `email` (unique, indexed), `hashed_password`, `created_at` | Argon2id hashes; usernames/emails normalized to lowercase. |
| `links` | `id`, `code` (unique, indexed), `original_url`, `title`, `owner_id` → `users.id`, `click_count`, `is_active`, `expires_at`, `created_at`, `updated_at` | Owned by one user; code max 32 chars; click count has server default `0`. |
| `clicks` | `id`, `link_id` → `links.id` (indexed), `clicked_at`, `referrer`, `user_agent` | One row per redirect; referrer/user-agent truncated. |
| `rooms` | `id`, `name`, `description`, `owner_id` → `users.id`, `created_at`, `updated_at` | Functional unique index `uq_rooms_name_lower` on `lower(name)` for case-insensitive uniqueness. |
| `room_members` | composite PK (`room_id`, `user_id`), `role` (`owner`/`member`), `joined_at` | Owner is enrolled automatically at room creation; Owners cannot leave. |
| `messages` | `id`, `room_id` → `rooms.id`, `author_id` → `users.id`, `content`, `created_at` | Composite index `(room_id, id)` for history pagination. |

- Timestamps are stored as UTC and serialized as timezone-aware ISO 8601 strings
  on both SQLite (custom `UTCDateTime` type) and PostgreSQL (`TIMESTAMPTZ`).
- Deleting a link cascades to its clicks; deleting a room removes messages and
  memberships explicitly inside the service transaction for portability.

---

## Testing

The repository ships with **103 automated tests** organized by feature.

```bash
cd linktalk
uv run pytest -q                 # full suite
uv run pytest tests/test_websocket.py -q   # realtime + close codes
uv run pytest tests/test_links.py -q       # shortener + analytics
uv run python -m compileall -q app tests   # optional syntax check
```

What the suite covers:

- **Configuration & security:** production rejects the default secret, URL/CORS
  parsing, numeric bounds, Argon2id hashing (salted, verifies correctly, rejects
  malformed hashes), JWT round-trip, tampering, expiry, wrong issuer/type/subject.
- **Auth:** registration normalization, whitespace/case-insensitive duplicates,
  Argon2id persistence verified directly in SQLite, validation bounds, login
  success/failure with identical error bodies, `/me` with missing/malformed/
  tampered/expired/forged/orphaned tokens.
- **Links:** auth requirements, random and custom aliases, alias/URL/title/expiry
  validation, reserved aliases, duplicate conflicts across users, ownership
  isolation, partial updates (including explicit-null rejection and clearing
  optional fields), deletion, cursor-free page pagination, redirect behavior,
  `410` for inactive/expired links with revival, atomic click tracking, metadata
  truncation, 20-click cap, and `public_base_url` overrides.
- **Rooms:** auth, normalization, validation, case-insensitive unique names,
  listing/pagination for members and visitors, idempotent join, owner can't
  leave, leave/rejoin access changes, owner-first member ordering, owner-only
  update/delete, name reuse after deletion, and public discoverability.
- **Messages:** auth, membership enforcement on read/write, persistence and
  chronological ordering, validation (empty/whitespace/NUL/overlong/types),
  multiline and boundary-length content, cursor pagination across pages, empty
  pages, query validation, and per-room isolation.
- **WebSocket:** query/header/subprotocol auth and precedence, invalid/expired/
  forged/orphaned tokens, non-member and missing-room close codes, `connected`
  and `presence` handshake, deduplicated multi-tab presence, typing events,
  ping/pong, WebSocket and REST message fan-out with shared payloads, error
  events that keep the connection alive (malformed JSON, non-object JSON, unknown
  events, validation errors, binary frames, oversized frames), room updates and
  owner-only permissions, join/leave events with `4003`, presence on leave,
  room deletion `room_deleted` + `4004` for all sockets, and owner-cannot-leave.
- **Health/errors/static:** health JSON, SPA + static asset content types and
  cache headers, OpenAPI paths, security/request-id headers, CORS/preflight,
  404/405/401 envelopes, validation error details shape, and unknown short code
  JSON 404.

Test infrastructure (`tests/conftest.py`) gives every test its own temporary
SQLite file and a fresh `TestClient` used as a context manager so app lifespan
startup runs `create_all`. Tests never touch a developer database or the network.

---

## Docker and PostgreSQL

A slim single-stage image built on the official `uv` Python base and a Compose
stack with PostgreSQL are included.

### Compose (app + PostgreSQL)

```bash
cd linktalk

# Generate a strong secret and place it in a local .env file
cat > .env <<EOF
LINKTALK_SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
# Optional overrides:
# LINKTALK_PUBLIC_BASE_URL=https://links.example.com
# LINKTALK_PORT=8000
EOF

docker compose up --build
```

- App: http://localhost:8000/ (docs at `/docs`)
- PostgreSQL 16 is available only to the app container on the internal Compose
  network and stores data in the named volume `linktalk_pgdata`.
- The stack runs the app in `LINKTALK_ENVIRONMENT=production`, so the secret must
  be set and must not be the development default (Compose fails fast if
  `LINKTALK_SECRET_KEY` is missing).
- The app container runs as a non-root user and includes a `HEALTHCHECK` against
  `/api/v1/health`.
- Set `LINKTALK_PUBLIC_BASE_URL` to your public origin in production so generated
  short URLs do not depend on the request's Host header.

Useful commands:

```bash
docker compose logs -f app
docker compose down            # stop (keeps database volume)
docker compose down -v         # stop and delete the PostgreSQL volume
```

### Standalone image (SQLite by default)

```bash
docker build -t linktalk:local .

docker run --rm -p 8000:8000 \
  -e LINKTALK_ENVIRONMENT=development \
  -v linktalk_data:/app/data \
  linktalk:local
```

By default the container's SQLite file is created at `/app/data/linktalk.db`, so
the mounted volume preserves accounts, links, and chat history. Override
`LINKTALK_DATABASE_URL` to use an external database instead.

---

## Production notes and limitations

LinkTalk is designed as a complete, well-tested reference application, and a few
architectural boundaries are called out here intentionally:

- **Schema management:** tables are created at startup with
  `Base.metadata.create_all`. This is convenient for getting started and for
  tests, but it does not perform schema migrations. For evolving production
  schemas, introduce Alembic (or another migration tool) and run migrations as a
  deployment step.
- **Single-process realtime fan-out:** `ConnectionManager` keeps socket
  registrations in memory. With multiple Uvicorn workers or replicas, users
  connected to different workers will not receive each other's broadcasts, and
  REST-triggered broadcasts only reach sockets on the same process. Run a single
  worker by default; to scale horizontally, add a shared pub/sub backplane
  (e.g. Redis) plus sticky sessions or a broker relay. The rest of the app is
  otherwise stateless and horizontally scalable.
- **Database choice:** SQLite (`aiosqlite`) is the zero-config default for local
  development and demos. Use PostgreSQL (`asyncpg`) for concurrent production
  workloads.
- **Authentication model:** access tokens are stateless JWTs with a configurable
  lifetime; there is no refresh-token flow, server-side revocation list, or
  password-reset/email-verification workflow yet. Logging out is a client-side
  token removal. Rotating `LINKTALK_SECRET_KEY` invalidates all existing tokens.
- **No built-in rate limiting or abuse protection:** place the app behind a
  reverse proxy/WAF or add a rate limiter for login, registration, and message
  endpoints. Redirect click tracking writes one row per request; cap or sample
  at the edge for very high-traffic links.
- **CORS:** defaults to `*` for developer convenience. Set
  `LINKTALK_CORS_ORIGINS` to an explicit comma-separated allowlist in
  production. The SPA itself is same-origin, so CORS only matters for separate
  browser clients.
- **Transport security:** terminate HTTPS/TLS at your proxy and use `wss://` in
  production. Set `LINKTALK_PUBLIC_BASE_URL` to the public HTTPS origin. The UI
  automatically selects `ws:` or `wss:` from the page's protocol.
- **Content handling:** messages are stored as plain text in the database at
  rest; there is no end-to-end encryption or attachment support. The bundled UI
  escapes all user content by construction, but API consumers must treat message
  content as untrusted text.
- **Expression of room visibility:** all rooms are discoverable by any
  authenticated user; private/invite-only rooms are not implemented. Member
  lists are likewise visible to all authenticated users.
- **Process-local timers:** typing indicators are ephemeral UI state driven by
  client events with a server-side broadcast; there is no server-side typing
  timeout or moderation.
