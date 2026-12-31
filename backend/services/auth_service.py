"""Authentication, session, recovery, and account authorization services."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import smtplib
import ssl
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from backend.core.config import settings
from backend.database import get_connection, initialize_database


EMAIL_RE = re.compile(r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$")
PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_PASSWORD_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


class AuthError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def timestamp(value: datetime | None = None) -> str:
    return (value or now_utc()).isoformat(timespec="seconds")


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_email(email: str) -> str:
    return (email or "").strip().casefold()


def validate_email(email: str) -> str:
    normalized = normalize_email(email)
    if len(normalized) > 254 or not EMAIL_RE.fullmatch(normalized):
        raise AuthError(422, "invalid_email", "Enter a valid email address.")
    return normalized


def validate_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not 2 <= len(cleaned) <= 50:
        raise AuthError(422, "invalid_name", "Full name must contain 2 to 50 characters.")
    if any(ord(character) < 32 for character in cleaned):
        raise AuthError(422, "invalid_name", "Full name contains unsupported characters.")
    return cleaned


def validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 12:
        raise AuthError(422, "weak_password", "Password must contain at least 12 characters.")
    if len(password) > 1024 or len(password.encode("utf-8")) > 4096:
        raise AuthError(422, "weak_password", "Password is too long. Use up to 1024 characters.")
    return password


def _user_query(connection, user_id: int):
    return connection.execute(
        """SELECT u.id, u.full_name, u.email, u.role, u.account_status,
                  u.created_at, u.updated_at, u.last_login,
                  p.department, p.job_title
           FROM users u LEFT JOIN user_profiles p ON p.user_id = u.id
           WHERE u.id = ?""",
        (user_id,),
    ).fetchone()


def public_user(row) -> dict:
    if row is None:
        return {}
    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "name": row["full_name"],
        "email": row["email"],
        "department": row["department"] or "",
        "job_title": row["job_title"] or ("Administrator" if row["role"] == "administrator" else "User"),
        "role": row["role"],
        "account_status": row["account_status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "last_login": row["last_login"],
    }


def register_user(
    full_name: str,
    email: str,
    password: str,
    confirm_password: str,
    department: str = "",
    terms_accepted: bool = False,
    privacy_accepted: bool = False,
) -> dict:
    initialize_database()
    name = validate_name(full_name)
    normalized = validate_email(email)
    password = validate_password(password)
    if password != confirm_password:
        raise AuthError(422, "password_mismatch", "Password and confirmation do not match.")
    department = (department or "").strip()
    if len(department) > 120:
        raise AuthError(422, "invalid_department", "Department must be 120 characters or fewer.")
    if terms_accepted is not True or privacy_accepted is not True:
        raise AuthError(422, "policies_required", "Accept the Terms and Conditions and Privacy Policy to continue.")

    current = timestamp()
    password_hash = PASSWORD_HASHER.hash(password)
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM users WHERE email = ?", (normalized,)).fetchone():
            raise AuthError(409, "duplicate_email", "An account with this email address already exists.")
        cursor = connection.execute(
            """INSERT INTO users
               (full_name,email,password_hash,role,account_status,terms_version,
                privacy_version,policy_accepted_at,created_at,updated_at)
               VALUES (?, ?, ?, 'user', 'active', ?, ?, ?, ?, ?)""",
            (
                name,
                normalized,
                password_hash,
                settings.AUTH_TERMS_VERSION,
                settings.AUTH_PRIVACY_VERSION,
                current,
                current,
                current,
            ),
        )
        user_id = cursor.lastrowid
        connection.execute(
            "INSERT INTO user_profiles(user_id,department,job_title,updated_at) VALUES (?,?,'User',?)",
            (user_id, department, current),
        )
        connection.execute(
            "INSERT INTO auth_audit_events(user_id,event_type,created_at) VALUES (?, 'registration_activated', ?)",
            (user_id, current),
        )
        connection.commit()
        return public_user(_user_query(connection, user_id))
    except AuthError:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _rate_limit_state(connection, email_hash: str, ip_hash: str, cutoff: str):
    email_count = connection.execute(
        "SELECT count(*) FROM login_attempts WHERE email_hash=? AND succeeded=0 AND attempted_at>=?",
        (email_hash, cutoff),
    ).fetchone()[0]
    ip_count = connection.execute(
        "SELECT count(*) FROM login_attempts WHERE ip_hash=? AND succeeded=0 AND attempted_at>=?",
        (ip_hash, cutoff),
    ).fetchone()[0]
    if max(email_count, ip_count) < settings.AUTH_LOGIN_FAILURE_LIMIT:
        return
    oldest = connection.execute(
        "SELECT min(attempted_at) FROM login_attempts "
        "WHERE succeeded=0 AND attempted_at>=? AND (email_hash=? OR ip_hash=?)",
        (cutoff, email_hash, ip_hash),
    ).fetchone()[0]
    retry_after = settings.AUTH_LOGIN_WINDOW_MINUTES * 60
    if oldest:
        try:
            oldest_time = datetime.fromisoformat(oldest)
            retry_after = max(1, int((oldest_time + timedelta(minutes=settings.AUTH_LOGIN_WINDOW_MINUTES) - now_utc()).total_seconds()))
        except ValueError:
            pass
    raise AuthError(429, "login_rate_limited", f"Too many failed sign-in attempts. Try again in {max(1, retry_after // 60)} minute(s).")


def login(email: str, password: str, remember_me: bool, ip_address: str, user_agent: str) -> dict:
    initialize_database()
    normalized = normalize_email(email)
    if not normalized or len(normalized) > 254 or not isinstance(password, str) or not password:
        raise AuthError(401, "invalid_credentials", "Email address or password is incorrect.")
    if len(password) > 1024 or len(password.encode("utf-8")) > 4096:
        raise AuthError(401, "invalid_credentials", "Email address or password is incorrect.")

    ip_hash = hash_token(ip_address or "unknown")
    email_hash = hash_token(normalized)
    current_dt = now_utc()
    current = timestamp(current_dt)
    cutoff = timestamp(current_dt - timedelta(minutes=settings.AUTH_LOGIN_WINDOW_MINUTES))
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (timestamp(current_dt - timedelta(days=1)),))
        _rate_limit_state(connection, email_hash, ip_hash, cutoff)
        row = connection.execute("SELECT * FROM users WHERE email=?", (normalized,)).fetchone()
        password_hash = row["password_hash"] if row else DUMMY_PASSWORD_HASH
        valid = False
        try:
            PASSWORD_HASHER.verify(password_hash, password)
            valid = True
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            valid = False

        if not row or not valid:
            connection.execute(
                "INSERT INTO login_attempts(email_hash,ip_hash,attempted_at,succeeded) VALUES (?,?,?,0)",
                (email_hash, ip_hash, current),
            )
            connection.commit()
            raise AuthError(401, "invalid_credentials", "Email address or password is incorrect.")
        if row["account_status"] != "active":
            connection.execute(
                "INSERT INTO login_attempts(email_hash,ip_hash,attempted_at,succeeded) VALUES (?,?,?,1)",
                (email_hash, ip_hash, current),
            )
            connection.commit()
            if row["account_status"] == "pending":
                raise AuthError(403, "account_activation_required", "This account needs one-time activation. Run the local account activation procedure or contact the REE administrator.")
            raise AuthError(403, "account_unavailable", "This account is not currently active.")

        token = secrets.token_urlsafe(48)
        csrf = secrets.token_urlsafe(32)
        session_id = str(uuid.uuid4())
        duration = timedelta(days=settings.AUTH_REMEMBER_DAYS) if remember_me else timedelta(hours=settings.AUTH_SESSION_HOURS)
        expires = timestamp(current_dt + duration)
        connection.execute(
            """INSERT INTO auth_sessions
               (id,token_hash,csrf_hash,user_id,created_at,expires_at,last_seen_at,ip_hash,user_agent)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (session_id, hash_token(token), hash_token(csrf), row["id"], current, expires, current, ip_hash, (user_agent or "")[:500]),
        )
        connection.execute("UPDATE users SET last_login=?, updated_at=? WHERE id=?", (current, current, row["id"]))
        connection.execute(
            "INSERT INTO login_attempts(email_hash,ip_hash,attempted_at,succeeded) VALUES (?,?,?,1)",
            (email_hash, ip_hash, current),
        )
        connection.execute(
            "INSERT INTO auth_audit_events(user_id,event_type,created_at) VALUES (?, 'login', ?)",
            (row["id"], current),
        )
        connection.commit()
        return {
            "user": public_user(_user_query(connection, row["id"])),
            "session_id": session_id,
            "session_token": token,
            "csrf_token": csrf,
            "expires_at": expires,
            "max_age": int(duration.total_seconds()),
        }
    except AuthError:
        if connection.in_transaction:
            connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def authenticate(session_token: str | None):
    if not session_token:
        raise AuthError(401, "authentication_required", "Sign in to continue.")
    initialize_database()
    current = timestamp()
    connection = get_connection()
    try:
        row = connection.execute(
            """SELECT s.id AS session_id, s.user_id, s.csrf_hash, s.expires_at,
                      u.id, u.full_name, u.email, u.role, u.account_status,
                      u.created_at, u.updated_at, u.last_login,
                      p.department, p.job_title
               FROM auth_sessions s JOIN users u ON u.id=s.user_id
               LEFT JOIN user_profiles p ON p.user_id=u.id
               WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>?""",
            (hash_token(session_token), current),
        ).fetchone()
        if row is None or row["account_status"] != "active":
            raise AuthError(401, "session_invalid", "Your session has expired. Please sign in again.")
        # Keep active-session telemetry current without writing on every rerun.
        last_seen = connection.execute("SELECT last_seen_at FROM auth_sessions WHERE id=?", (row["session_id"],)).fetchone()[0]
        try:
            if datetime.fromisoformat(last_seen) < now_utc() - timedelta(minutes=5):
                connection.execute("UPDATE auth_sessions SET last_seen_at=? WHERE id=?", (current, row["session_id"]))
                connection.commit()
        except (TypeError, ValueError):
            pass
        return {
            "user": public_user(row),
            "session_id": row["session_id"],
            "user_id": row["user_id"],
            "csrf_hash": row["csrf_hash"],
            "expires_at": row["expires_at"],
        }
    finally:
        connection.close()


