"""Every table. Products are shared by the group; everything else belongs to one company."""
from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, Numeric, Text,
                        UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import mapped_column, relationship

from .db import Base, Owned, Stamped, fk, money, now, num, text, when


def flag(default=False):
    return mapped_column(Boolean, nullable=False, default=default)


def day(null=True):
    return mapped_column(Date, nullable=null)


def status(default="draft"):
    return text(30, null=False, default=default, index=True)


def long():
    return mapped_column(Text)


def lines(model, key, order=None):
    return relationship(model, foreign_keys=f"{model}.{key}", order_by=order or f"{model}.id", cascade="all, delete-orphan", lazy="selectin")


# ---------------------------------------------------------------- organisation and identity
class Company(Base, Stamped):
    __tablename__ = "companies"
    code = text(12, null=False, unique=True)
    name = text(null=False)
    gstin = text(20)
    state_code = text(4, null=False, default="36")
    address = text(400)
    phone = text(30)
    email = text(120)
    settings = mapped_column(JSONB, nullable=False, default=dict)
    is_demo = flag()
    active = flag(True)


class Branch(Base, Owned):
    __tablename__ = "branches"
    code = text(12, null=False)
    name = text(null=False)
    address = text(400)
    active = flag(True)
    __table_args__ = (UniqueConstraint("company_id", "code"),)


class Department(Base, Owned):
    __tablename__ = "departments"
    name = text(100, null=False)
    __table_args__ = (UniqueConstraint("company_id", "name"),)


class User(Base, Stamped):
    __tablename__ = "users"
    email = text(160, null=False, unique=True)
    name = text(120, null=False)
    phone = text(30)
    password_hash = text(200, null=False)
    neon_id = text(80, unique=True)
    active = flag(True)
    must_change_password = flag()
    failed_logins = mapped_column(Integer, nullable=False, default=0)
    locked_until = when()
    last_login_at = when()


class Session(Base):
    __tablename__ = "sessions"
    token_hash = text(64, null=False, unique=True)
    user_id = fk("users.id")
    company_id = fk("companies.id")
    created_at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False)
    expires_at = when(False)
    revoked_at = when()
    ip = text(60)
    agent = text(300)
    device = text(64)  # the phone or browser, see mobile.py
    __table_args__ = (Index("ix_sessions_device", "device"),)


class PasswordReset(Base):
    __tablename__ = "password_resets"
    token_hash = text(64, null=False, unique=True)
    user_id = fk("users.id")
    expires_at = when(False)
    used_at = when()


class Permission(Base):
    __tablename__ = "permissions"
    key = text(60, null=False, unique=True)
    label = text(160, null=False)
    area = text(40, null=False)


class Role(Base, Stamped):
    __tablename__ = "roles"
    key = text(40, null=False, unique=True)
    name = text(80, null=False)
    scope = text(10, null=False, default="own")  # sales records: all, team, own
    home = text(60, null=False, default="/app")
    permissions = relationship("Permission", secondary="role_permissions", lazy="selectin")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id = fk("roles.id")
    permission_id = fk("permissions.id")
    __table_args__ = (UniqueConstraint("role_id", "permission_id"),)


class Team(Base, Owned):
    __tablename__ = "teams"
    name = text(100, null=False)
    leader_id = fk("users.id", True)
    active = flag(True)
    __table_args__ = (UniqueConstraint("company_id", "name"),)


class EmployeeProfile(Base, Owned):
    """A user's place in one company: role, team, manager, and (for portal logins) supplier."""
    __tablename__ = "employee_profiles"
    user_id = fk("users.id")
    role_id = fk("roles.id")
    team_id = fk("teams.id", True)
    branch_id = fk("branches.id", True)
    department_id = fk("departments.id", True)
    manager_id = fk("users.id", True)
    supplier_id = fk("suppliers.id", True)
    customer_id = fk("customers.id", True)  # dealer portal logins
    wants = text(20)  # the dashboard a person asked for when signing up
    warehouse_ids = mapped_column(JSONB, nullable=False, default=list)  # empty means every warehouse
    code = text(20)
    title = text(100)
    location_consent_at = when()
    active = flag(True)
    __table_args__ = (UniqueConstraint("company_id", "user_id"),)


class DocSequence(Base):
    __tablename__ = "doc_sequences"
    company_id = fk("companies.id")
    prefix = text(12, null=False)
    year = text(9, null=False)
    next_no = mapped_column(Integer, nullable=False, default=1)
    __table_args__ = (UniqueConstraint("company_id", "prefix", "year"),)


# ---------------------------------------------------------------- platform
class AuditLog(Base):
    """Append-only. A database trigger refuses updates and deletes."""
    __tablename__ = "audit_logs"
    company_id = mapped_column(Integer, index=True)
    user_id = mapped_column(Integer, index=True)
    at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False, index=True)
    action = text(20, null=False)
    entity = text(60, null=False)
    entity_id = mapped_column(Integer)
    changes = mapped_column(JSONB, nullable=False, default=dict)
    ip = text(60)
    __table_args__ = (Index("ix_audit_entity", "entity", "entity_id"),)


class StatusHistory(Base):
    __tablename__ = "status_history"
    company_id = fk("companies.id")
    doc_type = text(40, null=False)
    doc_id = mapped_column(Integer, nullable=False)
    from_status = text(30)
    to_status = text(30, null=False)
    note = text(500)
    user_id = fk("users.id", True)
    at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False)
    __table_args__ = (Index("ix_status_doc", "doc_type", "doc_id"),)


class Notification(Base):
    __tablename__ = "notifications"
    company_id = fk("companies.id")
    user_id = fk("users.id")
    at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False)
    title = text(200, null=False)
    body = text(500)
    tone = text(12, null=False, default="info")
    link = text(200)
    read_at = when()
    dedupe = text(120, index=True)


