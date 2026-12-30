from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Cik = Annotated[str, StringConstraints(pattern=r"^\d{10}$")]


class SecEntity(BaseModel):
    """Issuer identity from the SEC submissions feed."""

    cik: Cik
    name: Text
    sic: Text | None = None
    sic_description: Text | None = None
    fiscal_year_end: Text | None = Field(
        default=None, description="Fiscal year end as MMDD, as reported by the SEC."
    )
