"""Private PostgreSQL cluster for this project. Usage: python scripts/db.py start|stop|status

Uses the PostgreSQL binaries already installed, but its own data folder and port (5440),
so an existing server on 5432 is never touched. The password is generated on first run
and kept in backend/.env, which git ignores."""
import glob, os, pathlib, secrets, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA, ENV, PORT = ROOT / ".pgdata", ROOT / "backend" / ".env", os.environ.get("ERP_PG_PORT", "5440")


def binary(name):
    found = shutil.which(name)
    if found:
        return found
    hits = sorted(glob.glob(rf"C:\Program Files\PostgreSQL\*\bin\{name}.exe") + glob.glob(f"/usr/lib/postgresql/*/bin/{name}"))
    if not hits:
        sys.exit(f"{name} not found. Install PostgreSQL 15 or newer.")
    return hits[-1]


def run(*args, env=None, check=True):
    return subprocess.run(args, check=check, env={**os.environ, **(env or {})}, stdout=subprocess.DEVNULL).returncode


def init():
    pw = secrets.token_urlsafe(24)
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".pw") as f:
        f.write(pw)
    try:
        run(binary("initdb"), "-D", str(DATA), "-U", "nexzibyte", "-E", "UTF8", "--locale=C", "-A", "scram-sha-256", f"--pwfile={f.name}")
    finally:
        os.unlink(f.name)
    ENV.write_text(f"DATABASE_URL=postgresql+psycopg://nexzibyte:{pw}@127.0.0.1:{PORT}/nexzibyte\n"
                   f"TEST_DATABASE_URL=postgresql+psycopg://nexzibyte:{pw}@127.0.0.1:{PORT}/nexzibyte_test\n", encoding="utf8")
    return pw


def start():
    pw = init() if not DATA.exists() else ENV.read_text().split("nexzibyte:")[1].split("@")[0]
    if run(binary("pg_ctl"), "-D", str(DATA), "status", check=False) != 0:
        run(binary("pg_ctl"), "-D", str(DATA), "-w", "-l", str(ROOT / ".pgdata" / "server.log"), "-o", f"-p {PORT} -h 127.0.0.1", "start")
    for name in ("nexzibyte", "nexzibyte_test"):
        subprocess.run([binary("createdb"), "-h", "127.0.0.1", "-p", PORT, "-U", "nexzibyte", name],
                       env={**os.environ, "PGPASSWORD": pw}, stderr=subprocess.DEVNULL)
    print(f"PostgreSQL ready on 127.0.0.1:{PORT}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "start"
    if cmd == "start":
        start()
    else:
        sys.exit(run(binary("pg_ctl"), "-D", str(DATA), *(["-m", "fast", "stop"] if cmd == "stop" else ["status"]), check=False))