class OutboxMessage(Base):
    """E-mails waiting to go out. Kept with their result, retried with back-off."""
    __tablename__ = "outbox_messages"
    company_id = fk("companies.id", True)
    channel = text(20, null=False, default="email")
    to_address = text(200, null=False)
    subject = text(300)
    body = long()
    status = status("queued")
    attempts = mapped_column(Integer, nullable=False, default=0)
    next_try_at = when()
    error = text(500)
    html = long()
    reply_to = text(200)
    file_name = text(200)
    file = mapped_column(LargeBinary, deferred=True)  # emptied once the mail has left
    tell_id = mapped_column(ForeignKey("users.id"))  # who hears about it when it cannot be delivered
    link = text(200)
    at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False)


class Attachment(Base, Owned):
    __tablename__ = "attachments"
    entity = text(40, null=False)
    entity_id = mapped_column(Integer, nullable=False)
    kind = text(60)
    filename = text(255, null=False)
    path = text(300, null=False)
    mime = text(120)
    size = mapped_column(BigInteger, nullable=False, default=0)
    supplier_id = fk("suppliers.id", True)
    expires_on = day()
    __table_args__ = (Index("ix_attachment_entity", "entity", "entity_id"),)


class ApprovalRule(Base, Owned):
    """Measure is an amount for most documents and a discount % for quotations."""
    __tablename__ = "approval_rules"
    doc_type = text(40, null=False, index=True)
    level = mapped_column(Integer, nullable=False, default=1)
    min_value = money()
    role_id = fk("roles.id")
    active = flag(True)


class ApprovalRequest(Base, Owned):
    __tablename__ = "approval_requests"
    doc_type = text(40, null=False)
    doc_id = mapped_column(Integer, nullable=False)
    doc_no = text(40)
    title = text(300)
    amount = money()
    level = mapped_column(Integer, nullable=False, default=1)
    role_id = fk("roles.id")
    status = status("pending")
    requested_by = fk("users.id")
    decided_by = fk("users.id", True)
    decided_at = when()
    reason = text(500)
    escalated_at = when()
    __table_args__ = (Index("ix_approval_doc", "doc_type", "doc_id"),)


class ApprovalDelegation(Base, Owned):
    __tablename__ = "approval_delegations"
    from_user_id = fk("users.id")
    to_user_id = fk("users.id")
    starts_on = day(False)
    ends_on = day(False)
    reason = text(300)


# ---------------------------------------------------------------- shared masters
class ProductCategory(Base, Stamped):
    __tablename__ = "product_categories"
    name = text(100, null=False)
    parent_id = fk("product_categories.id", True)
    __table_args__ = (UniqueConstraint("name", "parent_id", postgresql_nulls_not_distinct=True),)


class ProductUnit(Base, Stamped):
    __tablename__ = "product_units"
    code = text(12, null=False, unique=True)
    name = text(60, null=False)


class Product(Base, Stamped):
    __tablename__ = "products"
    sku = text(40, null=False, unique=True)
    name = text(null=False, index=True)
    description = long()
    category_id = fk("product_categories.id", True)
    brand = text(80, index=True)
    model = text(80)
    attributes = mapped_column(JSONB, nullable=False, default=dict)
    unit_id = fk("product_units.id")
    purchase_unit_id = fk("product_units.id", True)
    purchase_factor = mapped_column(Numeric(16, 4), nullable=False, default=1)  # stock units in one purchase unit
    barcode = text(60, unique=True)
    hsn = text(12)
    tax_rate = mapped_column(Numeric(5, 2), nullable=False, default=18)
    list_price = money()
    max_discount = mapped_column(Numeric(5, 2), nullable=False, default=10)
    standard_cost = money()
    track_batch = flag()
    track_serial = flag()
    track_expiry = flag()
    active = flag(True)
    photo = text(16)  # mark of the picture in product_photos, if there is one
    parent_id = fk("products.id", True)  # the product this one is a variant of
    variant = text(80)  # what makes it different: size, colour, finish
    warehouse_id = fk("warehouses.id", True)  # where it is usually kept
    __table_args__ = (CheckConstraint("purchase_factor > 0", name="factor"), CheckConstraint("tax_rate >= 0 and tax_rate <= 100", name="tax"))


class ProductPhoto(Base):
    __tablename__ = "product_photos"
    product_id = fk("products.id")
    data = mapped_column(LargeBinary, nullable=False)
    __table_args__ = (UniqueConstraint("product_id"),)


class PriceList(Base, Owned):
    __tablename__ = "price_lists"
    name = text(100, null=False)
    customer_category = text(40)
    customer_id = fk("customers.id", True)  # agreed with this customer only
    starts_on = day()
    ends_on = day()
    active = flag(True)
    items = lines("PriceListItem", "price_list_id")


class PriceListItem(Base):
    __tablename__ = "price_list_items"
    price_list_id = fk("price_lists.id")
    product_id = fk("products.id")
    min_qty = num(1)
    price = money()
    __table_args__ = (UniqueConstraint("price_list_id", "product_id", "min_qty"),)


class Warehouse(Base, Owned):
    __tablename__ = "warehouses"
    branch_id = fk("branches.id", True)
    code = text(12, null=False)
    name = text(100, null=False)
    address = text(400)
    contact = text(120)
    manager_id = fk("users.id", True)
    capacity = num(null=True, default=None)
    active = flag(True)
    __table_args__ = (UniqueConstraint("company_id", "code"),)


class WarehouseLocation(Base, Owned):
    """Zone, rack, shelf and bin in one tree."""
    __tablename__ = "warehouse_locations"
    warehouse_id = fk("warehouses.id")
    parent_id = fk("warehouse_locations.id", True)
    kind = text(10, null=False, default="bin")
    code = text(40, null=False)
    capacity = num(null=True, default=None)
    active = flag(True)
    __table_args__ = (UniqueConstraint("warehouse_id", "code"),)


class ReorderRule(Base, Owned):
    __tablename__ = "reorder_rules"
    product_id = fk("products.id")
    warehouse_id = fk("warehouses.id")
    min_stock = num()
    max_stock = num()
    reorder_level = num()
    safety_stock = num()
    reorder_qty = num()
    lead_days = mapped_column(Integer, nullable=False, default=7)
    preferred_supplier_id = fk("suppliers.id", True)
    active = flag(True)
    __table_args__ = (UniqueConstraint("product_id", "warehouse_id"),)


