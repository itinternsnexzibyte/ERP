"""Command line.  python -m app.cli setup               create the first company and its owner
               python -m app.cli company NAME CODE   add another company for the same owner
               python -m app.cli access EMAIL        let someone who is locked out start again
               python -m app.cli supplier FILE       load a supplier, its products and its login from Excel"""
import argparse
import getpass
import re
import secrets
import subprocess
import sys

from sqlalchemy import select

from . import models as m
from . import neon
from . import shared
from .admin_api import ph
from .catalogue import load
from .core import mend_numbers
from .db import BACKEND, SessionLocal, settings
from .setup import add_user, new_company, sync_access


def migrate():
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)


def ask(question, pattern, hint, default=""):
    """Ask until the answer fits."""
    while True:
        answer = input(question).strip() or default
        if re.fullmatch(pattern, answer):
            return answer
        print(f"  {hint}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("setup")
    s.add_parser("migrate")
    c = s.add_parser("company")
    c.add_argument("name")
    c.add_argument("code")
    s.add_parser("access").add_argument("email")
    s.add_parser("supplier").add_argument("file")
    a = p.parse_args()
    migrate()
    with SessionLocal() as db:
        if a.cmd == "migrate":
            if db.scalar(select(m.Company.id).limit(1)):
                sync_access(db)
        elif a.cmd == "access":
            u = db.scalar(select(m.User).where(m.User.email == a.email.strip().lower())) or sys.exit("Nobody has this e-mail address.")
            code = secrets.token_urlsafe(9) + "7a"
            u.password_hash, u.neon_id, u.must_change_password, u.locked_until, u.failed_logins = ph.hash(code), None, True, None, 0
            print(f"They can choose a new password at {settings.public_url}/login" if neon.on() else f"Temporary password: {code}")
        elif a.cmd == "supplier":
            load(db, a.file)
        elif a.cmd == "company":
            first = db.scalar(select(m.Company).where(m.Company.is_demo.is_(False)).order_by(m.Company.id)) or sys.exit("Run setup first.")
            owners = db.execute(select(m.User).join(m.EmployeeProfile, m.EmployeeProfile.user_id == m.User.id).join(m.Role, m.Role.id == m.EmployeeProfile.role_id).where(m.EmployeeProfile.company_id == first.id, m.Role.key == "owner")).scalars().all()
            new = new_company(db, a.code.upper(), a.name)
            for u in owners:
                add_user(db, new, u.name, u.email, "owner", "")
        else:
            if db.scalar(select(m.Company.id).where(m.Company.is_demo.is_(False))):
                sys.exit("A company already exists. Use the company command to add another.")
            name = ask("Company name: ", r".{2,120}", "Enter the company's name.")
            code = ask("Short code, for example NXB: ", r"[A-Za-z0-9]{2,8}", "Use 2 to 8 letters or digits, without spaces.").upper()
            state = ask("GST state code, two digits. Telangana is 36, Andhra Pradesh 37 [36]: ", r"[0-9]{2}", "Only two digits, the first two of your GSTIN. Press Enter for 36.", "36")
            who = ask("Owner's name: ", r".{2,120}", "Enter the owner's name.")
            mail = ask("Owner's e-mail: ", r"[^@\s]+@[^@\s]+\.[^@\s]+", "Enter a full e-mail address. A code will be sent to it.")
            pw = secrets.token_urlsafe(9) + "7a" if neon.on() else getpass.getpass("Password, at least 10 characters with letters and numbers: ")
            if len(pw) < 10 or not re.search(r"\d", pw) or not re.search("[A-Za-z]", pw):
                sys.exit("The password is too weak. Nothing was created.")
            add_user(db, new_company(db, code, name, state), who, mail, "owner", pw)
            if neon.on():
                print(f"\nNow open {settings.public_url}/login and choose your password for {mail}.\n")
        mend_numbers(db)  # before the logins, which may need a new number
        shared.sync(db)
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()