def verify_csrf(session: dict, supplied_token: str | None) -> None:
    if not supplied_token or not hmac.compare_digest(session["csrf_hash"], hash_token(supplied_token)):
        raise AuthError(403, "csrf_failed", "The security token is missing or expired. Reload the page and try again.")


def logout(session_id: str, user_id: int | None = None) -> None:
    initialize_database()
    connection = get_connection()
    try:
        current = timestamp()
        cursor = connection.execute(
            "UPDATE auth_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
            (current, session_id),
        )
        if cursor.rowcount and user_id is not None:
            connection.execute(
                "INSERT INTO auth_audit_events(user_id,event_type,created_at) VALUES (?, 'logout', ?)",
                (user_id, current),
            )
        connection.commit()
    finally:
        connection.close()


def get_profile(user_id: int) -> dict:
    initialize_database()
    connection = get_connection()
    try:
        return public_user(_user_query(connection, user_id))
    finally:
        connection.close()


def update_profile(user_id: int, full_name: str, department: str, job_title: str | None = None) -> dict:
    initialize_database()
    name = validate_name(full_name)
    department = (department or "").strip()
    if len(department) > 120:
        raise AuthError(422, "invalid_department", "Department must be 120 characters or fewer.")
    if job_title is not None:
        job_title = job_title.strip()
        if not job_title or len(job_title) > 120:
            raise AuthError(422, "invalid_job_title", "Job title must contain 1 to 120 characters.")
    current = timestamp()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("UPDATE users SET full_name=?,updated_at=? WHERE id=?", (name, current, user_id))
        if job_title is None:
            connection.execute("UPDATE user_profiles SET department=?,updated_at=? WHERE user_id=?", (department, current, user_id))
        else:
            connection.execute("UPDATE user_profiles SET department=?,job_title=?,updated_at=? WHERE user_id=?", (department, job_title, current, user_id))
        connection.execute(
            "INSERT INTO auth_audit_events(user_id,event_type,created_at) VALUES (?, 'profile_updated', ?)",
            (user_id, current),
        )
        connection.commit()
        return public_user(_user_query(connection, user_id))
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _verify_password(password_hash: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def change_password(user_id: int, current_password: str, new_password: str, confirm_password: str, current_session_id: str) -> None:
    validate_password(new_password)
    if new_password != confirm_password:
        raise AuthError(422, "password_mismatch", "Password and confirmation do not match.")
    initialize_database()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None or not _verify_password(row["password_hash"], current_password):
            raise AuthError(400, "current_password_invalid", "Current password is incorrect.")
        if current_password == new_password:
            raise AuthError(422, "password_unchanged", "Choose a new password that differs from the current password.")
        current = timestamp()
        connection.execute("UPDATE users SET password_hash=?,updated_at=? WHERE id=?", (PASSWORD_HASHER.hash(new_password), current, user_id))
        connection.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND id<>? AND revoked_at IS NULL", (current, user_id, current_session_id))
        connection.execute("INSERT INTO auth_audit_events(user_id,event_type,created_at) VALUES (?, 'password_changed', ?)", (user_id, current))
        connection.commit()
    except AuthError:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def smtp_is_configured() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_FROM)