# ---------------------------------------------------------------- customers and CRM
class Customer(Base, Owned):
    __tablename__ = "customers"
    code = text(30, null=False)
    name = text(null=False, index=True)
    category = text(40)
    gstin = text(20)
    phone = text(30, index=True)
    email = text(160)
    state_code = text(4, null=False, default="36")
    city = text(80)
    lat = mapped_column(Float)
    lng = mapped_column(Float)
    credit_limit = money()
    payment_days = mapped_column(Integer, nullable=False, default=30)
    owner_id = fk("users.id", True)
    active = flag(True)
    notes = long()
    pan = text(12)
    territory = text(80, index=True)
    merged_into_id = fk("customers.id", True)  # this record was emptied into another one
    contacts = lines("CustomerContact", "customer_id")
    addresses = lines("CustomerAddress", "customer_id")
    __table_args__ = (UniqueConstraint("company_id", "code"),)


class CustomerContact(Base):
    __tablename__ = "customer_contacts"
    customer_id = fk("customers.id")
    name = text(120, null=False)
    title = text(80)
    phone = text(30)
    email = text(160)


class CustomerAddress(Base):
    __tablename__ = "customer_addresses"
    customer_id = fk("customers.id")
    kind = text(12, null=False, default="shipping")
    line = text(400, null=False)
    city = text(80)
    state_code = text(4)
    pincode = text(10)


class LeadSource(Base, Owned):
    __tablename__ = "lead_sources"
    name = text(80, null=False)
    active = flag(True)
    __table_args__ = (UniqueConstraint("company_id", "name"),)


class Lead(Base, Owned):
    __tablename__ = "leads"
    no = text(30, null=False, index=True)
    name = text(null=False)
    company_name = text()
    phone = text(30, index=True)
    email = text(160, index=True)
    city = text(80)
    source_id = fk("lead_sources.id", True)
    interest = text(300)
    product_id = fk("products.id", True)
    expected_value = money()
    priority = text(10, null=False, default="medium")
    urgency = text(20)
    owner_id = fk("users.id", True)
    status = status("new")
    lost_reason = text(300)
    next_followup_on = day()
    first_contact_at = when()
    customer_id = fk("customers.id", True)
    converted_at = when()
    remarks = long()
    qty = mapped_column(Numeric(14, 3))
    campaign_id = fk("records.id", True)
    telecaller_id = fk("users.id", True)
    external_id = text(120, index=True)  # the platform's own number of the enquiry
    gstin = text(20, index=True)


class LeadAssignment(Base, Owned):
    __tablename__ = "lead_assignments"
    lead_id = fk("leads.id")
    from_user_id = fk("users.id", True)
    to_user_id = fk("users.id", True)
    reason = text(300)


class PipelineStage(Base, Owned):
    __tablename__ = "pipeline_stages"
    name = text(60, null=False)
    position = mapped_column(Integer, nullable=False)
    probability = mapped_column(Integer, nullable=False, default=20)
    kind = text(6, null=False, default="open")  # open, won, lost
    __table_args__ = (UniqueConstraint("company_id", "name"),)


class Opportunity(Base, Owned):
    __tablename__ = "opportunities"
    no = text(30, null=False)
    title = text(null=False)
    customer_id = fk("customers.id")
    lead_id = fk("leads.id", True)
    stage_id = fk("pipeline_stages.id")
    value = money()
    probability = mapped_column(Integer, nullable=False, default=20)
    expected_close_on = day()
    owner_id = fk("users.id", True)
    product_id = fk("products.id", True)
    competitor = text(120)
    next_action = text(300)
    close_reason = text(300)
    closed_at = when()


class Activity(Base, Owned):
    """Calls, meetings, e-mails, WhatsApp notes and tasks. A follow-up is an activity with a due time."""
    __tablename__ = "activities"
    kind = text(20, null=False, default="call")
    subject = text(300, null=False)
    notes = long()
    lead_id = fk("leads.id", True)
    customer_id = fk("customers.id", True)
    opportunity_id = fk("opportunities.id", True)
    owner_id = fk("users.id")
    due_at = when()
    priority = text(10, null=False, default="medium")
    status = status("open")
    done_at = when()
    outcome = text(500)
    escalated_at = when()


class FieldVisit(Base, Owned):
    __tablename__ = "field_visits"
    no = text(30, null=False)
    customer_id = fk("customers.id", True)
    lead_id = fk("leads.id", True)
    user_id = fk("users.id")
    planned_at = when(False)
    purpose = text(300)
    route_order = mapped_column(Integer, nullable=False, default=0)
    status = status("planned")
    in_at = when()
    in_lat = mapped_column(Float)
    in_lng = mapped_column(Float)
    in_accuracy = mapped_column(Float)
    distance_m = mapped_column(Float)
    out_at = when()
    out_lat = mapped_column(Float)
    out_lng = mapped_column(Float)
    outcome = text(40)
    notes = long()
    feedback = long()
    fail_reason = text(300)
    next_followup_on = day()


class Quotation(Base, Owned):
    __tablename__ = "quotations"
    no = text(40, null=False)
    revision = mapped_column(Integer, nullable=False, default=0)
    parent_id = fk("quotations.id", True)
    customer_id = fk("customers.id")
    opportunity_id = fk("opportunities.id", True)
    owner_id = fk("users.id")
    status = status()
    quote_on = day(False)
    valid_until = day(False)
    payment_terms = text(200)
    delivery_terms = text(200)
    notes = long()
    subtotal = money()
    discount = money()
    tax = money()
    total = money()
    max_discount_pct = mapped_column(Numeric(5, 2), nullable=False, default=0)
    sent_at = when()
    decided_at = when()
    reject_reason = text(300)
    confirm_key = text(64, unique=True, index=True)  # the customer's own link
    items = lines("QuotationItem", "quotation_id")
    __table_args__ = (UniqueConstraint("company_id", "no", "revision"),)


class LineMoney:
    qty = num()
    unit_price = money()
    discount_pct = mapped_column(Numeric(5, 2), nullable=False, default=0)
    tax_rate = mapped_column(Numeric(5, 2), nullable=False, default=0)
    amount = money()  # after discount, before tax
    tax_amount = money()


