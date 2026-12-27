"""Local accounts, authenticated encryption and per-process browser sessions."""
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from threading import Lock
from typing import Literal

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

COOKIE = "eg_desk_session"
LIFETIME = 12 * 3600


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[\p{L}\p{N}._-]{2,32}$")
    password: SecretStr = Field(min_length=8, max_length=128)


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["keep", "bind", "remove"] = "keep"
    email: str = Field(default="", max_length=200)
    password: SecretStr = Field(default=SecretStr(""), max_length=512)
    memory: str = Field(default="", max_length=1200)
    illustrations: bool = False


@dataclass(frozen=True)
class Account:
    uid: str
    name: str
    key: bytes = field(repr=False)

    def seal(self, purpose, value):
        nonce = secrets.token_bytes(12)
        data = json.dumps(value, ensure_ascii=False).encode()
        return nonce + AESGCM(self.key).encrypt(nonce, data, (self.uid + purpose).encode())

    def read(self, purpose, blob):
        return json.loads(AESGCM(self.key).decrypt(blob[:12], blob[12:], (self.uid + purpose).encode()))


def derive(password, salt):
    # Use disjoint output bytes for the stored verifier and the in-memory data key.
    material = hashlib.scrypt(password.get_secret_value().encode(), salt=salt, n=2**15,
                              r=8, p=3, maxmem=80*1024**2, dklen=64)
    return material[:32], material[32:]


def verify_nexent(email, password):
    if not email or "@" not in email or not password:
        raise HTTPException(422, "请同时填写 Nexent 邮箱和密码。")
    try:
        with httpx.Client(base_url="http://localhost:3000/api/", trust_env=False, timeout=12) as c:
            login = c.post("user/signin", json={"email": email, "password": password})
            if not login.is_success:
                raise HTTPException(422, "Nexent 登录失败，请检查账号与密码。原配置未修改。")
            try:
                r = c.get("agent/list")
                if not r.is_success or not isinstance(r.json(), list):
                    raise HTTPException(422, "未能验证 Nexent 会话，原配置未修改。")
            finally:
                c.post("user/logout")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "无法连接本机 Nexent，请检查服务是否启动。") from None


class Accounts:
    def __init__(self, db):
        db.parent.mkdir(exist_ok=True, parents=True)
        self.db = db
        self.sessions = {}
        self.lock = Lock()
        with self.connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users(
                    uid TEXT PRIMARY KEY, name TEXT NOT NULL, canonical TEXT UNIQUE NOT NULL,
                    salt BLOB NOT NULL, verifier BLOB NOT NULL, profile BLOB);
                CREATE TABLE IF NOT EXISTS approval_roles(
                    uid TEXT PRIMARY KEY REFERENCES users(uid) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('reviewer','publisher')));
                CREATE TABLE IF NOT EXISTS threads(
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(uid),
                    scope TEXT NOT NULL, title BLOB NOT NULL, changed INTEGER NOT NULL,
                    revision INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS owned ON threads(owner, changed);
                CREATE TABLE IF NOT EXISTS turns(
                    thread TEXT REFERENCES threads(id) ON DELETE CASCADE,
                    seq INTEGER NOT NULL, body BLOB NOT NULL, PRIMARY KEY(thread,seq));
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.db, timeout=10)) as conn, conn:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.row_factory = sqlite3.Row
            yield conn

    def authenticate(self, data, registering):
        canonical = data.username.casefold()
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE canonical=?", (canonical,)).fetchone()
            salt = secrets.token_bytes(16) if registering or not row else row["salt"]
            verifier, key = derive(data.password, salt)
            if registering:
                uid = secrets.token_hex(16)
                try:
                    conn.execute("INSERT INTO users VALUES (?,?,?,?,?,NULL)",
                                 (uid, data.username, canonical, salt, verifier))
                except sqlite3.IntegrityError:
                    raise HTTPException(409, "用户名已注册，请登录或更换用户名。") from None
                return Account(uid, data.username, key)
            if not row or not secrets.compare_digest(row["verifier"], verifier):
                raise HTTPException(401, "用户名或密码错误。")
            return Account(row["uid"], row["name"], key)

    def current(self, request):
        token = request.cookies.get(COOKIE)
        with self.lock:
            now = time.monotonic()
            for expired in [k for k, (end, _) in self.sessions.items() if end <= now]:
                del self.sessions[expired]
            return self.sessions.get(token, (None, None))[1]

    def approval_role(self, user):
        with self.connect() as conn:
            row = conn.execute("SELECT role FROM approval_roles WHERE uid=?", (user.uid,)).fetchone()
        return row["role"] if row else "member"

    def profile(self, user):
        with self.connect() as conn:
            blob = conn.execute("SELECT profile FROM users WHERE uid=?", (user.uid,)).fetchone()[0]
        return user.read("profile", blob) if blob else {"memory": "", "email": "", "password": "",
                                                       "illustrations": False}

    def public(self, user):
        p = self.profile(user)
        return dict(uid=user.uid, username=user.name, memory=p["memory"], email=p["email"],
                    connected=bool(p["password"]), illustrations=bool(p.get("illustrations")))

    def mount(self, app):
        @app.post("/api/auth/{action}")
        def authenticate(action: Literal["register", "login"], data: Login, request: Request, response: Response):
            user = self.authenticate(data, action == "register")
            token = secrets.token_urlsafe(32)
            with self.lock:
                self.sessions.pop(request.cookies.get(COOKIE), None)
                self.sessions[token] = (time.monotonic() + LIFETIME, user)
            response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=LIFETIME)
            return self.public(user)

        @app.post("/api/logout")
        def logout(request: Request, response: Response):
            with self.lock:
                self.sessions.pop(request.cookies.get(COOKIE), None)
            response.delete_cookie(COOKIE)
            return {"ok": True}

        @app.get("/api/account")
        def account(request: Request):
            return self.public(request.state.actor)

        @app.post("/api/account")
        def update(data: Preferences, request: Request):
            user = request.state.actor
            prefs = self.profile(user)
            if data.action == "bind":
                email, password = data.email.strip(), data.password.get_secret_value()
                verify_nexent(email, password)
                prefs.update(email=email, password=password)
            elif data.action == "remove":
                prefs.update(email="", password="")
            prefs["memory"] = data.memory.strip()
            prefs["illustrations"] = data.illustrations
            with self.connect() as conn:
                conn.execute("UPDATE users SET profile=? WHERE uid=?", (user.seal("profile", prefs), user.uid))
            return self.public(user)