def _send_reset_email(email: str, full_name: str, token: str) -> None:
    reset_url = f"{settings.STREAMLIT_BASE_URL}/?auth_page=reset&token={token}"
    message = EmailMessage()
    message["Subject"] = "Reset your REE password"
    message["From"] = settings.SMTP_FROM
    message["To"] = email
    message.set_content(
        f"Hello {full_name},\n\n"
        f"Use this one-time link within {settings.AUTH_PASSWORD_RESET_MINUTES} minutes to reset your REE password:\n"
        f"{reset_url}\n\n"
        "If you did not request this change, you can ignore this message."
    )
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.SMTP_TIMEOUT_SECONDS) as client:
        client.ehlo()
        if settings.SMTP_USE_STARTTLS:
            client.starttls(context=ssl.create_default_context())
            client.ehlo()
        if settings.SMTP_USERNAME:
            client.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        client.send_message(message)


def request_password_reset(email: str) -> None:
    normalized = validate_email(email)
    if not smtp_is_configured():
        raise AuthError(503, "smtp_unavailable", "Password reset email delivery is not configured. Contact your REE administrator.")
    initialize_database()
    connection = get_connection()
    token = secrets.token_urlsafe(40)
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT id,full_name FROM users WHERE email=? AND account_status='active'",
            (normalized,),
        ).fetchone()
        if row is None:
            connection.commit()
            return
        current_dt = now_utc()
        connection.execute("UPDATE password_reset_tokens SET used_at=? WHERE user_id=? AND used_at IS NULL", (timestamp(current_dt), row["id"]))
        connection.execute(
            "INSERT INTO password_reset_tokens(token_hash,user_id,created_at,expires_at) VALUES (?,?,?,?)",
            (hash_token(token), row["id"], timestamp(current_dt), timestamp(current_dt + timedelta(minutes=settings.AUTH_PASSWORD_RESET_MINUTES))),
        )
        connection.commit()
        try:
            _send_reset_email(normalized, row["full_name"], token)
        except Exception as error:
            connection.execute("DELETE FROM password_reset_tokens WHERE token_hash=?", (hash_token(token),))
            connection.commit()
            raise AuthError(503, "smtp_delivery_failed", "Password reset email could not be delivered. Check the SMTP configuration and try again.") from error
    finally:
        connection.close()