class QuotationItem(Base, LineMoney):
    __tablename__ = "quotation_items"
    quotation_id = fk("quotations.id")
    product_id = fk("products.id")
    description = text(300)


class SalesOrder(Base, Owned):
    __tablename__ = "sales_orders"
    no = text(40, null=False)
    quotation_id = fk("quotations.id", True)
    customer_id = fk("customers.id")
    owner_id = fk("users.id")
    warehouse_id = fk("warehouses.id")
    status = status()
    order_on = day(False)
    deliver_by = day()
    delivery_address = text(400)
    payment_terms = text(200)
    customer_ref = text(60)
    notes = long()
    subtotal = money()
    discount = money()
    tax = money()
    total = money()
    max_discount_pct = mapped_column(Numeric(5, 2), nullable=False, default=0)
    confirmed_at = when()
    completed_at = when()
    cancel_reason = text(300)
    credit_override_by = fk("users.id", True)
    credit_override_reason = text(300)
    items = lines("SalesOrderItem", "order_id")
    __table_args__ = (UniqueConstraint("company_id", "no"),)


class SalesOrderItem(Base, LineMoney):
    __tablename__ = "sales_order_items"
    order_id = fk("sales_orders.id")
    product_id = fk("products.id")
    reserved = num()      # held in the warehouse now
    dispatched = num()
    invoiced = num()
    returned = num()
    __table_args__ = (CheckConstraint("reserved >= 0 and dispatched >= 0 and reserved + dispatched <= qty", name="fulfil"),)


class SalesInvoice(Base, Owned):
    __tablename__ = "sales_invoices"
    no = text(40, null=False)
    kind = text(12, null=False, default="goods")  # goods, service, debit_note
    memo = text(300)
    tax_rate = mapped_column(Numeric(5, 2), nullable=False, default=0)  # for bills without product lines
    order_id = fk("sales_orders.id", True)
    pack_id = fk("packing_records.id", True)
    customer_id = fk("customers.id")
    owner_id = fk("users.id")
    status = status("posted")
    invoice_on = day(False)
    due_on = day(False)
    subtotal = money()
    cgst = money()
    sgst = money()
    igst = money()
    total = money()
    paid = money()
    credited = money()
    eway_no = text(20)
    irn = text(80)
    items = lines("SalesInvoiceItem", "invoice_id")
    __table_args__ = (UniqueConstraint("company_id", "no"), CheckConstraint("paid + credited <= total + 0.01", name="settled"))


class SalesInvoiceItem(Base, LineMoney):
    __tablename__ = "sales_invoice_items"
    invoice_id = fk("sales_invoices.id")
    order_item_id = fk("sales_order_items.id")
    product_id = fk("products.id")


class SalesReturn(Base, Owned):
    __tablename__ = "sales_returns"
    no = text(40, null=False)
    invoice_id = fk("sales_invoices.id")
    customer_id = fk("customers.id")
    warehouse_id = fk("warehouses.id")
    status = status()
    reason = text(300, null=False)
    amount = money()
    posted_at = when()
    items = lines("SalesReturnItem", "return_id")


class SalesReturnItem(Base):
    __tablename__ = "sales_return_items"
    return_id = fk("sales_returns.id")
    invoice_item_id = fk("sales_invoice_items.id")
    product_id = fk("products.id")
    good_qty = num()
    damaged_qty = num()
    amount = money()


class SalesTarget(Base, Owned):
    __tablename__ = "sales_targets"
    user_id = fk("users.id", True)
    team_id = fk("teams.id", True)
    product_id = fk("products.id", True)
    category_id = fk("product_categories.id", True)  # a segment
    customer_id = fk("customers.id", True)
    brand = text(80)
    metric = text(20, null=False, default="revenue")  # revenue, collection, margin, orders, conversions, visits
    starts_on = day(False)
    ends_on = day(False)
    target = money()


class IncentiveRule(Base, Owned):
    __tablename__ = "incentive_rules"
    name = text(120, null=False)
    min_achievement = mapped_column(Numeric(6, 2), nullable=False, default=100)
    rate_pct = mapped_column(Numeric(6, 3), nullable=False, default=0)
    fixed_amount = money()
    active = flag(True)
    approved_by = fk("users.id", True)
    # A rule is never changed in place: a new version starts on a date and the old one ends the day before
    basis = text(20, null=False, default="revenue")  # revenue, collection, margin
    slabs = mapped_column(JSONB(none_as_null=True))  # [{"from": 80, "rate": 0.5, "fixed": 0}], the achievement % from which a rate counts
    starts_on = day()
    ends_on = day()
    version = mapped_column(Integer, nullable=False, default=1)
    root_id = fk("incentive_rules.id", True)
    role_id = fk("roles.id", True)  # who it is for. Empty means everybody
    team_id = fk("teams.id", True)


class IncentiveRun(Base, Owned):
    __tablename__ = "incentive_runs"
    no = text(40, null=False)
    user_id = fk("users.id")
    target_id = fk("sales_targets.id")
    rule_id = fk("incentive_rules.id")
    achieved = money()
    achievement_pct = mapped_column(Numeric(8, 2), nullable=False, default=0)
    amount = money()
    status = status("pending_approval")
    work = mapped_column(JSONB(none_as_null=True))  # the rule as it was, what was counted, what was left out and why
    payroll_id = fk("records.id", True)  # the payroll that took it over, so it is paid once
    __table_args__ = (UniqueConstraint("target_id", "user_id"),)


class CollectionFollowup(Base, Owned):
    __tablename__ = "collection_followups"
    customer_id = fk("customers.id")
    invoice_id = fk("sales_invoices.id", True)
    owner_id = fk("users.id")
    channel = text(20, null=False, default="call")
    notes = text(500)
    promise_on = day()
    promise_amount = money(null=True, default=None)
    next_on = day()
    status = status("open")
    escalated_at = when()


