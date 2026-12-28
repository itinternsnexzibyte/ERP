"""Command line.  python -m app.cli setup            create the first company and its owner
                    python -m app.cli company NAME CODE  add another company for the same owner"""
import argparse
import getpass
import re
import subprocess
import sys

from sqlalchemy import select

from . import models as m
from .db import BACKEND, SessionLocal
from .setup import add_user, new_company


def migrate():
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("setup")
    s.add_parser("migrate")
    c = s.add_parser("company")
    c.add_argument("name")
    c.add_argument("code")
    a = p.parse_args()
    migrate()
    if a.cmd == "migrate":
        return
    with SessionLocal() as db:
        if a.cmd == "company":
            first = db.scalar(select(m.Company).where(m.Company.is_demo.is_(False)).order_by(m.Company.id)) or sys.exit("Run setup first.")
            owners = db.execute(select(m.User).join(m.EmployeeProfile, m.EmployeeProfile.user_id == m.User.id).join(m.Role, m.Role.id == m.EmployeeProfile.role_id).where(m.EmployeeProfile.company_id == first.id, m.Role.key == "owner")).scalars().all()
            new = new_company(db, a.code.upper(), a.name)
            for u in owners:
                add_user(db, new, u.name, u.email, "owner", "")
        else:
            if db.scalar(select(m.Company.id).where(m.Company.is_demo.is_(False))):
                sys.exit("A company already exists. Use the company command to add another.")
            name, code = input("Company name: ").strip(), input("Short code, for example NXB: ").strip().upper()
            state = input("GST state code [36]: ").strip() or "36"
            who, mail = input("Owner's name: ").strip(), input("Owner's e-mail: ").strip()
            pw = getpass.getpass("Password, at least 10 characters with letters and numbers: ")
            if not (name and code and who and "@" in mail) or len(pw) < 10 or not re.search(r"\d", pw) or not re.search("[A-Za-z]", pw):
                sys.exit("Something is missing, or the password is too weak. Nothing was created.")
            add_user(db, new_company(db, code, name, state), who, mail, "owner", pw)
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()
