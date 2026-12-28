"""The shape of one deal, and the rules it must pass before it can go in the database.

Usage:  python src/models.py      (runs a few test deals at the bottom of this file)

Claude reads the documents and copies numbers exactly as written (sq ft, £ per sq ft).
This file checks them, and does the unit conversions in Python, because language models
can make mistakes in arithmetic and code doesn't.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SQFT_PER_SQM = 10.764          # 1 square metre = 10.764 square feet
MAX_SIZE_MISMATCH = 0.05       # the two sizes in a document may differ by up to 5% (rounding)


class Deal(BaseModel):
    """One letting or sale, as Claude found it in a document."""
    model_config = ConfigDict(extra="forbid")      # reject any field we didn't ask for

    deal_type: Literal["letting", "sale"]
    status: Literal["completed", "under_offer", "asking"]
    address_text: str = Field(min_length=3)
    borough: str | None = None

    size_sqft: float | None = Field(default=None, gt=0)
    stated_sqm: float | None = Field(default=None, gt=0)     # only if the document also gives sq m
    rent_psf: float | None = Field(default=None, gt=0, le=100)
    price_gbp: float | None = Field(default=None, gt=0)
    # (change 1 line): only allow a yield from 0 to 15.
    yield_pct: float | None = Field(default=None, ge=0, le=15)

    tenant: str | None = None
    buyer: str | None = None
    deal_month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")   # 'YYYY-MM'
    page: int = Field(ge=1)
    source_quote: str = Field(min_length=5)

    @model_validator(mode="after")
    def check_deal_has_numbers(self):
        """A letting needs a rent. A sale needs a price or a yield."""
        # (2 lines): if this is a letting and rent_psf is None, raise a ValueError.
        if self.deal_type == "letting" and self.rent_psf is None:
            raise ValueError("a letting needs a rent")
        if self.deal_type == "sale" and self.price_gbp is None and self.yield_pct is None:
            raise ValueError("a sale needs a price or a yield")
        return self

    @property
    def size_sqm(self):
        """Size in square metres, or None if the document gave no size."""
        if self.size_sqft is None:
            return None
        # (1 line): return the size in sq m, rounded to 1 decimal place.
        return round(self.size_sqft / SQFT_PER_SQM, 1)

    @property
    def rent_gbp_sqm_pa(self):
        """Rent per square metre per year, or None if there is no rent."""
        if self.rent_psf is None:
            return None
        return round(self.rent_psf * SQFT_PER_SQM, 2)

    @property
    def deal_quarter(self):
        """'2024-12' -> '2024-Q4', the format the database wants."""
        if self.deal_month is None:
            return None
        year, month = self.deal_month.split("-")
        # (2 lines): work out the quarter (1 to 4), then return text like '2024-Q4'.
        quarter = (int(month) - 1) // 3 + 1
        return f"{year}-Q{quarter}"

    @property
    def size_warning(self):
        """True if the document's own sq ft and sq m figures disagree. A person should then check it."""
        if self.size_sqm is None or self.stated_sqm is None:
            return False
        return abs(self.size_sqm - self.stated_sqm) / self.stated_sqm > MAX_SIZE_MISMATCH


# ---------- Tests: run this file to check your work ----------

GOOD_LETTING = {
    "deal_type": "letting", "status": "completed", "address_text": "Unit A9, Eldon Way, NW10",
    "size_sqft": 2198, "rent_psf": 36.40, "tenant": "Isembard", "deal_month": "2024-12",
    "page": 6, "source_quote": "Unit A9, Eldon Way ... £36.40",
}
GOOD_SALE = {
    "deal_type": "sale", "status": "completed", "address_text": "Trafalgar Trading Estate, Enfield",
    "price_gbp": 27_400_000, "yield_pct": 3.73, "page": 3, "source_quote": "sold for £27.4m",
}


def is_rejected(data):
    """True if the rules refuse this deal."""
    try:
        Deal(**data)
        return False
    except ValidationError:
        return True


def run_tests():
    letting = Deal(**GOOD_LETTING)
    odd_size = Deal(**{**GOOD_LETTING, "size_sqft": 1000, "stated_sqm": 935})
    good_size = Deal(**{**GOOD_LETTING, "size_sqft": 5592, "stated_sqm": 520})
    quarters = [Deal(**{**GOOD_LETTING, "deal_month": f"2024-{m:02d}"}).deal_quarter for m in (1, 3, 4, 9, 10, 12)]

    checks = [
        ("a good sale is accepted", not is_rejected(GOOD_SALE)),
        ("TODO 1: a yield of 373 is rejected", is_rejected({**GOOD_SALE, "yield_pct": 373})),
        ("TODO 1: a negative yield is rejected", is_rejected({**GOOD_SALE, "yield_pct": -1})),
        ("TODO 2: a letting with no rent is rejected", is_rejected({**GOOD_LETTING, "rent_psf": None})),
        ("a sale with no price or yield is rejected", is_rejected({**GOOD_SALE, "price_gbp": None, "yield_pct": None})),
        ("TODO 3: 2,198 sq ft becomes 204.2 sq m", letting.size_sqm == 204.2),
        ("TODO 4: months turn into the right quarters",
         quarters == ["2024-Q1", "2024-Q1", "2024-Q2", "2024-Q3", "2024-Q4", "2024-Q4"]),
        ("1,000 sq ft vs 935 sq m gives a warning", odd_size.size_warning),
        ("5,592 sq ft vs 520 sq m gives no warning", not good_size.size_warning),
    ]
    for name, passed in checks:
        print(f"{'PASS' if passed else 'FAIL'}  {name}")
    print(f"\n{sum(passed for _, passed in checks)} of {len(checks)} passed")


if __name__ == "__main__":
    run_tests()