# ---------------------------------------------------------------- stock
class StockBalance(Base, Owned):
    """Current stock. Only app/stock.py writes here, always together with a ledger row."""
    __tablename__ = "stock_balances"
    warehouse_id = fk("warehouses.id")
    product_id = fk("products.id")
    on_hand = num()
    reserved = num()
    blocked = num()
    damaged = num()
    in_transit = num()  # on its way to this warehouse
    value = money()
    __table_args__ = (UniqueConstraint("warehouse_id", "product_id"),
                      CheckConstraint("on_hand >= 0 and reserved >= 0 and blocked >= 0 and damaged >= 0 and in_transit >= 0", name="positive"),
                      CheckConstraint("reserved + blocked <= on_hand", name="held"))


class StockLedger(Base):
    """Append-only. A database trigger refuses updates and deletes."""
    __tablename__ = "stock_ledger"
    company_id = fk("companies.id")
    at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False, index=True)
    warehouse_id = fk("warehouses.id")
    location_id = fk("warehouse_locations.id", True)
    product_id = fk("products.id")
    batch_id = fk("stock_batches.id", True)
    bucket = text(12, null=False, default="good")  # good, damaged, transit
    kind = text(20, null=False, index=True)
    qty = num()
    unit_cost = mapped_column(Numeric(16, 4), nullable=False, default=0)
    value = money()
    balance_after = num()
    ref_type = text(40, null=False)
    ref_id = mapped_column(Integer, nullable=False)
    ref_no = text(40, null=False)
    reason = text(300)
    user_id = fk("users.id", True)
    key = text(120, null=False, unique=True)  # the same posting can never happen twice
    __table_args__ = (Index("ix_ledger_ref", "ref_type", "ref_id"), Index("ix_ledger_place", "product_id", "warehouse_id", "at"))


class StockBatch(Base, Owned):
    __tablename__ = "stock_batches"
    product_id = fk("products.id")
    batch_no = text(60, null=False)
    made_on = day()
    expires_on = day()
    warranty_ref = text(80)
    __table_args__ = (UniqueConstraint("company_id", "product_id", "batch_no"),)


class StockLot(Base, Owned):
    """Good stock by bin and batch. Adds up to stock_balances.on_hand."""
    __tablename__ = "stock_lots"
    warehouse_id = fk("warehouses.id")
    location_id = fk("warehouse_locations.id", True)
    product_id = fk("products.id")
    batch_id = fk("stock_batches.id", True)
    qty = num()
    __table_args__ = (UniqueConstraint("warehouse_id", "location_id", "product_id", "batch_id", postgresql_nulls_not_distinct=True),
                      CheckConstraint("qty >= 0", name="positive"))


class StockSerial(Base, Owned):
    __tablename__ = "stock_serial_numbers"
    product_id = fk("products.id")
    serial_no = text(80, null=False)
    warehouse_id = fk("warehouses.id", True)
    status = status("in_stock")
    grn_id = fk("goods_receipts.id", True)
    dispatch_id = fk("dispatch_records.id", True)
    __table_args__ = (UniqueConstraint("company_id", "product_id", "serial_no"),)


class StockReservation(Base, Owned):
    __tablename__ = "stock_reservations"
    order_id = fk("sales_orders.id")
    order_item_id = fk("sales_order_items.id")
    warehouse_id = fk("warehouses.id")
    product_id = fk("products.id")
    qty = num()
    picked = num()     # already on a picking task
    consumed = num()   # already dispatched
    status = status("active")
    expires_at = when()
    release_reason = text(300)
    __table_args__ = (CheckConstraint("consumed <= picked and picked <= qty", name="order"),)


class GoodsReceipt(Base, Owned):
    __tablename__ = "goods_receipts"
    no = text(40, null=False)
    po_id = fk("purchase_orders.id")
    delivery_id = fk("purchase_deliveries.id", True)
    supplier_id = fk("suppliers.id")
    warehouse_id = fk("warehouses.id")
    status = status()
    received_on = day(False)
    challan_no = text(60)
    vehicle_no = text(30)
    notes = text(500)
    inspected_by = fk("users.id", True)
    approved_by = fk("users.id", True)
    posted_by = fk("users.id", True)
    posted_at = when()
    items = lines("GoodsReceiptItem", "grn_id")
    __table_args__ = (UniqueConstraint("company_id", "no"),)


class GoodsReceiptItem(Base):
    __tablename__ = "goods_receipt_items"
    grn_id = fk("goods_receipts.id")
    po_item_id = fk("purchase_order_items.id")
    product_id = fk("products.id")
    ordered = num()
    received = num()
    accepted = num()
    rejected = num()
    damaged = num()
    returned = num()
    unit_cost = mapped_column(Numeric(16, 4), nullable=False, default=0)
    location_id = fk("warehouse_locations.id", True)
    batch_no = text(60)
    made_on = day()
    expires_on = day()
    serials = mapped_column(JSONB, nullable=False, default=list)
    remarks = text(300)
    __table_args__ = (CheckConstraint("accepted + rejected + damaged <= received", name="split"),)


class PickingTask(Base, Owned):
    __tablename__ = "picking_tasks"
    no = text(40, null=False)
    order_id = fk("sales_orders.id")
    warehouse_id = fk("warehouses.id")
    assigned_to = fk("users.id", True)
    status = status("open")
    picked_at = when()
    items = lines("PickingItem", "task_id")


class PickingItem(Base):
    __tablename__ = "picking_items"
    task_id = fk("picking_tasks.id")
    reservation_id = fk("stock_reservations.id")
    order_item_id = fk("sales_order_items.id")
    product_id = fk("products.id")
    qty = num()
    picked = num()
    serials = mapped_column(JSONB, nullable=False, default=list)


class PackingRecord(Base, Owned):
    __tablename__ = "packing_records"
    no = text(40, null=False)
    task_id = fk("picking_tasks.id", unique=True)
    order_id = fk("sales_orders.id")
    warehouse_id = fk("warehouses.id")
    packages = mapped_column(Integer, nullable=False, default=1)
    weight_kg = num(null=True, default=None)
    notes = text(300)
    status = status("packed")


