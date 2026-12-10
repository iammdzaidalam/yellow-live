from pydantic import AwareDatetime, BaseModel, Field


class CouponCreate(BaseModel):
    code: str 
    discount_amount: int 
    usage_limit: int 
    expired_at: int

class Coupon(CouponCreate):
    code: str