def reset_password(token: str, new_password: str, confirm_password: str) -> None:
    validate_password(new_password)
    if new_password != confirm_password:
        raise AuthError(422, "password_mismatch", "Password and confirmation do not match.")
    if not token or len(token) > 256:
        raise AuthError(400, "reset_token_invalid", "This password reset link is invalid or expired.")
    initialize_database()
    current = timestamp()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT user_id FROM password_reset_tokens WHERE token_hash=? AND used_at IS NULL AND expires_at>?",
            (hash_token(token), current),
        ).fetchone()
        if row is None:
            raise AuthError(400, "reset_token_invalid", "This password reset link is invalid or expired.")
        user_id = row["user_id"]
        connection.execute("UPDATE users SET password_hash=?,updated_at=? WHERE id=?", (PASSWORD_HASHER.hash(new_password), current, user_id))
        connection.execute("UPDATE password_reset_tokens SET used_at=? WHERE token_hash=?", (current, hash_token(token)))
        connection.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (current, user_id))
        connection.execute("INSERT INTO auth_audit_events(user_id,event_type,created_at) VALUES (?, 'password_reset', ?)", (user_id, current))
        connection.commit()
    except AuthError:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def list_sessions(user_id: int, current_session_id: str) -> list[dict]:
    initialize_database()
    connection = get_connection()
    try:
        rows = connection.execute(
            """SELECT id,created_at,expires_at,last_seen_at,revoked_at,user_agent
               FROM auth_sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>?
               ORDER BY created_at DESC""",
            (user_id, timestamp()),
        ).fetchall()
        return [
            {"id": row["id"], "created_at": row["created_at"], "expires_at": row["expires_at"],
             "last_seen_at": row["last_seen_at"], "current": row["id"] == current_session_id,
             "user_agent": row["user_agent"]}
            for row in rows
        ]
    finally:
        connection.close()