class DispatchRecord(Base, Owned):
    __tablename__ = "dispatch_records"
    no = text(40, null=False)
    order_id = fk("sales_orders.id")
    pack_id = fk("packing_records.id", unique=True)
    invoice_id = fk("sales_invoices.id", True)
    warehouse_id = fk("warehouses.id")
    transporter = text(120)
    vehicle_no = text(30)
    driver = text(120)
    tracking_no = text(80)
    status = status("dispatched")
    dispatched_at = when()
    delivered_at = when()
    received_by = text(120)
    items = lines("DispatchItem", "dispatch_id")


class DispatchItem(Base):
    __tablename__ = "dispatch_items"
    dispatch_id = fk("dispatch_records.id")
    order_item_id = fk("sales_order_items.id")
    product_id = fk("products.id")
    qty = num()
    cost = money()


class StockTransfer(Base, Owned):
    __tablename__ = "stock_transfers"
    no = text(40, null=False)
    from_warehouse_id = fk("warehouses.id")
    to_warehouse_id = fk("warehouses.id")
    status = status()
    reason = text(300)
    dispatched_at = when()
    received_at = when()
    items = lines("StockTransferItem", "transfer_id")
    __table_args__ = (CheckConstraint("from_warehouse_id <> to_warehouse_id", name="different"),)


class StockTransferItem(Base):
    __tablename__ = "stock_transfer_items"
    transfer_id = fk("stock_transfers.id")
    product_id = fk("products.id")
    qty = num()
    received = num()
    damaged = num()
    short = num()
    unit_cost = mapped_column(Numeric(16, 4), nullable=False, default=0)


class StockAdjustment(Base, Owned):
    __tablename__ = "stock_adjustments"
    no = text(40, null=False)
    warehouse_id = fk("warehouses.id")
    kind = text(20, null=False)  # increase, decrease, damage, expired, missing, opening, count
    status = status()
    reason = text(300, null=False)
    audit_id = fk("stock_audits.id", True)
    reverses_id = fk("stock_adjustments.id", True)  # the posted adjustment that this one takes back
    amount = money()
    posted_at = when()
    items = lines("StockAdjustmentItem", "adjustment_id")


class StockAdjustmentItem(Base):
    __tablename__ = "stock_adjustment_items"
    adjustment_id = fk("stock_adjustments.id")
    product_id = fk("products.id")
    location_id = fk("warehouse_locations.id", True)
    qty = num()  # signed
    unit_cost = mapped_column(Numeric(16, 4), nullable=False, default=0)
    batch_no = text(60)
    expires_on = day()


class StockAudit(Base, Owned):
    __tablename__ = "stock_audits"
    no = text(40, null=False)
    warehouse_id = fk("warehouses.id")
    assigned_to = fk("users.id", True)
    status = status("counting")
    scope = text(200)
    round_no = mapped_column(Integer, nullable=False, default=1)
    items = lines("StockAuditItem", "audit_id")


class StockAuditItem(Base):
    __tablename__ = "stock_audit_items"
    audit_id = fk("stock_audits.id")
    product_id = fk("products.id")
    system_qty = num()
    counted = num(null=True, default=None)
    first_count = num(null=True, default=None)
    reason = text(300)  # why the count differs, asked before the stock is corrected


class InventoryValuation(Base):
    """One row per product and warehouse per day, taken from posted balances."""
    __tablename__ = "inventory_valuation"
    company_id = fk("companies.id")
    on_day = day(False)
    warehouse_id = fk("warehouses.id")
    product_id = fk("products.id")
    on_hand = num()
    value = money()
    __table_args__ = (UniqueConstraint("on_day", "warehouse_id", "product_id"),)


class WarehouseTask(Base, Owned):
    __tablename__ = "warehouse_tasks"
    kind = text(20, null=False)  # receive, putaway, pick, pack, dispatch, count, transfer, other
    title = text(300, null=False)
    warehouse_id = fk("warehouses.id")
    assigned_to = fk("users.id", True)
    ref_type = text(40)
    ref_id = mapped_column(Integer)
    due_at = when()
    priority = text(10, null=False, default="medium")
    status = status("open")
    done_at = when()
    done_by = fk("users.id", True)


# ---------------------------------------------------------------- suppliers and purchase
class Supplier(Base, Owned):
    __tablename__ = "suppliers"
    code = text(30, null=False)
    name = text(null=False, index=True)
    gstin = text(20)
    contact = text(120)
    phone = text(30)
    email = text(160)
    address = text(400)
    state_code = text(4, null=False, default="36")
    payment_days = mapped_column(Integer, nullable=False, default=30)
    credit_limit = money()
    bank_name = text(100)
    bank_account = text(40)
    bank_ifsc = text(20)
    pan = text(12)
    categories = text(300)  # what they supply, in words
    approved = flag()
    preferred = flag()
    active = flag(True)
    __table_args__ = (UniqueConstraint("company_id", "code"),)


class SupplierChange(Base, Owned):
    """A supplier's own profile edits wait here until purchase or accounts accepts them."""
    __tablename__ = "supplier_change_requests"
    supplier_id = fk("suppliers.id")
    changes = mapped_column(JSONB, nullable=False)
    status = status("pending")
    decided_by = fk("users.id", True)
    reason = text(300)


class SupplierProduct(Base, Owned):
    __tablename__ = "supplier_products"
    supplier_id = fk("suppliers.id")
    product_id = fk("products.id")
    supplier_sku = text(60)
    rate = money()
    min_order = num()
    lead_days = mapped_column(Integer, nullable=False, default=7)
    __table_args__ = (UniqueConstraint("supplier_id", "product_id"),)


class PurchaseRequisition(Base, Owned):
    __tablename__ = "purchase_requisitions"
    no = text(40, null=False)
    source = text(20, null=False, default="manual")  # manual, reorder, shortage, production
    department_id = fk("departments.id", True)
    requested_by = fk("users.id", True)
    assigned_to = fk("users.id", True)
    warehouse_id = fk("warehouses.id")
    sales_order_id = fk("sales_orders.id", True)
    preferred_supplier_id = fk("suppliers.id", True)
    required_on = day()
    priority = text(10, null=False, default="medium")
    justification = text(500)
    status = status()
    amount = money()
    reject_reason = text(300)
    items = lines("PurchaseRequisitionItem", "requisition_id")


