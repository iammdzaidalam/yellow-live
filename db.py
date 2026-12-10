import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from models import Coupon, CouponCreate

DB_PATH = Path(os.environ.get("COUPON_DB", Path(__file__).with_name("coupons.db")))
SCHEMA = Path(__file__).with_name("schema.sql").read_text()

COLUMNS = "code, discount_amount, usage_limit, used_count, expired_at"


class NotFound(Exception): ...
class Conflict(Exception): ...


def connect(path: str | Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    # Other processes (e.g. extra uvicorn workers) wait up to 5s for the write lock instead of failing.
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(SCHEMA)
    return conn


conn = connect()
# One shared connection across FastAPI's worker threads: serialize access to it.
lock = threading.Lock()


@contextmanager
def write_transaction():
    """Run statements in one transaction that holds SQLite's write lock from the start.

    SQLite has no SELECT ... FOR UPDATE; BEGIN IMMEDIATE is its equivalent. It takes the
    database write lock before the first read, so no other connection (in this process or
    another) can change the coupon between our check and our update.
    """
    with lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")


def _row_to_coupon(row: tuple) -> Coupon:
    code, discount_amount, usage_limit, used_count, expired_at = row
    return Coupon(
        code=code,
        discount_amount=discount_amount,
        usage_limit=usage_limit,
        used_count=used_count,
        expired_at=datetime.fromtimestamp(expired_at, UTC),
    )


def create_coupon(data: CouponCreate) -> Coupon:
    try:
        with lock:
            row = conn.execute(
                f"INSERT INTO coupon (code, discount_amount, usage_limit, expired_at) "
                f"VALUES (?, ?, ?, ?) RETURNING {COLUMNS}",
                (data.code, data.discount_amount, data.usage_limit, int(data.expired_at.timestamp())),
            ).fetchone()
    except sqlite3.IntegrityError:
        raise Conflict(f"coupon {data.code!r} already exists")
    return _row_to_coupon(row)


def get_coupon(code: str) -> Coupon:
    with lock:
        row = conn.execute(f"SELECT {COLUMNS} FROM coupon WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise NotFound(f"coupon {code!r} not found")
    return _row_to_coupon(row)


def redeem_coupon(code: str) -> Coupon:
    now = int(datetime.now(UTC).timestamp())
    with write_transaction() as tx:
        # Conditional update: only succeeds while uses remain and the coupon is live.
        row = tx.execute(
            f"UPDATE coupon SET used_count = used_count + 1 "
            f"WHERE code = ? AND used_count < usage_limit AND expired_at > ? "
            f"RETURNING {COLUMNS}",
            (code, now),
        ).fetchone()
        if row is None:
            # Same transaction, so this read sees exactly the state the update was refused on.
            failed = tx.execute("SELECT expired_at FROM coupon WHERE code = ?", (code,)).fetchone()

    if row is not None:
        return _row_to_coupon(row)
    if failed is None:
        raise NotFound(f"coupon {code!r} not found")
    if failed[0] <= now:
        raise Conflict(f"coupon {code!r} has expired")
    raise Conflict(f"coupon {code!r} usage limit reached")