def list_activity(user_id: int, limit: int = 50) -> list[dict]:
    initialize_database()
    connection = get_connection()
    try:
        rows = connection.execute(
            """SELECT event_type,created_at,details FROM auth_audit_events
               WHERE user_id=? ORDER BY created_at DESC,id DESC LIMIT ?""",
            (user_id, max(1, min(limit, 100))),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def revoke_session(user_id: int, session_id: str, current_session_id: str) -> None:
    initialize_database()
    if session_id == current_session_id:
        raise AuthError(400, "current_session_logout", "Use Sign Out to end the current session.")
    connection = get_connection()
    try:
        current = timestamp()
        cursor = connection.execute(
            "UPDATE auth_sessions SET revoked_at=? WHERE id=? AND user_id=? AND revoked_at IS NULL",
            (current, session_id, user_id),
        )
        if cursor.rowcount:
            connection.execute(
                "INSERT INTO auth_audit_events(user_id,event_type,created_at) VALUES (?, 'session_revoked', ?)",
                (user_id, current),
            )
        connection.commit()
        if cursor.rowcount == 0:
            raise AuthError(404, "session_not_found", "The active session was not found.")
    finally:
        connection.close()


def list_users(status: str | None = None) -> list[dict]:
    initialize_database()
    connection = get_connection()
    try:
        if status and status not in {"pending", "active", "suspended"}:
            raise AuthError(422, "invalid_status", "Unknown account status.")
        query = "SELECT u.id,u.full_name,u.email,u.role,u.account_status,u.created_at,u.updated_at,u.last_login,p.department,p.job_title FROM users u LEFT JOIN user_profiles p ON p.user_id=u.id"
        params = ()
        if status:
            query += " WHERE u.account_status=?"
            params = (status,)
        query += " ORDER BY u.created_at DESC"
        return [public_user(row) for row in connection.execute(query, params).fetchall()]
    finally:
        connection.close()


def _protect_last_administrator(connection, user_id: int, role: str, status: str) -> None:
    row = connection.execute("SELECT role,account_status FROM users WHERE id=?", (user_id,)).fetchone()
    if row is None:
        raise AuthError(404, "user_not_found", "Account not found.")
    removing_admin = row["role"] == "administrator" and row["account_status"] == "active" and (role != "administrator" or status != "active")
    if removing_admin:
        count = connection.execute("SELECT count(*) FROM users WHERE role='administrator' AND account_status='active'").fetchone()[0]
        if count <= 1:
            raise AuthError(409, "last_administrator", "The last active administrator cannot be demoted or suspended.")


def set_user_status(user_id: int, status: str) -> dict:
    if status not in {"active", "suspended"}:
        raise AuthError(422, "invalid_status", "Account status must be active or suspended.")
    initialize_database()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None:
            raise AuthError(404, "user_not_found", "Account not found.")
        _protect_last_administrator(connection, user_id, row["role"], status)
        current = timestamp()
        connection.execute("UPDATE users SET account_status=?,updated_at=? WHERE id=?", (status, current, user_id))
        if status == "suspended":
            connection.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (current, user_id))
        connection.execute("INSERT INTO auth_audit_events(user_id,event_type,created_at,details) VALUES (?, ?, ?, ?)", (user_id, f"account_{status}", current, status))
        connection.commit()
        return public_user(_user_query(connection, user_id))
    except AuthError:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def set_user_role(user_id: int, role: str) -> dict:
    if role not in {"user", "administrator"}:
        raise AuthError(422, "invalid_role", "Role must be user or administrator.")
    initialize_database()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT account_status FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None:
            raise AuthError(404, "user_not_found", "Account not found.")
        _protect_last_administrator(connection, user_id, role, row["account_status"])
        current = timestamp()
        connection.execute("UPDATE users SET role=?,updated_at=? WHERE id=?", (role, current, user_id))
        connection.execute("INSERT INTO auth_audit_events(user_id,event_type,created_at,details) VALUES (?, 'role_changed', ?, ?)", (user_id, current, role))
        connection.commit()
        return public_user(_user_query(connection, user_id))
    except AuthError:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def create_first_administrator(full_name: str, email: str, password: str, department: str = "", job_title: str = "Administrator") -> dict:
    initialize_database()
    name = validate_name(full_name)
    normalized = validate_email(email)
    password = validate_password(password)
    department = (department or "").strip()
    if len(department) > 120:
        raise AuthError(422, "invalid_department", "Department must be 120 characters or fewer.")
    title = (job_title or "Administrator").strip()[:120] or "Administrator"
    current = timestamp()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM users WHERE role='administrator' AND account_status='active'").fetchone():
            raise AuthError(409, "administrator_exists", "An active administrator already exists.")
        if connection.execute("SELECT 1 FROM users WHERE email=?", (normalized,)).fetchone():
            raise AuthError(409, "duplicate_email", "An account with this email address already exists.")
        cursor = connection.execute(
            """INSERT INTO users
               (full_name,email,password_hash,role,account_status,terms_version,privacy_version,policy_accepted_at,created_at,updated_at)
               VALUES (?, ?, ?, 'administrator', 'active', ?, ?, ?, ?, ?)""",
            (name, normalized, PASSWORD_HASHER.hash(password), settings.AUTH_TERMS_VERSION, settings.AUTH_PRIVACY_VERSION, current, current, current),
        )
        user_id = cursor.lastrowid
        connection.execute("INSERT INTO user_profiles(user_id,department,job_title,updated_at) VALUES (?,?,?,?)", (user_id, department, title, current))
        connection.execute("INSERT INTO auth_audit_events(user_id,event_type,created_at,details) VALUES (?, 'administrator_bootstrap', ?, 'created by local setup command')", (user_id, current))
        connection.commit()
        return public_user(_user_query(connection, user_id))
    except AuthError:
        connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def active_administrator_exists() -> bool:
    initialize_database()
    connection = get_connection()
    try:
        return bool(connection.execute("SELECT 1 FROM users WHERE role='administrator' AND account_status='active' LIMIT 1").fetchone())
    finally:
        connection.close()