class PurchaseRequisitionItem(Base):
    __tablename__ = "purchase_requisition_items"
    requisition_id = fk("purchase_requisitions.id")
    product_id = fk("products.id")
    qty = num()
    ordered = num()
    est_rate = money()
    sales_order_item_id = fk("sales_order_items.id", True)


class RFQ(Base, Owned):
    __tablename__ = "rfqs"
    no = text(40, null=False)
    requisition_id = fk("purchase_requisitions.id", True)
    warehouse_id = fk("warehouses.id")
    buyer_id = fk("users.id")
    status = status()
    revision = mapped_column(Integer, nullable=False, default=0)
    respond_by = day(False)
    required_on = day()
    specs = long()
    sent_at = when()
    selected_quote_id = mapped_column(ForeignKey("supplier_quotations.id", use_alter=True))
    selection_reason = text(500)
    items = lines("RFQItem", "rfq_id")
    suppliers = lines("RFQSupplier", "rfq_id")


class RFQItem(Base):
    __tablename__ = "rfq_items"
    rfq_id = fk("rfqs.id")
    product_id = fk("products.id")
    qty = num()
    specs = text(300)


class RFQSupplier(Base):
    __tablename__ = "rfq_suppliers"
    rfq_id = fk("rfqs.id")
    supplier_id = fk("suppliers.id")
    status = status("invited")  # invited, viewed, quoted, declined
    viewed_at = when()
    __table_args__ = (UniqueConstraint("rfq_id", "supplier_id"),)


class SupplierMessage(Base, Owned):
    """Clarifications and negotiation between buyer and supplier on an RFQ or a purchase order."""
    __tablename__ = "supplier_messages"
    supplier_id = fk("suppliers.id")
    doc_type = text(20, null=False)
    doc_id = mapped_column(Integer, nullable=False)
    from_supplier = flag()
    body = text(1000, null=False)


class InvoiceMessage(Base, Owned):
    """What the customer and our people write to each other about one invoice, and notes that stay inside the company."""
    __tablename__ = "invoice_messages"
    customer_id = fk("customers.id")
    invoice_id = fk("sales_invoices.id")
    from_customer = flag()
    internal = flag()
    body = text(1000, null=False)
    seen_at = when()


class SupplierQuotation(Base, Owned):
    __tablename__ = "supplier_quotations"
    no = text(40, null=False)
    rfq_id = fk("rfqs.id")
    supplier_id = fk("suppliers.id")
    supplier_ref = text(60)
    revision = mapped_column(Integer, nullable=False, default=0)
    status = status("submitted")
    freight = money()
    other_charges = money()
    delivery_days = mapped_column(Integer, nullable=False, default=7)
    payment_days = mapped_column(Integer, nullable=False, default=30)
    valid_until = day()
    warranty = text(200)
    notes = text(500)
    subtotal = money()
    tax = money()
    total = money()  # landed: goods, tax, freight and other charges
    items = lines("SupplierQuotationItem", "quotation_id")
    __table_args__ = (UniqueConstraint("rfq_id", "supplier_id"),)


class SupplierQuotationItem(Base, LineMoney):
    __tablename__ = "supplier_quotation_items"
    quotation_id = fk("supplier_quotations.id")
    product_id = fk("products.id")
    min_order = num()


class QuotationComparison(Base, Owned):
    __tablename__ = "quotation_comparisons"
    rfq_id = fk("rfqs.id")
    quotation_id = fk("supplier_quotations.id")
    weights = mapped_column(JSONB, nullable=False, default=dict)
    result = mapped_column(JSONB, nullable=False, default=list)
    reason = text(500, null=False)


class SupplierEvaluation(Base, Owned):
    __tablename__ = "supplier_evaluations"
    supplier_id = fk("suppliers.id")
    on_day = day(False)
    on_time_pct = mapped_column(Numeric(6, 2))
    quality_pct = mapped_column(Numeric(6, 2))
    response_pct = mapped_column(Numeric(6, 2))
    score = mapped_column(Numeric(6, 2))
    __table_args__ = (UniqueConstraint("supplier_id", "on_day"),)


class PurchaseOrder(Base, Owned):
    __tablename__ = "purchase_orders"
    no = text(40, null=False)
    revision = mapped_column(Integer, nullable=False, default=0)
    supplier_id = fk("suppliers.id")
    requisition_id = fk("purchase_requisitions.id", True)
    rfq_id = fk("rfqs.id", True)
    quotation_id = fk("supplier_quotations.id", True)
    warehouse_id = fk("warehouses.id")
    buyer_id = fk("users.id")
    status = status()
    order_on = day(False)
    expected_on = day()
    payment_days = mapped_column(Integer, nullable=False, default=30)
    terms = long()
    freight = money()
    other_charges = money()
    subtotal = money()
    tax = money()
    total = money()
    sent_at = when()
    confirmed_at = when()
    promised_on = day()
    supplier_note = text(500)
    cancel_reason = text(300)
    rate_reason = text(500)  # why a rate differs from the agreed one
    items = lines("PurchaseOrderItem", "po_id")
    __table_args__ = (UniqueConstraint("company_id", "no"),)


class PurchaseOrderItem(Base, LineMoney):
    __tablename__ = "purchase_order_items"
    po_id = fk("purchase_orders.id")
    product_id = fk("products.id")
    requisition_item_id = fk("purchase_requisition_items.id", True)
    received = num()   # accepted into stock
    rejected = num()
    invoiced = num()
    confirmed_qty = num(null=True, default=None)  # what the supplier agreed to deliver
    __table_args__ = (CheckConstraint("received >= 0 and invoiced >= 0", name="positive"),)


class PurchaseOrderRevision(Base, Owned):
    __tablename__ = "purchase_order_revisions"
    po_id = fk("purchase_orders.id")
    revision = mapped_column(Integer, nullable=False)
    reason = text(300, null=False)
    snapshot = mapped_column(JSONB, nullable=False)


