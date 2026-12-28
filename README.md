# Harry's Vault — AWS S3 + PostgreSQL (RDS)

A simple, modern cloud document storage web app built with **FastAPI**, **PostgreSQL (AWS RDS)**, **Amazon S3**, and vanilla **HTML/CSS/JavaScript**, packaged to run cleanly with **Docker** and **Docker Compose**.

> **Note:** This version intentionally has **no login, registration, or authentication** and opens directly to the dashboard. It is intended for local development and controlled testing only—do **not** expose it publicly without adding authentication and access controls.

---

## Project Overview

Harry's Vault lets you upload, search, filter, inspect, download, and delete documents using:

- **FastAPI** for REST APIs and serving the web dashboard.
- **AWS RDS (PostgreSQL)** via SQLAlchemy + Psycopg 3 for document metadata (database and `documents` table are created automatically on startup when the DB user has `CREATEDB`).
- **Amazon S3** via Boto3 for private file storage (no public bucket/object ACLs, `AES256` server-side encryption, short-lived pre-signed download URLs).
- **HTML / CSS / JavaScript** for a responsive dashboard with drag-and-drop uploads, real-time upload progress bars, live service health indicators, and toast notifications.

### Features

- Dashboard cards showing total documents, storage used, recent uploads (last 7 days), and active file types.
- Drag-and-drop upload supporting `PDF`, `PNG`, `JPG`, `JPEG`, `DOCX`, and `TXT` files with extension, MIME type, content-signature, and max size validation.
- Real upload progress bars and success/error toast notifications.
- Search by filename, filter by file type, sort by newest/oldest/name/size.
- View full metadata details (including copyable private S3 object key).
- Download files via temporary S3 pre-signed URLs (default: 5 minutes).
- Delete files from both Amazon S3 and PostgreSQL (keeps the DB record if S3 deletion fails).
- Live PostgreSQL (RDS) and S3 health checks at `/api/health`.

---

## Project Structure

```text
document-vault/
│
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI app, startup init, /, /api/health
│   ├── config.py            # Environment settings (Pydantic Settings)
│   ├── database.py          # SQLAlchemy engine, sessions, init_db, health check
│   ├── models.py            # documents table ORM model
│   ├── schemas.py           # Pydantic API schemas
│   ├── routes/
│   │   ├── __init__.py
│   │   └── documents.py     # Upload, list, details, download, delete APIs
│   ├── services/
│   │   ├── __init__.py
│   │   └── s3_service.py    # Boto3 private S3 operations
│   └── templates/
│       └── index.html       # Dashboard template
│
├── static/
│   ├── css/style.css        # Responsive dashboard styles
│   └── js/app.js            # Frontend logic & XHR upload progress
│
├── Dockerfile               # Production-slim Python 3.12 non-root image
├── docker-compose.yml       # Runs app container using .env (external RDS + S3)
├── .dockerignore            # Keeps .env, .venv, and caches out of the image
├── .env.example             # Environment variable template
├── .gitignore               # Ignores .env, .venv, caches, and logs
├── requirements.txt         # Python dependencies
└── README.md
```

---

## Prerequisites

- **Docker Engine** and **Docker Compose v2** (e.g. Docker Desktop on Windows/macOS, or Docker CE on Linux).
- **AWS RDS PostgreSQL** instance:
  - DB user with `CREATEDB` privilege (the app creates the database automatically if missing; or pre-create it e.g. `document_vault`).
  - Security group allowing inbound TCP port `5432` from the host running Docker.
- **Private Amazon S3 bucket**:
  - **Block all public access** enabled and **ACLs disabled**.
  - Default encryption enabled (SSE-S3).
- **IAM credentials** (user access key or role) with least-privilege access to that bucket (policy below).

---

## IAM Permissions Required

Attach this policy to the IAM user whose credentials you place in `.env` (replace `YOUR_BUCKET_NAME` with your actual bucket name):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "DocumentVaultBucketHealthCheck",
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME"
    },
    {
      "Sid": "DocumentVaultObjectOperations",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:GetObject",
        "s3:DeleteObject"
      ],
      "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME/documents/*"
    }
  ]
}
```

---

## Installation & Running via Docker

`docker-compose.yml` starts **only the Harry's Vault app container**—it does **not** spin up a local database container, because PostgreSQL runs on **AWS RDS** and files are stored in **Amazon S3**.

### 1. Clone / open the project folder

```bash
cd "document vault"
```

### 2. Create your `.env` file

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**

```bash
cp .env.example .env
```

Edit `.env` with your **AWS RDS** and **Amazon S3** values:

```env
APP_NAME=Harry's Vault
APP_ENV=production
APP_HOST=0.0.0.0
APP_PORT=8000

