"""One ready login for each dashboard, for showing the ERP. They exist only while DEMO_PASSWORD is set on the server.

The sign-in pages then show the address and password to every visitor, so the setting is for demonstrations.
Taking it away switches the logins off and signs out whoever is using them. Nothing is ever sent to these addresses."""
import secrets

from sqlalchemy import select, update

from . import models as m
from .db import now, settings

# dashboard: (address, name, role)
LOGINS = {
    "owner": ("owner@company.com", "Owner", "owner"), "accounts": ("accounts@company.com", "Accounts", "accounts_manager"), "sales": ("sales@company.com", "Sales Manager", "sales_manager"),
    "field": ("employee@company.com", "Field Sales", "field_executive"), "dealer": ("dealer@company.com", "Dealer", "dealer"), "purchase": ("purchase@company.com", "Purchase", "purchase_manager"),
    "inventory": ("inventory@company.com", "Inventory", "inventory_manager"), "hr": ("hr@company.com", "HR", "hr_manager"), "performance": ("performance@company.com", "Performance", "performance_manager"),
    "bank": ("treasury@company.com", "Treasury", "treasury"), "make": ("production@company.com", "Production", "production_manager"), "service": ("service@company.com", "Service", "service_manager"),
    "marketing": ("marketing@company.com", "Marketing", "marketing_manager"), "audit": ("auditor@company.com", "Auditor", "auditor"), "system": ("sysadmin@company.com", "System Administrator", "it_admin"),
    "supplier": ("supplier@company.com", "Supplier", "supplier"),
}
ADDRESSES = {address for address, _, _ in LOGINS.values()}
MARK = "shared"  # kept where a password would be: these logins have none of their own


def is_shared(address):
    return bool(settings.demo_password) and address.strip().lower() in ADDRESSES


def fits(password):
    return secrets.compare_digest(password.encode(), settings.demo_password.encode())


def for_pages():
    return {door: {"email": address, "password": settings.demo_password} for door, (address, _, _) in LOGINS.items()} if settings.demo_password else {}


def sync(db):
    """Runs at every start. A login that was already prepared keeps what the administrator changed about it."""
    if not settings.demo_password:
        gone = list(db.scalars(select(m.User.id).where(m.User.email.in_(ADDRESSES), m.User.password_hash == MARK)))
        db.execute(update(m.User).where(m.User.id.in_(gone)).values(active=False))
        db.execute(update(m.Session).where(m.Session.user_id.in_(gone), m.Session.revoked_at.is_(None)).values(revoked_at=now()))
        return
    company = db.scalar(select(m.Company).where(m.Company.active).order_by(m.Company.id).limit(1))
    if not company:
        return
    roles = {r.key: r.id for r in db.scalars(select(m.Role))}
    for address, name, role in LOGINS.values():
        user = db.scalar(select(m.User).where(m.User.email == address))
        if not user:
            user = m.User(email=address, name=name)
            db.add(user)
        ready = user.password_hash == MARK
        user.password_hash, user.active, user.must_change_password, user.neon_id = MARK, True, False, None
        db.flush()
        place = db.scalar(select(m.EmployeeProfile).where(m.EmployeeProfile.user_id == user.id, m.EmployeeProfile.company_id == company.id))
        if place and ready:
            continue
        place = place or m.EmployeeProfile(company_id=company.id, user_id=user.id, warehouse_ids=[])
        place.role_id, place.active = roles[role], True
        place.supplier_id = supplier(db, company).id if role == "supplier" else None
        place.customer_id = dealer(db, company).id if role == "dealer" else None
        db.add(place)
    db.flush()


def dealer(db, company):
    """The dealer portal always belongs to one customer, so its login needs one."""
    K = m.Customer
    k = db.scalar(select(K).where(K.company_id == company.id, K.code == "DEALER"))
    if not k:
        k = K(company_id=company.id, code="DEALER", name="Dealer login", state_code=company.state_code, credit_limit=0, notes="Made for the shared dealer login.")
        db.add(k)
        db.flush()
    return k


def supplier(db, company):
    """The same for the supplier portal. It is a supplier of its own, so no real supplier's orders and prices are shown."""
    S = m.Supplier
    s = db.scalar(select(S).where(S.company_id == company.id, S.code == "SUPPLIER"))
    if not s:
        s = S(company_id=company.id, code="SUPPLIER", name="Supplier login", state_code=company.state_code, approved=True)
        db.add(s)
        db.flush()
    return s
