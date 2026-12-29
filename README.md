# CampusConnect Backend

Flask + Supabase REST API for CampusConnect events and registrations.
Open CORS is enabled for all origins (`*`) and no authentication/authorization is enforced.

## Project Structure

```text
campusconnect/
├── .gitignore
├── Procfile                  # Gunicorn start command (when deployed from repo root)
├── README.md
├── render.yaml
├── requirements.txt          # Delegates to backend/requirements.txt
└── backend/
    ├── .env.example          # Environment variable template (do not commit .env)
    ├── app.py                # Flask application and API endpoints
    ├── Procfile              # Gunicorn start command
    └── requirements.txt      # Python dependencies
```

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Health check (`{"status": "ok"}`) |
| `GET` | `/` | Simple HTML list of users |
| `GET` | `/api/events` | Browse events (optional `?status=&organizer=` or `?organizer_id=`) |
| `GET` | `/api/events/<event_id>` | Event details with `registered_count` |
| `POST` | `/api/registrations` | Register user for event (`{"user_at", "event_at"}` or `user_id`/`event_id`), returns `201` or `409` |
| `GET` | `/api/me/registrations` | User's registrations (`?user_at=<uuid>`, `?user_id=<uuid>`, or `X-User-Id` header) |
| `GET` | `/api/events/<event_id>/registrations` | Attendee list for an event |

### Database Schema

Matches the Supabase tables directly:

- `user` (`id` uuid, `email` text, `role` text)
- `events` (`id` uuid, `organizer` uuid, `title` text, `capacity` int2, `status` text)
- `registrations` (`id` text, `user_at` uuid, `event_at` uuid, `created_at` timestamptz)

## Local Setup

1. Create and activate a virtual environment, then install dependencies:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r backend/requirements.txt
   ```
2. Copy `backend/.env.example` to `backend/.env` and fill in your Supabase credentials:
   - `SUPABASE_URL`
   - `SUPABASE_PUBLISHABLE_KEY`
3. Run the server:
   ```powershell
   python backend/app.py
   ```
   (Set `FLASK_DEBUG=true` in `backend/.env` if you want Flask auto-reload locally.)

## Upload to GitHub

1. Create a new empty repository on GitHub.
2. From the project root:
   ```powershell
   git init
   git status          # Confirm backend/.env and venv/ are NOT listed
   git add .
   git commit -m "Prepare CampusConnect backend for Render deployment"
   git branch -M main
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```

## Deploy to Render

### Option A: Render Blueprint (recommended)
1. Push this repo to GitHub.
2. In Render, click **New +** → **Blueprint** and select your repository.
3. Render automatically reads `render.yaml` (`rootDir: backend`, build command, gunicorn start command, `/health` check).
4. Enter values for `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` when prompted, then deploy.

### Option B: Manual Web Service
1. In Render, click **New +** → **Web Service** and connect your GitHub repo.
2. Configure:
   - **Runtime**: Python
   - **Root Directory**: `backend`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app --bind 0.0.0.0:$PORT`
   - **Health Check Path**: `/health`
3. Under **Environment**, add:
   - `SUPABASE_URL`
   - `SUPABASE_PUBLISHABLE_KEY`
4. Click **Create Web Service**.