DATABASE_URL=postgresql+psycopg://vault_user:YOUR_PASSWORD@your-rds-endpoint.rds.amazonaws.com:5432/document_vault?sslmode=require

AWS_ACCESS_KEY_ID=YOUR_ACCESS_KEY_ID
AWS_SECRET_ACCESS_KEY=YOUR_SECRET_ACCESS_KEY
AWS_DEFAULT_REGION=ap-south-1
S3_BUCKET_NAME=your-private-bucket-name

MAX_UPLOAD_SIZE_MB=20
PRESIGNED_URL_EXPIRY_SECONDS=300
```

> **Security:** `.env` is excluded by both `.gitignore` and `.dockerignore`. It is never baked into the Docker image—Docker Compose injects it at runtime using `env_file`.

### 3. Build and start with Docker Compose

```bash
docker compose up --build -d
```

### 4. Verify it is running

```bash
docker compose ps
docker compose logs -f
```

Open in your browser:

- **Dashboard:** [http://localhost:8000](http://localhost:8000)
- **Swagger API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health Check:** [http://localhost:8000/api/health](http://localhost:8000/api/health)

When configured correctly, `/api/health` returns HTTP `200` with:

```json
{
  "status": "healthy",
  "database": "connected",
  "s3": "connected"
}
```

### 5. Common Docker commands

| Action | Command |
| --- | --- |
| Stop container | `docker compose down` |
| Rebuild after code changes | `docker compose up --build -d` |
| Restart after editing `.env` | `docker compose up -d --force-recreate` |
| View live logs | `docker compose logs -f harrys-vault` |
| Check container health | `docker inspect --format='{{.State.Health.Status}}' harrys-vault` |

### Alternative: Build & Run with `docker` directly

```bash
docker build -t harrys-vault .
docker run -d --name harrys-vault --env-file .env -p 8000:8000 --restart unless-stopped harrys-vault
```

---

## Running Without Docker (Optional Local Dev)

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

---

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Checks app, AWS RDS PostgreSQL, and S3 bucket connectivity (`200` healthy / `503` degraded). |
| `POST` | `/api/documents/upload` | Uploads a document (`multipart/form-data`, field `file`) to private S3 and saves metadata in RDS. |
| `GET` | `/api/documents` | Lists documents with optional `search`, `file_type`, `sort`, and `limit` query params + dashboard summary. |
| `GET` | `/api/documents/{id}` | Returns metadata details for a single document. |
| `GET` | `/api/documents/{id}/download` | Generates a short-lived pre-signed Amazon S3 download URL. |
| `DELETE` | `/api/documents/{id}` | Deletes the object from S3 and removes its metadata record from RDS. |

### Database Table (`documents`)

Both the database (if missing and the user has `CREATEDB`) and the `documents` table are created automatically when the container starts:

| Column | Type | Description |
| --- | --- | --- |
| `id` | `INTEGER` | Primary key (auto-increment) |
| `filename` | `VARCHAR(255)` | Original sanitized filename (indexed) |
| `s3_key` | `VARCHAR(512)` | Unique private S3 object key (indexed) |
| `content_type` | `VARCHAR(127)` | Validated MIME type |
| `file_size` | `BIGINT` | File size in bytes |
| `uploaded_at` | `TIMESTAMPTZ` | UTC upload timestamp |

---

## Troubleshooting

| Issue | Likely Cause | Fix |
| --- | --- | --- |
| `env file .env not found` | `.env` not created yet | Copy `.env.example` to `.env` and fill in your RDS & S3 values. |
| `database: unavailable` | RDS security group, host, or credentials | Allow inbound port `5432` on the RDS security group; confirm `DATABASE_URL` and `?sslmode=require`. |
| `s3: error:403` | Missing IAM permission or wrong bucket | Verify `S3_BUCKET_NAME` and attach the least-privilege IAM policy above. |
| `s3: error:404` | Bucket missing or wrong region | Confirm `S3_BUCKET_NAME` and `AWS_DEFAULT_REGION` match the bucket in AWS Console. |
| Container shows `unhealthy` | `/api/health` returned `503` | Run `docker compose logs` and open `/api/health` to see whether RDS or S3 failed. |
| `.env` changes not applied | Container still has old env vars | Run `docker compose up -d --force-recreate`. |
| `SignatureDoesNotMatch` on download | Region mismatch or clock skew | Match `AWS_DEFAULT_REGION` to the bucket region and sync host clock via NTP. |
| Port `8000` already in use | Another process is bound to `8000` | Change `APP_PORT` in `.env` (e.g. `8080`) and restart with `docker compose up -d`. |

---

## Security Reminder

- Keep your S3 bucket strictly private (**Block all public access** enabled).
- Never hardcode credentials or commit `.env` to Git.
- Add authentication/authorization, HTTPS/TLS, and rate limiting before exposing this application publicly.
