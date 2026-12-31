import os
from datetime import datetime, timezone
from uuid import UUID, uuid4

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from markupsafe import escape
from postgrest import APIError
from supabase import Client, create_client

# Load environment variables from backend/.env regardless of cwd
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

app = Flask(__name__)

# Enable CORS for all routes and origins (no auth/authorization required)
CORS(app, resources={r"/*": {"origins": "*"}})

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError(
        "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be set in backend/.env"
    )

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# Supabase schema:
#   users(id uuid, email text, role text)
#   events(id uuid, organizer_id uuid, title text, capacity int4, status text)
#   registrations(id uuid, user_id uuid, event_id uuid, created_at timestamptz)
USERS_TABLE = "users"
EVENTS_TABLE = "events"
REGISTRATIONS_TABLE = "registrations"


def is_valid_uuid(value: str) -> bool:
    try:
        UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def api_error_response(error: APIError):
    code = getattr(error, "code", None)
    message = getattr(error, "message", str(error))
    if code == "23505":
        return jsonify({"error": message}), 409
    if code in ("23503", "23502"):
        return jsonify({"error": message}), 400
    if code == "22P02":
        return jsonify({"error": "Invalid input syntax", "details": message}), 400
    if code == "42501":
        return jsonify({"error": message, "code": code}), 403
    return jsonify({"error": message}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


@app.route("/", methods=["GET"])
def index():
    try:
        response = supabase.table(USERS_TABLE).select("*").execute()
    except APIError as error:
        return f"<p>Error loading users: {escape(error.message)}</p>", 500

    users = response.data or []
    items = "".join(f"<li>{escape(user.get('email', ''))}</li>" for user in users)
    return f"<h1>Users</h1><ul>{items}</ul>"


# ---------------------------------------------------------------------------
# GET /api/events — Browse events
# Optional query params: ?status=<text>&organizer_id=<uuid>
# ---------------------------------------------------------------------------
@app.route("/api/events", methods=["GET"])
def list_events():
    status = request.args.get("status")
    organizer_id = request.args.get("organizer_id") or request.args.get("organizer")

    if organizer_id and not is_valid_uuid(organizer_id):
        return jsonify({"error": "organizer_id must be a valid UUID"}), 400

    try:
        query = supabase.table(EVENTS_TABLE).select(
            "id, organizer_id, title, capacity, status"
        )
        if status:
            query = query.eq("status", status)
        if organizer_id:
            query = query.eq("organizer_id", organizer_id)
        response = query.execute()
    except APIError as error:
        return api_error_response(error)

    return jsonify(response.data or []), 200


# ---------------------------------------------------------------------------
# GET /api/events/<event_id> — Event details
# ---------------------------------------------------------------------------
@app.route("/api/events/<event_id>", methods=["GET"])
def get_event(event_id: str):
    if not is_valid_uuid(event_id):
        return jsonify({"error": "event_id must be a valid UUID"}), 400

    try:
        event_res = (
            supabase.table(EVENTS_TABLE)
            .select("id, organizer_id, title, capacity, status")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not event_res.data:
            return jsonify({"error": "Event not found"}), 404

        count_res = (
            supabase.table(REGISTRATIONS_TABLE)
            .select("id", count="exact")
            .eq("event_id", event_id)
            .execute()
        )
        registered_count = (
            count_res.count if count_res.count is not None else len(count_res.data or [])
        )
    except APIError as error:
        return api_error_response(error)

    event = dict(event_res.data[0])
    event["registered_count"] = registered_count
    return jsonify(event), 200


# ---------------------------------------------------------------------------
# POST /api/registrations — Create registration (201 or 409)
# Body: { "user_id": "<uuid>", "event_id": "<uuid>" }
# ---------------------------------------------------------------------------
@app.route("/api/registrations", methods=["POST"])
def create_registration():
    payload = request.get_json(silent=True) or {}
    user_id = payload.get("user_id") or payload.get("user_at")
    event_id = payload.get("event_id") or payload.get("event_at")

    if not user_id or not event_id:
        return jsonify({"error": "user_id and event_id are required"}), 400

    if not is_valid_uuid(user_id) or not is_valid_uuid(event_id):
        return jsonify({"error": "user_id and event_id must be valid UUIDs"}), 400

    try:
        event_res = (
            supabase.table(EVENTS_TABLE)
            .select("id, organizer_id, title, capacity, status")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not event_res.data:
            return jsonify({"error": "Event not found"}), 404

        event = event_res.data[0]
        if str(event.get("status", "")).strip().lower() in (
            "closed",
            "cancelled",
            "canceled",
            "completed",
            "ended",
        ):
            return jsonify({"error": "Event is closed and not accepting registrations"}), 409

        existing_res = (
            supabase.table(REGISTRATIONS_TABLE)
            .select("id")
            .eq("user_id", user_id)
            .eq("event_id", event_id)
            .limit(1)
            .execute()
        )
        if existing_res.data:
            return jsonify({"error": "User is already registered for this event"}), 409

        capacity = event.get("capacity")
        if capacity is not None:
            count_res = (
                supabase.table(REGISTRATIONS_TABLE)
                .select("id", count="exact")
                .eq("event_id", event_id)
                .execute()
            )
            current_count = (
                count_res.count if count_res.count is not None else len(count_res.data or [])
            )
            if current_count >= capacity:
                return jsonify({"error": "Event is at full capacity"}), 409

        new_row = {
            "id": str(uuid4()),
            "user_id": user_id,
            "event_id": event_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        insert_res = (
            supabase.table(REGISTRATIONS_TABLE)
            .insert(new_row)
            .execute()
        )
    except APIError as error:
        return api_error_response(error)

    created = insert_res.data[0] if insert_res.data else new_row
    return jsonify(created), 201


# ---------------------------------------------------------------------------
# GET /api/me/registrations — Current user's registrations (no auth)
# Pass ?user_id=<uuid> or X-User-Id header
# ---------------------------------------------------------------------------
@app.route("/api/me/registrations", methods=["GET"])
def get_my_registrations():
    user_id = (
        request.args.get("user_id")
        or request.args.get("user_at")
        or request.headers.get("X-User-Id")
    )

    if not user_id:
        return (
            jsonify(
                {
                    "error": (
                        "user_id is required. Pass ?user_id=<uuid> "
                        "or X-User-Id header."
                    )
                }
            ),
            400,
        )

    if not is_valid_uuid(user_id):
        return jsonify({"error": "user_id must be a valid UUID"}), 400

    try:
        reg_res = (
            supabase.table(REGISTRATIONS_TABLE)
            .select("id, user_id, event_id, created_at")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        rows = reg_res.data or []

        event_ids = list({r["event_id"] for r in rows if r.get("event_id")})
        events_by_id: dict[str, dict] = {}
        if event_ids:
            events_res = (
                supabase.table(EVENTS_TABLE)
                .select("id, organizer_id, title, capacity, status")
                .in_("id", event_ids)
                .execute()
            )
            for ev in events_res.data or []:
                events_by_id[ev["id"]] = ev
    except APIError as error:
        return api_error_response(error)

    result = []
    for row in rows:
        item = dict(row)
        ev = events_by_id.get(row.get("event_id"))
        if ev is not None:
            item["event"] = ev
        result.append(item)

    return jsonify(result), 200


# ---------------------------------------------------------------------------
# GET /api/events/<event_id>/registrations — Attendee list (no auth)
# ---------------------------------------------------------------------------
@app.route("/api/events/<event_id>/registrations", methods=["GET"])
def get_event_registrations(event_id: str):
    if not is_valid_uuid(event_id):
        return jsonify({"error": "event_id must be a valid UUID"}), 400

    try:
        event_res = (
            supabase.table(EVENTS_TABLE)
            .select("id")
            .eq("id", event_id)
            .limit(1)
            .execute()
        )
        if not event_res.data:
            return jsonify({"error": "Event not found"}), 404

        reg_res = (
            supabase.table(REGISTRATIONS_TABLE)
            .select("id, user_id, event_id, created_at")
            .eq("event_id", event_id)
            .order("created_at", desc=False)
            .execute()
        )
        rows = reg_res.data or []

        user_ids = list({r["user_id"] for r in rows if r.get("user_id")})
        users_by_id: dict[str, dict] = {}
        if user_ids:
            users_res = (
                supabase.table(USERS_TABLE)
                .select("id, email, role")
                .in_("id", user_ids)
                .execute()
            )
            for u in users_res.data or []:
                users_by_id[u["id"]] = u
    except APIError as error:
        return api_error_response(error)

    result = []
    for row in rows:
        item = dict(row)
        u = users_by_id.get(row.get("user_id"))
        if u is not None:
            item["user"] = u
        result.append(item)

    return jsonify(result), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