def activate_pending_account(email: str, password: str) -> dict:
    """Locally activate one existing pending account without changing its role."""
    initialize_database()
    normalized = validate_email(email)
    if not isinstance(password, str) or not password or len(password) > 1024:
        raise AuthError(401, "invalid_credentials", "Email address or password is incorrect.")
    current = timestamp()
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT id,password_hash,role,account_status FROM users WHERE email=?", (normalized,)).fetchone()
        if row is None:
            raise AuthError(401, "invalid_credentials", "Email address or password is incorrect.")
        if row["account_status"] == "active":
            raise AuthError(409, "account_already_active", "This account is already active.")
        if row["account_status"] != "pending":
            raise AuthError(403, "account_unavailable", "Suspended accounts cannot be activated with this procedure.")
        try:
            PASSWORD_HASHER.verify(row["password_hash"], password)
        except (VerifyMismatchError, VerificationError, InvalidHashError) as error:
            raise AuthError(401, "invalid_credentials", "Email address or password is incorrect.") from error
        connection.execute(
            "UPDATE users SET account_status='active',updated_at=? WHERE id=? AND account_status='pending'",
            (current, row["id"]),
        )
        connection.execute(
            "INSERT INTO auth_audit_events(user_id,event_type,created_at,details) VALUES (?, 'account_activated', ?, 'one-time local activation')",
            (row["id"], current),
        )
        connection.commit()
        return public_user(_user_query(connection, row["id"]))
    except AuthError:
        if connection.in_transaction:
            connection.rollback()
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def record_event(user_id: int, event_type: str, details: str = "") -> None:
    initialize_database()
    connection = get_connection()
    try:
        connection.execute(
            "INSERT INTO auth_audit_events(user_id,event_type,created_at,details) VALUES (?,?,?,?)",
            (user_id, (event_type or "activity")[:80], timestamp(), (details or "")[:250]),
        )
        connection.commit()
    finally:
        connection.close()


def import_legacy_profile_for_first_admin(user_id: int) -> dict:
    """Copy legacy display fields after explicit local admin setup; keep source row."""
    initialize_database()
    connection = get_connection()
    try:
        row = connection.execute("SELECT name,department,job_title FROM workspace_profile WHERE id=1").fetchone()
        if row is None:
            raise AuthError(404, "legacy_profile_missing", "The legacy workspace profile was not found.")
        current = timestamp()
        connection.execute(
            "UPDATE users SET full_name=?,updated_at=? WHERE id=?",
            (validate_name(row["name"]), current, user_id),
        )
        connection.execute(
            "UPDATE user_profiles SET department=?,job_title=?,updated_at=? WHERE user_id=?",
            (row["department"] or "", row["job_title"] or "Administrator", current, user_id),
        )
        connection.commit()
        return public_user(_user_query(connection, user_id))
    finally:
        connection.close()
