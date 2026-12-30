"""Application entry point: middleware, routers, live updates and the built web app."""
import asyncio
import json
import logging
import pathlib
import time
from contextlib import asynccontextmanager
from decimal import Decimal

import psycopg
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import ENCODERS_BY_TYPE
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from . import accounts_api, admin_api, auditor, boards_api, controls, crm, dash_api, dealer_api, docs_api, engine as registers, field_api, inventory_api, invoice_mail, invoices, jobs, mobile, modules, ops_api, pay_online, people, portal_api, purchase_api, purchase_desk, quote_mail, reports_api, reports_more, sales_api, sales_desk, stock_desk, workflow  # noqa: F401
from . import models as m
from .core import session_of
from .db import SessionLocal, engine, settings

log = logging.getLogger("erp")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
ENCODERS_BY_TYPE[Decimal] = float
WEB = pathlib.Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


class Hub:
    """Open screens. Messages say what changed, never the data; each screen then asks the API, which checks permissions."""
    def __init__(self):
        self.open: dict[WebSocket, dict] = {}

    async def send(self, raw):
        e = json.loads(raw)
        for ws, who in list(self.open.items()):
            if who["company"] != e["c"] or (e["u"] and e["u"] != who["user"]) or (who["supplier"] and not e["u"] and e["s"] != who["supplier"]):
                continue
            try:
                await ws.send_json({"topic": e["t"], "id": e["id"]})
            except Exception:
                self.open.pop(ws, None)


hub = Hub()


def pg_dsn():
    return engine.url.set(drivername="postgresql").render_as_string(hide_password=False)


QUIET_AFTER, QUIET_JOBS = 240, 3600  # seconds
last_used = time.monotonic()


def resting():
    """True when the database should be left alone: nobody has used the app for a few minutes."""
    return settings.db_sleeps and time.monotonic() - last_used > QUIET_AFTER


def listen_blocking(loop, stop):
    """LISTEN on its own thread: async psycopg does not run on the default Windows event loop."""
    while not stop.is_set():
        if resting():
            time.sleep(0.5)
            continue
        try:
            with psycopg.connect(pg_dsn(), autocommit=True) as c:
                c.execute("listen erp")
                while not stop.is_set() and not resting():
                    for n in c.notifies(timeout=1):
                        asyncio.run_coroutine_threadsafe(hub.send(n.payload), loop)
        except psycopg.Error:
            log.warning("Live updates lost the database, trying again")
            time.sleep(2)


async def every(seconds, fn, wait):
    await asyncio.sleep(wait)
    ran = -QUIET_JOBS
    while True:
        try:
            if not resting() or time.monotonic() - ran > QUIET_JOBS:
                ran = time.monotonic()
                await asyncio.to_thread(fn)
        except Exception:
            log.exception("Background job failed")
        await asyncio.sleep(seconds)


@asynccontextmanager
async def lifespan(_):
    import threading
    stop = threading.Event()
    threading.Thread(target=listen_blocking, args=(asyncio.get_running_loop(), stop), daemon=True).start()
    tasks = [asyncio.create_task(every(60, jobs.run_sweep, 3)), asyncio.create_task(every(15, jobs.send_mail, 5))]
    yield
    stop.set()
    [t.cancel() for t in tasks]


