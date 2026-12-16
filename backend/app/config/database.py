"""Postgres (Neon) connection — the Python version of config/db.js with mongoose.connect()."""

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config.settings import DATABASE_URL


# ---------------------------------------------------------------------------
# get_database_url
# How it works:
#   1. Takes the DATABASE_URL from .env (stops with a clear error if it's missing).
#   2. Neon gives a URL starting with "postgresql://". SQLAlchemy needs
#      "postgresql+psycopg://" to know which driver to use, so we swap the start.
# ---------------------------------------------------------------------------
def get_database_url():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set in backend/.env")

    url = DATABASE_URL
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


# create_engine = the connection pool, like mongoose.connect(uri) but lazy (it connects on first query).
# pool_pre_ping checks a connection is alive before using it — Neon closes idle connections.
engine = create_engine(get_database_url(), pool_pre_ping=True)

# sessionmaker builds a factory for "sessions" — a session is one unit of work with the DB (queries + commit).
# Prisma parallel: engine + SessionLocal together play the role of `const prisma = new PrismaClient()`.
SessionLocal = sessionmaker(bind=engine)


# DeclarativeBase is the parent class every table model inherits from — like mongoose.Schema for every model.
class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# create_tables  (runs once when the server starts)
# How it works:
#   1. Imports app.models so every table class "signs up" on Base.
#   2. Asks Postgres to create any table that doesn't exist yet.
#      Tables that already exist are left alone, so this is safe on every startup.
#   Prisma parallel: like running `npx prisma db push` automatically at startup
#   (it creates missing tables, but does NOT change columns on tables that already exist).
# ---------------------------------------------------------------------------
def create_tables():
    import app.models  # noqa: F401 — importing the models "registers" each table on Base

    Base.metadata.create_all(bind=engine)


# ---------------------------------------------------------------------------
# get_db  (a FastAPI "dependency" — routes ask for it with Depends(get_db))
# How it works:
#   1. Opens a fresh DB session for this one request.
#   2. `yield` hands it to the route/controller to use.
#   3. After the response is sent, the `finally` block always closes it.
#   Like an Express middleware that sets req.db, calls next(), then cleans up.
# ---------------------------------------------------------------------------
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# release_connection  (call this right BEFORE a slow AI call)
# How it works:
#   1. Reading a row opens a transaction, and the session keeps holding its
#      Postgres connection until we commit. An AI call can take 30+ seconds,
#      and Neon closes connections that sit idle that long, so the save at the
#      end would fail with "server closed the connection unexpectedly".
#   2. commit() ends the read transaction and gives the connection back to
#      the pool. Nothing is lost: there's nothing to write yet.
#   3. When we save after the AI call, the session takes a fresh connection
#      (checked first by pool_pre_ping) and re-reads the row if it needs to.
#   Read every value you need from the row BEFORE calling this.
# ---------------------------------------------------------------------------
def release_connection(db):
    db.commit()


# ---------------------------------------------------------------------------
# check_db_connection  (used by GET /health)
# How it works:
#   1. Opens a connection and runs `SELECT 1` — the smallest possible query.
#   2. Returns "ok" if it worked.
#   3. If it failed, prints the full error in the server console and returns
#      only the error type, so no connection details leak into the API response.
# ---------------------------------------------------------------------------
def check_db_connection():
    try:
        # `with` auto-closes the connection when the block ends — like try/finally { conn.release() }
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as error:
        print(f"[db] connection check failed: {error}")
        return f"error: {error.__class__.__name__}"
