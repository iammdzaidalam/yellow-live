import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from models import Coupon, CouponCreate

DB_PATH = Path(__file__).with_name("coupons.db")
SCHEMA = Path(__file__).with_name("schema.sql").read_text()

COLUMNS = "code, discount_amount, usage_limit, used_count, expired_at"


class NotFound(Exception): ...
class Conflict(Exception): ...


def connect(path: str | Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    return conn


conn = connect()
# One shared connection across FastAPI's worker threads: serialize access to it.
lock = threading.Lock()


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
    with lock:
        # Check and increment in one statement: no read-then-write race.
        row = conn.execute(
            f"UPDATE coupon SET used_count = used_count + 1 "
            f"WHERE code = ? AND used_count < usage_limit AND expired_at > ? "
            f"RETURNING {COLUMNS}",
            (code, now),
        ).fetchone()
    if row is not None:
        return _row_to_coupon(row)

    coupon = get_coupon(code)  # raises NotFound
    if coupon.expired_at.timestamp() <= now:
        raise Conflict(f"coupon {code!r} has expired")
    raise Conflict(f"coupon {code!r} usage limit reached")
