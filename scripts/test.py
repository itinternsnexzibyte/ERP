"""TEST: runs every workflow from start to finish and keeps the records, so they can be opened in the ERP.

  python scripts/test.py run     run the workflows into the database saved_test (asks for --again if it already has records)
  python scripts/test.py open    open the saved records at http://localhost:8211

The records live in their own database on this computer. The company's real database is never used."""
import os, pathlib, subprocess, sys

import db

BACKEND = db.ROOT / "backend"
PY = next(p for p in (BACKEND / ".venv/Scripts/python.exe", BACKEND / ".venv/bin/python") if p.exists())
PW = next((x.split("=", 1)[1].strip() for x in db.ENV.read_text().splitlines() if x.startswith("TEST_PASSWORD=")), "Test-pass-1234") if db.ENV.exists() else "Test-pass-1234"  # for the 16 logins of these records only
PORT = "8211"


def main(what, again):
    db.start()
    secret = db.ENV.read_text().split("nexzibyte:")[1].split("@")[0]
    url = f"postgresql+psycopg://nexzibyte:{secret}@127.0.0.1:{db.PORT}/saved_test"
    # everything that could reach the real company or the outside is emptied
    env = {**os.environ, "DATABASE_URL": url, "TEST_DATABASE_URL": url, "NEON_AUTH_URL": "", "NEON_AUTH_JWKS_URL": "", "SMTP_HOST": "", "HTTPS": "0", "PUBLIC_URL": f"http://localhost:{PORT}", "PYTHONPATH": str(BACKEND)}
    subprocess.run([db.binary("createdb"), "-h", "127.0.0.1", "-p", db.PORT, "-U", "nexzibyte", "saved_test"], env={**env, "PGPASSWORD": secret}, stderr=subprocess.DEVNULL)
    code = lambda text: subprocess.run([str(PY), "-c", text], cwd=BACKEND, env={**env, "DEMO_PASSWORD": PW}, capture_output=True, text=True)
    full = code("from sqlalchemy import text; from app.db import engine\nwith engine.connect() as c: print(c.scalar(text(\"select to_regclass('companies') is not null\")))").stdout.strip() == "True"
    if what == "run":
        if full and not again:
            sys.exit("TEST already has saved records. To replace them: python scripts/test.py run --again")
        bad = subprocess.run([str(PY), "-m", "pytest", "tests/test_demo.py", "-v", "-p", "no:cacheprovider"], cwd=BACKEND, env={k: v for k, v in env.items() if k != "DEMO_PASSWORD"}).returncode
        done = code("from sqlalchemy import select\nfrom app import models as m, shared\nfrom app.db import SessionLocal\nwith SessionLocal() as db:\n    c = db.scalar(select(m.Company).order_by(m.Company.id)); c.name = 'TEST'\n    shared.sync(db); db.commit()")
        if done.returncode:
            sys.exit(done.stderr[-800:])
        print("\nTEST passed. The records are saved." if not bad else "\nTEST found a problem, shown above. The records up to there are saved.")
        sys.exit(bad)
    if not full:
        sys.exit("Nothing is saved yet. First: python scripts/test.py run")
    code("from app import shared\nfrom app.db import SessionLocal\nwith SessionLocal() as db:\n    shared.sync(db); db.commit()")  # logins added since the run
    print(f"Open http://localhost:{PORT} and choose Dashboards. Press Ctrl C here to stop.")
    try:
        subprocess.run([str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", PORT, "--log-level", "warning"], cwd=BACKEND, env={**env, "DEMO_PASSWORD": PW})
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("run", "open"):
        sys.exit(__doc__)
    main(sys.argv[1], "--again" in sys.argv)
