"""Dashboard accounts and login sessions.

- Passwords are stored as scrypt hashes (standard library, no extra packages).
- A login creates a random session token kept in an HttpOnly cookie; only its
  SHA-256 is stored, so a copied database cannot be used to log in.
- Two roles: ``admin`` (everything) and ``user`` (view, run pumps, switch
  Auto/Manual; no settings, nodes, zones or accounts). Elderly family members
  or farm workers get ``user``.
- The first account is created from the dashboard on first run and is always
  an admin.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from dataclasses import dataclass

from .db import Database

SESSION_COOKIE = "nm_session"
SESSION_DAYS = 30
ROLES = ("admin", "user")
MIN_PASSWORD = 6
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
MAX_FAILURES = 5
LOCKOUT_S = 60

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
DEFAULT_PREFS = {"mode": "simple", "lang": "en"}


class AuthError(ValueError):
    """A problem the user can fix (shown in the dashboard as-is)."""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    actual = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(digest) // 2
    )
    return hmac.compare_digest(actual.hex(), digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class User:
    username: str
    display_name: str
    role: str
    prefs: dict
    created_at: float

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def public(self) -> dict:
        return {
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
            "prefs": self.prefs,
            "created_at": self.created_at,
        }


class Auth:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._failures: dict[str, tuple[int, float]] = {}

    # ---- users ----------------------------------------------------------------
    @staticmethod
    def _user(row) -> User:
        prefs = {**DEFAULT_PREFS, **json.loads(row["prefs"] or "{}")}
        return User(row["username"], row["display_name"] or row["username"], row["role"], prefs, row["created_at"])

    def has_users(self) -> bool:
        return self.db.conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

    def get_user(self, username: str) -> User | None:
        row = self.db.conn.execute("SELECT * FROM users WHERE username=?", (username.lower(),)).fetchone()
        return self._user(row) if row else None

    def list_users(self) -> list[User]:
        rows = self.db.conn.execute("SELECT * FROM users ORDER BY created_at").fetchall()
        return [self._user(r) for r in rows]

    def create_user(self, username: str, password: str, role: str = "user", display_name: str = "") -> User:
        username = username.strip().lower()
        if not USERNAME_RE.match(username):
            raise AuthError("Username: 3-32 characters, letters, numbers, dot, dash or underscore.")
        if role not in ROLES:
            raise AuthError("Unknown role.")
        self._check_password_rules(password)
        if self.get_user(username):
            raise AuthError("That username is already taken.")
        self.db.conn.execute(
            "INSERT INTO users(username, password_hash, role, display_name, prefs, created_at) VALUES(?, ?, ?, ?, ?, ?)",
            (username, hash_password(password), role, display_name.strip()[:40] or username, "{}", time.time()),
        )
        self.db.conn.commit()
        return self.get_user(username)  # type: ignore[return-value]

    def delete_user(self, username: str) -> None:
        user = self.get_user(username)
        if user and user.is_admin and self._admin_count() <= 1:
            raise AuthError("Keep at least one admin account.")
        self.db.conn.execute("DELETE FROM users WHERE username=?", (username.lower(),))
        self.db.conn.commit()

    def set_role(self, username: str, role: str) -> User:
        user = self.get_user(username)
        if user is None:
            raise AuthError("No such user.")
        if role not in ROLES:
            raise AuthError("Unknown role.")
        if user.is_admin and role != "admin" and self._admin_count() <= 1:
            raise AuthError("Keep at least one admin account.")
        self.db.conn.execute("UPDATE users SET role=? WHERE username=?", (role, user.username))
        self.db.conn.commit()
        return self.get_user(username)  # type: ignore[return-value]

    def set_password(self, username: str, password: str, keep_token: str | None = None) -> None:
        """Change a password and log that account out everywhere else."""
        self._check_password_rules(password)
        self.db.conn.execute("UPDATE users SET password_hash=? WHERE username=?", (hash_password(password), username))
        keep = _token_hash(keep_token) if keep_token else ""
        self.db.conn.execute("DELETE FROM sessions WHERE username=? AND token_hash<>?", (username, keep))
        self.db.conn.commit()

    def set_prefs(self, username: str, changes: dict) -> User:
        user = self.get_user(username)
        if user is None:
            raise AuthError("No such user.")
        prefs = {**user.prefs, **changes}
        self.db.conn.execute("UPDATE users SET prefs=? WHERE username=?", (json.dumps(prefs), user.username))
        self.db.conn.commit()
        return self.get_user(username)  # type: ignore[return-value]

    def _admin_count(self) -> int:
        return self.db.conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]

    @staticmethod
    def _check_password_rules(password: str) -> None:
        if len(password) < MIN_PASSWORD:
            raise AuthError(f"Password must be at least {MIN_PASSWORD} characters.")
        if len(password) > 200:
            raise AuthError("Password is too long.")

    # ---- login ------------------------------------------------------------------
    def login(self, username: str, password: str) -> tuple[User, str]:
        key = username.strip().lower()
        fails, locked_until = self._failures.get(key, (0, 0.0))
        if locked_until > time.time():
            raise AuthError(f"Too many wrong passwords. Try again in {int(locked_until - time.time()) + 1} s.")
        row = self.db.conn.execute("SELECT * FROM users WHERE username=?", (key,)).fetchone()
        if row is None or not check_password(password, row["password_hash"]):
            fails += 1
            self._failures[key] = (0, time.time() + LOCKOUT_S) if fails >= MAX_FAILURES else (fails, 0.0)
            raise AuthError("Wrong username or password.")
        self._failures.pop(key, None)
        return self._user(row), self.create_session(key)

    def create_session(self, username: str) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        self.db.conn.execute(
            "INSERT INTO sessions(token_hash, username, created_at, expires_at) VALUES(?, ?, ?, ?)",
            (_token_hash(token), username, now, now + SESSION_DAYS * 86400),
        )
        self.db.conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
        self.db.conn.commit()
        return token

    def session_user(self, token: str | None) -> User | None:
        if not token:
            return None
        row = self.db.conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.username = s.username "
            "WHERE s.token_hash=? AND s.expires_at > ?",
            (_token_hash(token), time.time()),
        ).fetchone()
        return self._user(row) if row else None

    def logout(self, token: str | None) -> None:
        if token:
            self.db.conn.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))
            self.db.conn.commit()


# ---- access rules ---------------------------------------------------------------
PUBLIC = {("GET", "/api/auth/status"), ("POST", "/api/auth/login"), ("POST", "/api/auth/setup")}

# Changes any logged-in user may make (everything else that changes state is admin-only).
USER_WRITES = [
    ("POST", re.compile(r"^/api/zones/[^/]+/pump$")),
    ("PATCH", re.compile(r"^/api/zones/[^/]+$")),  # the route itself allows only `mode` for users
    ("POST", re.compile(r"^/api/nodes/[^/]+/ping$")),
    ("POST", re.compile(r"^/api/weather/refresh$")),
    ("POST", re.compile(r"^/api/auth/logout$")),
    ("PUT", re.compile(r"^/api/auth/password$")),
    ("PUT", re.compile(r"^/api/auth/prefs$")),
    ("POST", re.compile(r"^/api/telegram/link-code$")),
    ("DELETE", re.compile(r"^/api/telegram/chats/-?\d+$")),  # the route checks it's your own chat
]


def required_role(method: str, path: str) -> str | None:
    """None = public, "user" = any account, "admin" = admins only."""
    if (method, path) in PUBLIC:
        return None
    if path.startswith("/api/users") or path == "/api/telegram":
        return "admin"
    if method in ("GET", "HEAD", "OPTIONS"):
        return "user"
    if any(method == m and pattern.match(path) for m, pattern in USER_WRITES):
        return "user"
    return "admin"
