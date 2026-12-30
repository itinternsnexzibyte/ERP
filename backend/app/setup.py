"""First-time setup: permissions, roles, and the starting lists a new company needs. No business data."""
from sqlalchemy import select

from . import models as m
from .access import PERMISSIONS, ROLES
from .admin_api import ph

STAGES = [("New", 10, "open"), ("Contacted", 20, "open"), ("Qualified", 40, "open"), ("Proposal", 60, "open"), ("Negotiation", 80, "open"), ("Won", 100, "won"), ("Lost", 0, "lost")]
SOURCES = ["Website", "Referral", "Walk-in", "Phone enquiry", "WhatsApp", "Exhibition", "Field visit", "Existing customer", "Other"]
UNITS = [("NOS", "Numbers"), ("KG", "Kilograms"), ("MTR", "Metres"), ("LTR", "Litres"), ("BOX", "Box"), ("PKT", "Packet"), ("SET", "Set"), ("ROLL", "Roll"), ("BAG", "Bag")]
# Starting approval limits. The owner changes them in Settings. Quotation and order limits are discount percentages.
RULES = [("quotation", 1, 5, "sales_manager"), ("quotation", 2, 15, "owner"), ("order", 1, 5, "sales_manager"), ("order", 2, 15, "owner"), ("requisition", 1, 0, "purchase_manager"), ("rfq", 1, 0, "purchase_manager"),
         ("po", 1, 50000, "purchase_manager"), ("po", 2, 500000, "owner"), ("transfer", 1, 100000, "inventory_manager"), ("adjustment", 1, 0, "inventory_manager"), ("purchase_return", 1, 0, "purchase_manager"), ("credit_change", 1, 0, "owner"), ("credit_release", 1, 0, "sales_manager"), ("po_cancel", 1, 0, "purchase_manager"), ("field_receipt", 1, 0, "accountant"), ("sales_return", 1, 0, "sales_manager"), ("incentive", 1, 0, "sales_manager"), ("incentive", 2, 0, "hr_manager"), ("incentive", 3, 0, "accounts_manager"), ("clawback", 1, 0, "sales_manager"), ("clawback", 2, 0, "hr_manager"), ("attribution", 1, 0, "sales_manager"), ("bank_recon", 1, 0, "accounts_manager"),
         ("voucher", 1, 50000, "owner"), ("expense", 1, 0, "accountant"), ("expense", 2, 25000, "owner"), ("note", 1, 0, "owner"), ("budget", 1, 0, "owner"), ("payroll", 1, 0, "owner"), ("pay_item", 1, 0, "hr_manager"), ("staff_loan", 1, 0, "owner"), ("price_change", 1, 0, "owner"), ("leave", 1, 0, "hr_manager")]


def sync_access(db):
    """Add missing permissions and roles. Roles someone has edited keep their edits."""
    if x := db.scalar(select(m.Role).where(m.Role.key == "supplier", m.Role.name == "Supplier")):
        x.name = "Supplier Admin"  # it has the two smaller supplier roles beside it now
    have = {p.key: p for p in db.scalars(select(m.Permission))}
    old = set(have)
    for area, group in PERMISSIONS.items():
        for key, label in group.items():
            if key not in have:
                have[key] = m.Permission(key=key, label=label, area=area)
                db.add(have[key])
    roles = {r.key: r for r in db.scalars(select(m.Role))}
    for key, (name, scope, home, perms) in ROLES.items():
        if key not in roles:
            roles[key] = m.Role(key=key, name=name, scope=scope, home=home, permissions=[have[p] for p in dict.fromkeys(perms)])
            db.add(roles[key])
        elif key in ("owner", "admin"):
            roles[key].permissions = [have[p] for p in perms]
        else:  # an update of the app brought new permissions: give them to the roles that need them
            roles[key].permissions += [have[p] for p in dict.fromkeys(perms) if p not in old]
    db.flush()
    known = {(c, t) for c, t in db.execute(select(m.ApprovalRule.company_id, m.ApprovalRule.doc_type))}
    for c in {c for c, _ in known}:
        db.add_all([m.ApprovalRule(company_id=c, doc_type=t, level=l, min_value=v, role_id=roles[r].id) for t, l, v, r in RULES if (c, t) not in known])
    db.flush()
    return roles


def new_company(db, code, name, state_code="36", is_demo=False, **more):
    roles = sync_access(db)
    c = m.Company(code=code, name=name, state_code=state_code, is_demo=is_demo, settings={}, **more)
    db.add(c)
    db.flush()
    db.add_all([m.PipelineStage(company_id=c.id, name=n, probability=p, kind=k, position=i) for i, (n, p, k) in enumerate(STAGES)])
    db.add_all([m.LeadSource(company_id=c.id, name=n) for n in SOURCES])
    db.add_all([m.ApprovalRule(company_id=c.id, doc_type=t, level=l, min_value=v, role_id=roles[r].id) for t, l, v, r in RULES])
    units = set(db.scalars(select(m.ProductUnit.code)))
    db.add_all([m.ProductUnit(code=a, name=b) for a, b in UNITS if a not in units])
    db.flush()
    return c


def add_user(db, company, name, email, role, password, must_change=False, **profile):
    r = db.scalar(select(m.Role).where(m.Role.key == role))
    u = db.scalar(select(m.User).where(m.User.email == email.lower()))
    if not u:
        u = m.User(name=name, email=email.lower(), password_hash=ph.hash(password), must_change_password=must_change)
        db.add(u)
        db.flush()
    db.add(m.EmployeeProfile(company_id=company.id, user_id=u.id, role_id=r.id, **profile))
    db.flush()
    return u
