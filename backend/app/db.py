"""Settings, engine, and the declarative base shared by every table."""
import os
import pathlib
from datetime import datetime

from dotenv import load_dotenv
from sqlalchemy import DateTime, ForeignKey, Integer, MetaData, Numeric, String, create_engine, func
from sqlalchemy.orm import DeclarativeBase, declared_attr, mapped_column, sessionmaker

BACKEND = pathlib.Path(__file__).resolve().parent.parent
load_dotenv(BACKEND / ".env")


def driver(url):
    """Accept postgres:// and postgresql:// as hosts write them. SQLAlchemy needs the driver named too.
    Neon's pooled address cannot carry live updates, so its direct address is used."""
    head, sep, rest = url.strip().partition("://")
    if ".neon.tech" in rest:
        rest = rest.replace("-pooler.", ".", 1)
    return "postgresql+psycopg://" + rest if sep and head in ("postgres", "postgresql") else url


class settings:
    database_url = driver(os.environ.get("DATABASE_URL", "postgresql+psycopg://nexzibyte@127.0.0.1:5440/nexzibyte"))
    storage = pathlib.Path(os.environ.get("STORAGE_DIR", BACKEND / "storage"))
    https = os.environ.get("HTTPS", "0") == "1"
    db_sleeps = os.environ.get("DB_SLEEPS", "0") == "1"  # let a serverless database rest while nobody uses the app
    session_hours = int(os.environ.get("SESSION_HOURS", "12"))
    public_url = os.environ.get("PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL", "http://localhost:5210")
    smtp_host = os.environ.get("SMTP_HOST", "")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER", "")
    smtp_password = os.environ.get("SMTP_PASSWORD", "")
    smtp_from = os.environ.get("SMTP_FROM", "")
    brevo_key = os.environ.get("BREVO_API_KEY", "").strip()  # mail over the web, for hosts that close the mail ports
    mail_from = (os.environ.get("MAIL_FROM") or smtp_from or smtp_user).strip()
    mail_ready = bool(mail_from and (brevo_key or smtp_host))
    meta_secret = os.environ.get("META_APP_SECRET", "").strip()  # Facebook, Instagram and WhatsApp: the company's own Meta app
    meta_verify = os.environ.get("META_VERIFY_TOKEN", "").strip()
    meta_token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    meta_version = os.environ.get("META_GRAPH_VERSION", "v23.0").strip()
    rzp_id = os.environ.get("RAZORPAY_KEY_ID", "").strip()  # online payment by dealers; see pay_online.py
    rzp_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    rzp_hook = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip()
    demo_password = os.environ.get("DEMO_PASSWORD", "").strip()  # see shared.py
    max_upload_mb = int(os.environ.get("MAX_UPLOAD_MB", "15"))


engine = create_engine(settings.database_url, pool_size=15, max_overflow=15, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False, autoflush=True)


def now():
    return datetime.now().astimezone()


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s", "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s", "fk": "fk_%(table_name)s_%(column_0_name)s", "pk": "pk_%(table_name)s"})
    id = mapped_column(Integer, primary_key=True)


class Stamped:
    """created/updated by and at. Filled automatically from the signed-in user."""
    created_at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False)
    updated_at = mapped_column(DateTime(timezone=True), default=now, server_default=func.now(), nullable=False)

    @declared_attr
    def created_by(cls):
        return mapped_column(ForeignKey("users.id", use_alter=True))

    @declared_attr
    def updated_by(cls):
        return mapped_column(ForeignKey("users.id", use_alter=True))


class Owned(Stamped):
    """Belongs to one company. Every query on these tables is filtered by company_id."""
    @declared_attr
    def company_id(cls):
        return mapped_column(ForeignKey("companies.id"), nullable=False, index=True)


def fk(target, null=False, **kw):
    return mapped_column(ForeignKey(target), nullable=null, index=True, **kw)


def money(default=0, null=False):
    return mapped_column(Numeric(16, 2), nullable=null, default=default)


def num(default=0, null=False):
    return mapped_column(Numeric(16, 3), nullable=null, default=default)


def text(n=200, null=True, default=None, **kw):
    return mapped_column(String(n), nullable=null, default=default, **kw)


def when(null=True):
    return mapped_column(DateTime(timezone=True), nullable=null)


