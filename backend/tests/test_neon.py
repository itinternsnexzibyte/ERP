"""Neon Auth: only genuine tokens count, and only for people the company invited."""
import time
from types import SimpleNamespace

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


def test_neon_account_needs_an_invitation(w, keys, monkeypatch):
    role = next(r["value"] for r in w.owner.get("/lookups")["roles"] if r["label"] == "Storekeeper")
    made = w.owner.post("/admin/users", name="New Person", email="new@test.test", role_id=role)
    assert made["invitation"]
    who = {"t": token()}
    monkeypatch.setattr(neon, "sign_in", lambda e, p: (c, {}) if (c := neon.check(who["t"]))["emailVerified"] else None)
    c = TestClient(app, headers={"x-erp": "1"})

    def enter(**more):
        return c.post("/api/auth/login", json=dict(email="new@test.test", password="x", **more))
    assert enter().json()["need"] == "invite"
    assert enter(invite="wrong").status_code == 403
    who["t"] = token(emailVerified=False)
    assert enter(invite=made["temporary_password"]).json()["need"] == "code"
    who["t"] = token(sub="stranger", email="stranger@test.test")
    assert enter(invite=made["temporary_password"]).status_code == 403
    who["t"] = token()
    assert enter(invite=made["temporary_password"]).status_code == 200
    assert enter().status_code == 200  # linked now, no invitation needed
    who["t"] = token(sub="neon-2")  # another account with the same address cannot take over
    assert enter(invite=made["temporary_password"]).status_code == 403
