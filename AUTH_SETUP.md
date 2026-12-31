# REE Authentication Setup

## Start the application

From PowerShell in the project folder:

```powershell
.\start_ree.ps1
```

The landing page opens at `http://127.0.0.1:8502`. FastAPI runs at `http://127.0.0.1:8000`.

The project venv was rebuilt with Python 3.12.10 at `C:\Program Files\Python312`. The former venv files are retained under `venv.invalid-20261230` and `venv.refresh-failed-20261230`; do not use those old folders. `start_ree.ps1` checks that Python candidates actually run, skips dead Windows Store aliases, checks both per-user and machine Python registrations, and can refresh the project venv from the existing `requirements.txt` if the interpreter link becomes stale again. It then runs `pip check` before starting services.

## Create the first administrator

The database migration keeps the old `workspace_profile` row and does not infer any role from its job title. Create the first admin explicitly from a local PowerShell session:

```powershell
.\venv\Scripts\python.exe -m backend.auth_setup create-admin
```

The command prompts for the administrator's name, email, and password without echoing the password. The password must be at least 12 characters. To copy the old Preethi display name, department, and job title into the new account profile, add `--import-legacy-profile`. That option does not choose the role; the local `create-admin` command explicitly creates an administrator.

After that, sign in through the browser. New self-registrations become active standard users immediately and are routed to their own private document workspace. They can upload, retrieve, and ask questions only about files in that account's workspace. Administrator accounts continue to manage the separate shared workspace and restricted account settings.

## Activate an account created under the former approval flow

Existing accounts that are still `pending` do not become active automatically. From a trusted local PowerShell session, using the same `.env`/process environment and database path as the running services, run:

```powershell
.\venv\Scripts\python.exe -m backend.auth_setup activate-pending
```

The command prompts for the existing account email and current password (the password is not echoed). It activates only that account if its current status is `pending` and the password verifies. It preserves the current role, cannot activate a suspended account, and refuses to activate an already active account. The action is recorded in the auth audit table.

The administrator **Settings ? Account Management and Roles** page remains restricted to administrator sessions. It can continue to handle legacy pending accounts, role changes, and suspensions.

## Password reset email

Password reset email delivery is intentionally unavailable until SMTP values are configured. Set `REE_SMTP_HOST`, `REE_SMTP_PORT`, `REE_SMTP_USERNAME`, `REE_SMTP_PASSWORD`, and `REE_SMTP_FROM` in the process environment. STARTTLS is enabled by default. REE returns an unavailable error rather than claiming an email was sent when the required settings are missing or delivery fails.

The project currently has a directory named `.env`, so do not overwrite it with a file. To use a local environment file, copy `.env.example` to another filename and point `REE_ENV_FILE` to it before starting both services:

```powershell
Copy-Item .env.example .\auth.local.env
$env:REE_ENV_FILE = (Resolve-Path .\auth.local.env).Path
.\start_ree.ps1
```

Keep `auth.local.env` private. For a non-local deployment, serve both apps over HTTPS, set `REE_ENVIRONMENT=production`, keep `REE_AUTH_COOKIE_SECURE=true`, and use a trusted TLS terminator. The current development startup script binds both services to loopback only.

## Session and document access

The browser receives an HttpOnly, host-only session cookie backed by a hashed, revocable SQLite session. A separate random CSRF cookie is required for state-changing API calls. “Remember me” sessions last up to the configured 30-day maximum; other sessions expire after 12 hours and use a browser-session cookie.

Standard users receive isolated document folders, FAISS indexes, and metadata files. API retrieval derives the account ID from the authenticated session; users cannot select another account's workspace. Administrator uploads and deletions continue to use the existing shared document directory and shared FAISS index. The existing local company documents are not copied into standard-user workspaces.
