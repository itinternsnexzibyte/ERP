"""Neon Auth: only genuine tokens count, and only for people the administrator let in."""
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import neon
from app.main import app

HOST = "https://ep-test.neonauth.example.test"
REAL, FAKE = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()


def token(key=REAL, alg="EdDSA", **changes):
    t = int(time.time())
    claims = dict(sub="neon-1", email="new@test.test", emailVerified=True, iat=t, exp=t + 900, iss=HOST, aud=HOST) | changes
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=alg, headers={"kid": "k1"})


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setattr(neon, "URL", HOST + "/neondb/auth")
    monkeypatch.setattr(neon, "_keys", SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=REAL.public_key())))
    monkeypatch.setattr(neon, "sign_out", lambda jar: None)
    monkeypatch.setattr(neon, "send_code", lambda *a: None)


def test_only_genuine_tokens_pass(keys):
    assert neon.check(token())["sub"] == "neon-1"
    old = int(time.time()) - 3600
    for bad in (token(FAKE), token(iss="https://evil.test"), token(aud="https://evil.test"), token(iat=old, exp=old + 900), token(exp=None), token(sub=None),
                token("a-shared-secret-of-enough-length-for-hs256", "HS256"), token(None, "none"), "not.a.token"):
        with pytest.raises(HTTPException) as e:
            neon.check(bad)
        assert e.value.status_code == 401


def test_people_the_company_added_get_in(w, keys, monkeypatch):
    role = next(r["value"] for r in w.owner.get("/lookups")["roles"] if r["label"] == "Storekeeper")
    made = w.owner.post("/admin/users", name="New Person", email="new@test.test", role_id=role)
    assert made["join"] and "temporary_password" not in made
    who = {"t": token()}
    monkeypatch.setattr(neon, "sign_in", lambda e, p: (c, {}) if (c := neon.check(who["t"]))["emailVerified"] else None)
    c = TestClient(app, headers={"x-erp": "1"})

    def enter():
        return c.post("/api/auth/login", json=dict(email="new@test.test", password="x"))
    who["t"] = token(emailVerified=False)
    assert enter().json()["need"] == "code"
    who["t"] = token()
    assert enter().status_code == 200
    who["t"] = token(sub="neon-2")  # another account with the same address cannot take over
    assert enter().status_code == 403
    w.owner.post(f"/admin/users/{made['id']}/reset")  # the administrator lets them start again
    assert enter().status_code == 200


def test_added_by_the_administrator_means_no_sign_up(w, keys, monkeypatch):
    """First sign-in: they choose a password and confirm a code, and nobody has to approve anything."""
    role = next(r["value"] for r in w.owner.get("/lookups")["roles"] if r["label"] == "HR Manager")
    w.owner.post("/admin/users", name="Added Person", email="added@test.test", role_id=role)
    joined = []

    def sign_in(e, p):
        if not joined or joined[-1] == "waiting":
            raise HTTPException(401, {"message": "The e-mail or password is not right."})
        return neon.check(token(sub="neon-added", email="added@test.test")), {}
    monkeypatch.setattr(neon, "sign_in", sign_in)
    monkeypatch.setattr(neon, "join", lambda e, p, n: joined.append("waiting") or "confirm")
    monkeypatch.setattr(neon, "confirm", lambda e, code: joined.append("done"))
    c = TestClient(app, headers={"x-erp": "1"})
    enter = lambda p: c.post("/api/auth/login", json=dict(email="added@test.test", password=p, door="hr"))
    assert enter("short").json()["need"] == "choose" and not joined
    assert enter("Long-enough-1").json()["need"] == "code"
    assert c.post("/api/auth/confirm", json=dict(email="added@test.test", code="123456")).status_code == 200
    r = enter("Long-enough-1")
    assert r.status_code == 200 and r.json()["home"] == "/app/hr"
    assert not any(x["email"] == "added@test.test" for x in w.owner.get("/admin/users", waiting="true")["items"])


