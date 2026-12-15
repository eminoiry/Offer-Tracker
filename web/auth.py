"""WebUI authentication — file-based users with bcrypt + signed session cookies."""

from __future__ import annotations

import secrets
import time
from pathlib import Path

import bcrypt
from itsdangerous import BadSignature, TimestampSigner

from config import Settings, get_settings

SESSION_COOKIE = "ot_session"
SESSION_MAX_AGE_SECONDS = 12 * 3600  # cookie roubado não vale para sempre

# Limite de tentativas de senha: em memória (zera ao reiniciar). A chave é IP + usuário,
# para um estranho não conseguir trancar a conta do admin de outro IP.
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_SECONDS = 600
_login_fails: dict[str, list[float]] = {}


def _recent_fails(key: str) -> list[float]:
    cutoff = time.monotonic() - LOGIN_WINDOW_SECONDS
    fresh = [t for t in _login_fails.get(key, []) if t > cutoff]
    if fresh:
        _login_fails[key] = fresh
    else:
        _login_fails.pop(key, None)
    return fresh


def login_blocked(key: str) -> bool:
    return len(_recent_fails(key)) >= LOGIN_MAX_FAILS


def register_login_failure(key: str) -> None:
    _login_fails[key] = [*_recent_fails(key), time.monotonic()]


def clear_login_failures(key: str) -> None:
    _login_fails.pop(key, None)


def _get_signer(settings: Settings | None = None) -> TimestampSigner:
    settings = settings or get_settings()
    key_path = settings.secret_key_path
    if not key_path.exists():
        key_path.parent.mkdir(parents=True, exist_ok=True)
        key_path.write_text(secrets.token_hex(32))
    return TimestampSigner(key_path.read_text().strip())


def rotate_secret_key(settings: Settings | None = None) -> None:
    """Generate a new secret key, invalidating all existing sessions."""
    settings = settings or get_settings()
    key_path = settings.secret_key_path
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(secrets.token_hex(32))


def _load_users(settings: Settings | None = None) -> dict[str, bytes]:
    settings = settings or get_settings()
    path = settings.webui_users_path
    if not path.exists():
        return {}
    users: dict[str, bytes] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        username, hash_b64 = line.split(":", 1)
        users[username.strip()] = hash_b64.strip().encode()
    return users


def _save_users(users: dict[str, str], settings: Settings | None = None) -> None:
    """Save all users to file. Values are raw bcrypt hash strings."""
    settings = settings or get_settings()
    path = settings.webui_users_path
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{username}:{pw_hash}\n" for username, pw_hash in users.items()]
    path.write_text("".join(lines), encoding="utf-8")


def create_user(username: str, password: str, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    path = settings.webui_users_path
    path.parent.mkdir(parents=True, exist_ok=True)
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    with open(path, "a") as f:
        f.write(f"{username}:{pw_hash}\n")


def verify_user(username: str, password: str, settings: Settings | None = None) -> bool:
    users = _load_users(settings)
    stored = users.get(username)
    if not stored:
        return False
    return bcrypt.checkpw(password.encode(), stored)


def user_exists(username: str, settings: Settings | None = None) -> bool:
    """Check if a user has a stored password hash."""
    users = _load_users(settings)
    return username in users


def sign_session(username: str, settings: Settings | None = None) -> str:
    signer = _get_signer(settings)
    return signer.sign(username).decode()


def verify_session(token: str, settings: Settings | None = None) -> str | None:
    signer = _get_signer(settings)
    try:
        return signer.unsign(token, max_age=SESSION_MAX_AGE_SECONDS).decode()
    except BadSignature:
        return None


# ── Password flags ───────────────────────────────────────────────────────────


def _password_flags_path(settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    return settings.webui_users_path.parent / ".password_flags"


def _load_password_flags(settings: Settings | None = None) -> dict[str, bool]:
    """Load password flags. Returns {username: needs_change}."""
    path = _password_flags_path(settings)
    if not path.exists():
        return {}
    flags: dict[str, bool] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        username, flag = line.split(":", 1)
        flags[username.strip()] = flag.strip() == "default"
    return flags


def _save_password_flags(flags: dict[str, bool], settings: Settings | None = None) -> None:
    path = _password_flags_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"{username}:{'default' if needs_change else 'changed'}\n"
        for username, needs_change in flags.items()
    ]
    path.write_text("".join(lines), encoding="utf-8")


def mark_password_as_changed(username: str, settings: Settings | None = None) -> None:
    """Public API: mark that the user has changed their default password."""
    flags = _load_password_flags(settings)
    flags[username] = False
    _save_password_flags(flags, settings)


def set_default_password_flag(username: str, settings: Settings | None = None) -> None:
    """Public API: flag that a user's password needs to be changed."""
    flags = _load_password_flags(settings)
    flags[username] = True
    _save_password_flags(flags, settings)


def is_default_password(username: str, settings: Settings | None = None) -> bool:
    flags = _load_password_flags(settings)
    return flags.get(username, False)


def set_password_changed(username: str, settings: Settings | None = None) -> None:
    mark_password_as_changed(username, settings)


def change_password(
    username: str, new_password: str, settings: Settings | None = None
) -> None:
    """Replace a user's password hash and clear the default flag."""
    settings = settings or get_settings()
    users = _load_users(settings)
    if username not in users:
        raise ValueError(f"User {username!r} not found")
    new_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    users[username] = new_hash.encode()
    _save_users(
        {u: h.decode() for u, h in users.items()}, settings
    )
    set_password_changed(username, settings)
