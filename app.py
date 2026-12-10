from fastapi import FastAPI, HTTPException, status

import db
from models import Coupon, CouponCreate

app = FastAPI(title="Coupon service")

# 422 for invalid request bodies is returned by FastAPI from the Pydantic models.


@app.post("/coupons", response_model=Coupon, status_code=status.HTTP_201_CREATED)
def create_coupon(data: CouponCreate) -> Coupon:
    try:
        return db.create_coupon(data)
    except db.Conflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))


@app.get("/coupons/{code}", response_model=Coupon)
def get_coupon(code: str) -> Coupon:
    try:
        return db.get_coupon(code)
    except db.NotFound as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))


@app.post("/coupons/{code}/redeem", response_model=Coupon)
def redeem_coupon(code: str) -> Coupon:
    try:
        return db.redeem_coupon(code)
    except db.NotFound as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    except db.Conflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