def test_someone_who_signs_up_waits_for_a_role(w, keys, monkeypatch):
    monkeypatch.setattr(neon, "join", lambda *a: "confirm")
    monkeypatch.setattr(neon, "sign_in", lambda e, p: (neon.check(token(sub="neon-9", email="walk.in@test.test")), {}))
    c, me = TestClient(app, headers={"x-erp": "1"}), dict(email="walk.in@test.test", password="Long-enough-1", door="system")
    for door in ("hr", "inventory", "dealer", ""):  # everyone else has to be added first
        assert c.post("/api/auth/join", json=me | {"door": door}).status_code == 403
        assert c.post("/api/auth/login", json=me | {"door": door}).status_code == 403
    assert not w.owner.get("/admin/users", waiting="true")["items"]
    assert c.post("/api/auth/join", json=me).json() == {"step": "confirm"}
    assert c.post("/api/auth/join", json=me | {"email": "nonsense"}).status_code >= 400
    for _ in range(2):  # trying again does not make a second account
        r = c.post("/api/auth/login", json=me)
        assert r.status_code == 403 and r.json()["need"] == "wait" and "erp_session" not in r.cookies
    assert c.get("/api/auth/me").status_code == 401
    rows = w.owner.get("/admin/users", waiting="true")["items"]
    assert [(r["email"], r["access"], r["role"]) for r in rows] == [("walk.in@test.test", "waiting", None)] and rows[0]["wants"] == "system"
    assert any("walk.in@test.test" in n["body"] for n in w.owner.get("/notifications")["items"])
    role = next(r["value"] for r in w.owner.get("/lookups")["roles"] if r["label"] == "Storekeeper")
    w.owner.put(f"/admin/users/{rows[0]['id']}", dict(name="Walk In", email="walk.in@test.test", role_id=role, active=True))
    assert c.post("/api/auth/login", json=me).status_code == 200
    assert not w.owner.get("/admin/users", waiting="true")["items"]


def test_neon_cookies_are_read():
    r = httpx.Response(200, headers=[("set-cookie", "__Secure-neon-auth.session_token=ab.c%2Bd%3D; Max-Age=60; Path=/; HttpOnly; Secure; SameSite=None; Partitioned"), ("set-cookie", "gone=; Max-Age=0")])
    assert neon.cookies_of(r) == {"__Secure-neon-auth.session_token": "ab.c%2Bd%3D"}


def test_ready_logins_open_their_dashboards_only_while_switched_on(w, monkeypatch):
    from sqlalchemy import select

    from app import models as m
    from app import shared
    from app.access import DOORS
    from app.core import email
    from app.db import SessionLocal, settings

    def start(password):
        monkeypatch.setattr(settings, "demo_password", password)
        with SessionLocal() as db:
            shared.sync(db)
            db.commit()

    def enter(door, password="Show@123"):
        c = TestClient(app, headers={"x-erp": "1"})
        return c, c.post("/api/auth/login", json={"email": shared.LOGINS[door][0], "password": password, "door": door})
    monkeypatch.setattr(neon, "sign_in", lambda *a: pytest.fail("shared logins never reach Neon"))
    assert enter("owner")[1].status_code == 401 and set(shared.LOGINS) == set(DOORS) - {"supplier"}
    start("Show@123")
    start("Show@123")  # every start repeats it
    monkeypatch.setattr(neon, "URL", HOST + "/neondb/auth")
    c = TestClient(app, headers={"x-erp": "1"})
    assert c.get("/api/auth/config").json()["logins"]["hr"] == {"email": "hr@company.com", "password": "Show@123"}
    for door in shared.LOGINS:
        _, page, need = DOORS[door]
        r = enter(door)[1]
        assert r.status_code == 200 and need in r.json()["permissions"], (door, r.text)
        assert r.json()["home"] in (page, "/app/warehouse"), (door, r.json()["home"])
        assert enter(door, "wrong")[1].status_code == 401
    boss = enter("owner")[0]
    assert boss.post("/api/auth/password", json={"current": "Show@123", "new": "Another-pass-1"}).status_code == 422 or boss.post("/api/auth/password", json={"current": "Show@123", "new": "Another-pass-1"}).status_code == 400
    assert c.post("/api/auth/forgot", json={"email": "owner@company.com"}).status_code >= 400
    with SessionLocal() as db:
        email(db, w.a, "owner@company.com", "x", "x")
        db.flush()
        assert not db.scalar(select(m.OutboxMessage.id).where(m.OutboxMessage.to_address == "owner@company.com"))
    monkeypatch.setattr(neon, "URL", "")
    start("")
    assert boss.get("/api/auth/me").status_code == 401 and enter("owner")[1].status_code == 401
    assert c.get("/api/auth/config").json()["logins"] == {}
