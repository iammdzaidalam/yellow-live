CREATE TABLE IF NOT EXISTS coupon (
    code            TEXT    PRIMARY KEY,
    discount_amount INTEGER NOT NULL CHECK (discount_amount > 0),          -- minor units (cents)
    usage_limit     INTEGER NOT NULL CHECK (usage_limit > 0),
    used_count      INTEGER NOT NULL DEFAULT 0
                    CHECK (used_count >= 0 AND used_count <= usage_limit),
    expired_at      INTEGER NOT NULL                                       -- unix epoch seconds, UTC
) WITHOUT ROWID;