class PurchaseDelivery(Base, Owned):
    """A shipment the supplier has announced. It never changes stock."""
    __tablename__ = "purchase_deliveries"
    no = text(40, null=False)
    po_id = fk("purchase_orders.id")
    supplier_id = fk("suppliers.id")
    status = status("shipped")  # shipped, delayed, arrived, received
    shipped_on = day()
    expected_on = day()
    transporter = text(120)
    vehicle_no = text(30)
    tracking_no = text(80)
    notes = text(300)
    lines = mapped_column(JSONB, nullable=False, default=list)


class SupplierInvoice(Base, Owned):
    __tablename__ = "supplier_invoices"
    no = text(40, null=False)
    supplier_id = fk("suppliers.id")
    po_id = fk("purchase_orders.id")
    invoice_no = text(60, null=False)
    invoice_key = text(60, null=False)  # letters and digits only, for duplicate checks
    invoice_on = day(False)
    due_on = day()
    status = status("submitted")
    subtotal = money()
    tax = money()
    charges = money()
    total = money()
    paid = money()
    debited = money()
    decided_by = fk("users.id", True)
    resolve_reason = text(300)
    posted_at = when()
    items = lines("SupplierInvoiceItem", "invoice_id")
    __table_args__ = (UniqueConstraint("company_id", "supplier_id", "invoice_key"),)


class SupplierInvoiceItem(Base):
    __tablename__ = "supplier_invoice_items"
    invoice_id = fk("supplier_invoices.id")
    po_item_id = fk("purchase_order_items.id")
    product_id = fk("products.id")
    qty = num()
    unit_price = money()
    amount = money()
    tax_amount = money()


class InvoiceMatch(Base, Owned):
    """One row per check in the PO, GRN and invoice comparison."""
    __tablename__ = "purchase_invoice_matches"
    invoice_id = fk("supplier_invoices.id")
    product_id = fk("products.id", True)
    check = text(20, null=False)  # quantity, price, tax, charges
    expected = money()
    actual = money()
    ok = flag()


class PurchaseReturn(Base, Owned):
    __tablename__ = "purchase_returns"
    no = text(40, null=False)
    grn_id = fk("goods_receipts.id")
    po_id = fk("purchase_orders.id")
    supplier_id = fk("suppliers.id")
    warehouse_id = fk("warehouses.id")
    kind = text(20, null=False, default="damaged")
    reason = text(300, null=False)
    status = status()
    amount = money()
    dispatched_at = when()
    acknowledged_at = when()
    debit_note_no = text(40)
    items = lines("PurchaseReturnItem", "return_id")


class PurchaseReturnItem(Base):
    __tablename__ = "purchase_return_items"
    return_id = fk("purchase_returns.id")
    grn_item_id = fk("goods_receipt_items.id")
    product_id = fk("products.id")
    bucket = text(12, null=False, default="good")
    qty = num()
    amount = money()
    tax_amount = money()


# ---------------------------------------------------------------- accounts
class Receipt(Base, Owned):
    __tablename__ = "receipts"
    no = text(40, null=False)
    customer_id = fk("customers.id")
    received_on = day(False)
    method = text(20, null=False, default="bank")
    reference = text(80)
    amount = money()
    discount = money()
    status = status("posted")
    allocations = lines("ReceiptAllocation", "receipt_id")


class ReceiptAllocation(Base):
    __tablename__ = "receipt_allocations"
    receipt_id = fk("receipts.id")
    invoice_id = fk("sales_invoices.id")
    amount = money()


class SupplierPayment(Base, Owned):
    """A record of a payment made at the bank. The ERP never moves money itself."""
    __tablename__ = "supplier_payments"
    no = text(40, null=False)
    supplier_id = fk("suppliers.id")
    invoice_id = fk("supplier_invoices.id")
    paid_on = day(False)
    method = text(20, null=False, default="bank")
    reference = text(80)
    amount = money()


class JournalEntry(Base, Owned):
    __tablename__ = "journal_entries"
    no = text(40, null=False)
    entry_on = day(False)
    memo = text(300)
    ref_type = text(40, null=False)
    ref_id = mapped_column(Integer, nullable=False)
    ref_no = text(40)
    key = text(120, null=False, unique=True)
    lines = lines("JournalLine", "entry_id")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    entry_id = fk("journal_entries.id")
    account = text(80, null=False, index=True)
    party = text(200)
    debit = money()
    credit = money()
    __table_args__ = (CheckConstraint("debit >= 0 and credit >= 0 and (debit = 0 or credit = 0)", name="one_side"),)


# ---------------------------------------------------------------- registers
class Record(Base, Owned):
    """One row of any register described in modules.py: a leave request, a voucher, a work order, a campaign.
    What is searched, linked or added up has its own column; the rest of the form is in data."""
    __tablename__ = "records"
    kind = text(40, null=False)
    no = text(40, null=False)
    title = text(300)
    status = status()
    customer_id = fk("customers.id", True)
    supplier_id = fk("suppliers.id", True)
    product_id = fk("products.id", True)
    user_id = fk("users.id", True)
    warehouse_id = fk("warehouses.id", True)
    parent_id = fk("records.id", True)
    invoice_id = fk("sales_invoices.id", True)
    on_date = day()
    due_on = day()
    qty = num(null=True, default=None)
    amount = money(null=True, default=None)
    data = mapped_column(JSONB, nullable=False, default=dict)
    dedupe = text(200)  # refuses the same bank line, punch or marketplace order twice
    posted_at = when()
    __mapper_args__ = {"polymorphic_on": "kind", "polymorphic_identity": "record"}
    __table_args__ = (UniqueConstraint("company_id", "kind", "no"), UniqueConstraint("company_id", "kind", "dedupe"), Index("ix_records_find", "company_id", "kind", "status"))


class DayReport(Base):
    """The owner's daily figures as they stood at the end of a day. Written by the server, never by a person."""
    __tablename__ = "day_reports"
    company_id = fk("companies.id")
    on_day = day(False)
    made_at = when(False)
    data = mapped_column(JSONB, nullable=False)
    __table_args__ = (UniqueConstraint("company_id", "on_day"),)