app = FastAPI(title="Bhavya Sales Corporation ERP", version="1.0.0", lifespan=lifespan, docs_url=None if settings.https else "/api/docs", openapi_url=None if settings.https else "/api/openapi.json", redoc_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    global last_used
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        last_used = time.monotonic()
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-erp") != "1" and not request.url.path.startswith("/api/hooks/"):
        return JSONResponse({"message": "This request did not come from the app."}, 403)  # stops cross-site form posts
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"  # the map service asks for the site's address; pages and queries are never sent
    r.headers["Permissions-Policy"] = "geolocation=(self), camera=(self), microphone=()"
    if request.url.path.startswith("/api/") and "cache-control" not in r.headers:
        r.headers["Cache-Control"] = "no-store"
    if settings.https:
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    return r


@app.exception_handler(RequestValidationError)
async def invalid(_, e):
    fields = {}
    for x in e.errors():
        key = ".".join(str(p) for p in x["loc"] if p != "body") or "form"
        msg = x["msg"].replace("Value error, ", "")
        fields[key] = {"missing": "This is needed.", "string_too_short": "This is too short.", "greater_than": "Must be more than " + str(x.get("ctx", {}).get("gt", 0)) + ".", "string_pattern_mismatch": "The format is not right."}.get(x["type"], msg)
    first = next(iter(fields.items()), ("", "Check the form."))
    return JSONResponse({"message": f"{first[0].split('.')[-1].replace('_', ' ').capitalize()}: {first[1]}", "fields": fields}, 422)


@app.exception_handler(IntegrityError)
async def clash(_, e):
    log.warning("Constraint refused a change: %s", e.orig)
    name = getattr(getattr(e.orig, "diag", None), "constraint_name", "") or ""
    if name.startswith("uq_"):
        return JSONResponse({"message": "This already exists, or was already posted."}, 409)
    if name.startswith("fk_"):
        return JSONResponse({"message": "A linked record does not exist, or this record is in use."}, 409)
    return JSONResponse({"message": "The database refused this change because the figures would not add up."}, 409)


@app.exception_handler(DBAPIError)
async def busy(_, e):
    if getattr(e.orig, "sqlstate", "") in ("40P01", "40001", "55P03"):
        return JSONResponse({"message": "Someone else is changing the same record. Please try again."}, 409)
    log.exception("Database error", exc_info=e)
    return JSONResponse({"message": "Something went wrong on the server. Nothing was saved."}, 500)


@app.exception_handler(Exception)
async def crash(_, e):
    log.exception("Unhandled error", exc_info=e)
    return JSONResponse({"message": "Something went wrong on the server. Nothing was saved."}, 500)


from starlette.exceptions import HTTPException as Http  # noqa: E402


@app.exception_handler(Http)
async def refused(_, e):
    return JSONResponse(e.detail if isinstance(e.detail, dict) else {"message": str(e.detail)}, e.status_code)


for mod in (admin_api, auditor, crm, people, purchase_desk, stock_desk, sales_desk, mobile, quote_mail, sales_api, field_api, workflow, inventory_api, purchase_api, controls, portal_api, dealer_api, pay_online, accounts_api, invoice_mail, invoices, ops_api, boards_api, dash_api, reports_api, docs_api, registers):
    app.include_router(mod.api, prefix="/api")


@app.get("/api/health", tags=["Service"])
def health():
    if not resting():
        with SessionLocal() as db:
            db.execute(text("select 1"))
    return {"ok": True}


@app.websocket("/api/live")
async def live(ws: WebSocket):
    origin, host = ws.headers.get("origin", ""), ws.headers.get("x-forwarded-host") or ws.headers.get("host", "")
    if origin and origin.split("://")[-1] != host and origin != settings.public_url:
        return await ws.close(4403)

    def outside(db, s):
        """Portal logins hear only about their own records. A dealer's screens refresh by their own notifications."""
        p = db.scalar(select(m.EmployeeProfile).where(m.EmployeeProfile.user_id == s.user_id, m.EmployeeProfile.company_id == s.company_id))
        return p and (p.supplier_id or (-1 if p.customer_id else None))

    def who():
        with SessionLocal() as db:
            s = session_of(db, ws.cookies.get("erp_session"))
            return s and dict(user=s.user_id, company=s.company_id, supplier=outside(db, s))
    me = await asyncio.to_thread(who)
    await ws.accept()
    if not me:
        return await ws.close(4401)
    hub.open[ws] = me
    try:
        while True:
            await ws.receive_text()
            if not await asyncio.to_thread(who):  # the session ended; stop sending
                return await ws.close(4401)
            await ws.send_json({"topic": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        hub.open.pop(ws, None)


@app.get("/{path:path}", include_in_schema=False)
def web(path: str):
    if path.startswith("api/"):
        return JSONResponse({"message": "Not found"}, 404)
    f = (WEB / path).resolve()
    if path and f.is_relative_to(WEB) and f.is_file():
        return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {"Cache-Control": "no-cache"} if path == "sw.js" else None)
    index = WEB / "index.html"
    return FileResponse(index, headers={"Cache-Control": "no-cache"}) if index.is_file() else JSONResponse({"message": "The web app is not built yet. Run npm run build in frontend."}, 503)
