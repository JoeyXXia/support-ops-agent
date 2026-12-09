"""Process-local opaque sessions for explicitly configured synthetic seed accounts."""

import hashlib
import hmac
import json
import os
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from packages.tools.schemas import AuthContext

COOKIE = "supportops_session"
VISITOR_TTL = 1200
VISITOR_RUNS = 3
VISITOR_REQUESTS_PER_MINUTE = 60
VISITOR_JOINS_PER_MINUTE = 12


@dataclass
class Visitor:
    requests: deque = field(default_factory=deque)
    runs: int = 0


def rate_check(attempts, now, limit, detail):
    while attempts and attempts[0] <= now - 60:
        attempts.popleft()
    if len(attempts) >= limit:
        raise HTTPException(429, detail, headers={"Retry-After": "60"})
    attempts.append(now)


class Sessions:
    def __init__(self, *, clock=time.monotonic, ttl=3600):
        self.clock, self.ttl = clock, ttl
        self.tokens = {}
        self.attempts = deque()
        self.visitor_joins = deque()
        self.visitors = {}
        self.subjects = {}
        root = Path(__file__).resolve().parents[2]
        for tenant in json.loads((root / "data/demo/tenants.json").read_text(encoding="utf-8")):
            for user in tenant["users"]:
                self.subjects[user["id"]] = AuthContext(
                    user_id=user["id"],
                    tenant_id=tenant["id"],
                    role=user["role"],
                    assigned_tenant_ids=(tenant["id"],) if user["role"] == "support" else (),
                )
        self.salt = secrets.token_bytes(32)
        self.passwords = {}
        raw = os.getenv("SUPPORTOPS_DEMO_PASSWORDS", "")
        if raw:
            try:
                config = json.loads(raw)
                if not isinstance(config, dict) or set(config) != set(self.subjects):
                    raise ValueError
                if any(not isinstance(p, str) or not 12 <= len(p) <= 256 for p in config.values()):
                    raise ValueError
                if len(set(config.values())) != len(config):
                    raise ValueError
                self.passwords = {u: self._hash(p) for u, p in config.items()}
            except (ValueError, TypeError):
                raise ValueError("Invalid SUPPORTOPS_DEMO_PASSWORDS configuration") from None
        self.dummy = self._hash(secrets.token_urlsafe(32))

    def _hash(self, password):
        return hashlib.pbkdf2_hmac("sha256", password.encode(), self.salt, 600_000)

    @staticmethod
    def _key(token):
        return hashlib.sha256(token.encode()).digest()

    def issue(self, user_id):
        """Trusted server operation; HTTP callers must first authenticate."""
        return self._issue(self.subjects[user_id], self.ttl)

    def _issue(self, subject, ttl):
        now = self.clock()
        for key, (_, expiry) in list(self.tokens.items()):
            if expiry <= now:
                self.tokens.pop(key)
                self.visitors.pop(key, None)
        if len(self.tokens) >= 1024:
            raise HTTPException(503, "会话已满，请稍后重试。")
        token = secrets.token_urlsafe(32)
        self.tokens[self._key(token)] = (subject, now + ttl)
        return token

    def join_visitor(self, existing):
        key = self._key(existing or "")
        if key in self.visitors and self.tokens[key][1] > self.clock():
            return existing
        rate_check(
            self.visitor_joins, self.clock(), VISITOR_JOINS_PER_MINUTE, "访客创建过快，请稍后再试。"
        )
        space = f"visitor-{uuid4()}"
        token = self._issue(
            AuthContext(user_id=space, tenant_id=space, role="visitor"), VISITOR_TTL
        )
        self.visitors[self._key(token)] = Visitor()
        return token

    def visitor_request(self, token):
        visitor = self.visitors[self._key(token)]
        rate_check(
            visitor.requests,
            self.clock(),
            VISITOR_REQUESTS_PER_MINUTE,
            "请求过于频繁，请稍后再试。",
        )
        return visitor

    def active_visitors(self):
        now = self.clock()
        return {
            subject.user_id
            for subject, expiry in self.tokens.values()
            if subject.role == "visitor" and expiry > now
        }

    def login(self, username, password):
        if not self.passwords:
            raise HTTPException(503, "请先配置本机种子账号口令。")
        now = self.clock()
        while self.attempts and self.attempts[0] <= now - 60:
            self.attempts.popleft()
        if len(self.attempts) >= 20:
            raise HTTPException(429, "登录尝试过多，请稍后重试。")
        self.attempts.append(now)
        expected = self.passwords.get(username, self.dummy)
        valid = hmac.compare_digest(self._hash(password), expected)
        if not valid or username not in self.passwords:
            raise HTTPException(401, "账号或口令不正确。")
        return self.issue(username)

    def resolve(self, token):
        key = self._key(token or "")
        saved = self.tokens.get(key)
        if saved is None or saved[1] <= self.clock():
            self.tokens.pop(key, None)
            self.visitors.pop(key, None)
            raise HTTPException(401, "请登录，或重新登录已过期的会话。")
        return saved[0]

    def revoke(self, token):
        key = self._key(token or "")
        self.tokens.pop(key, None)
        self.visitors.pop(key, None)
