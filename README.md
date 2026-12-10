# Coupon service

A small, high-throughput coupon API built with FastAPI and SQLite. Create coupons with a
discount, a usage limit and an expiry time, then redeem them. A coupon can never be redeemed
more times than its limit, even under many parallel requests.

| Method | Path | Success | Errors |
|---|---|---|---|
| `POST` | `/coupons` | `201` created coupon | `409` code exists · `422` invalid body |
| `GET` | `/coupons/{code}` | `200` coupon | `404` not found |
| `POST` | `/coupons/{code}/redeem` | `200` updated coupon | `404` not found · `409` expired or limit reached |

Interactive docs: http://localhost:8000/docs once it's running.

## Run locally with uvicorn

Requires Python 3.14 and [uv](https://docs.astral.sh/uv/).

1. Install dependencies:
   ```sh
   uv sync
   ```
2. Start the server (creates `coupons.db` on first run):
   ```sh
   uv run uvicorn app:app --reload
   ```
3. Try it:
   ```sh
   curl -X POST localhost:8000/coupons -H 'Content-Type: application/json' \
     -d '{"code":"SAVE5","discount_amount":500,"usage_limit":3,"expired_at":"2030-01-01T00:00:00Z"}'
   curl -X POST localhost:8000/coupons/SAVE5/redeem
   ```

`discount_amount` is in minor units (cents). The database path defaults to `./coupons.db`;
set `COUPON_DB` to use another file.

## Run with Docker Compose

```sh
docker compose up --build
```

The API is served on http://localhost:8000. The database lives in the `coupon-data` volume,
so it survives restarts. `docker compose down -v` deletes it.

## Tests

```sh
uv run pytest -q                 # whole suite
uv run pytest -q -k concurrent   # only the concurrency test
```

Each test gets its own temporary database, so `coupons.db` is never touched. The suite covers:

- creating and redeeming a coupon (`201`, `200`)
- missing, expired, used-up and duplicate coupons (`404`, `409`)
- concurrency: 100 redeem requests from 50 threads against a limit of 5 must give exactly
  5 successes and 95 `409`s

## How concurrency is handled

Redeem is one atomic conditional update:

```sql
UPDATE coupon SET used_count = used_count + 1
WHERE code = ? AND used_count < usage_limit AND expired_at > ?
RETURNING ...
```

The check and the increment happen in a single statement, so two requests can never both
take the last use. A `CHECK (used_count <= usage_limit)` constraint in the schema is a second
line of defense. Threads in one process share a single connection, guarded by a
`threading.Lock`.

## Known issues and limits

- **One host only.** The conditional update is safe across threads and across processes on
  the same machine, such as several uvicorn workers on one SQLite file. A 6-process stress
  run got exactly the limit and no more. SQLite can't be shared between machines, though, and
  must not sit on network storage. To scale out to several hosts, move to a server database
  (e.g. PostgreSQL with the same conditional `UPDATE`, or `SELECT ... FOR UPDATE` row locks)
  or keep the counters in Redis (atomic `DECR` or a Lua script) to prevent race conditions
  under heavy load.
- **Writes are serialized.** SQLite allows one writer at a time, so redeem throughput tops out
  at what one writer can do. That's usually thousands per second, and less on slow disks.
  Within one process the `threading.Lock` also serializes reads.
- **Lock timeouts under extreme load.** Other processes wait up to 5 s (`busy_timeout`) for the
  write lock. Past that, the request fails with an unhandled `database is locked` error (`500`),
  not a clean `503`.
- **Error reason is a separate read.** When a redeem is refused, a follow-up `SELECT` decides
  between `404` and the two `409` reasons. Only the message can be off, and only in a narrow
  race (e.g. the coupon expires in between). A use is never wrongly granted.
- **Server clock decides expiry.** `expired_at` is compared to the server's UTC time.
- **`models.py` is out of sync right now.** `Coupon` has no `used_count`, and `expired_at` is
  an `int`, while `db.py` and the tests expect a timezone-aware datetime. The test suite fails
  until these are realigned.
