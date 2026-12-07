from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..farm import options

Kind = Literal["sowing", "irrigation", "fertilizer", "weeding", "pest_monitoring", "harvest", "other"]


def _blank(v):
    return None if isinstance(v, str) and not v.strip() else v


class _B(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def _blanks(cls, d):
        return {k: _blank(v) for k, v in d.items()} if isinstance(d, dict) else d


def _check_date(v: date | None, what: str):
    if v is not None and not (date(2000, 1, 1) <= v <= date.today() + timedelta(days=366 * 2)):
        raise ValueError(f"{what} must be between 2000 and two years from now.")
    return v


class PlotIn(_B):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    area_ha: float | None = Field(default=None, gt=0, le=1_000_000)
    soil_type: str | None = None
    irrigation: str | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _n(cls, v): return v.strip() if v else v

    @field_validator("soil_type")
    @classmethod
    def _s(cls, v):
        from ..farm.schemas import _choice
        return _choice(v, options.SOIL_TYPES, "a soil type")

    @field_validator("irrigation")
    @classmethod
    def _i(cls, v):
        from ..farm.schemas import _choice
        return _choice(v, options.IRRIGATION, "an irrigation type")


class CycleIn(_B):
    farm_id: int | None = None
    plot_id: int | None = None
    crop: str | None = Field(default=None, max_length=60)
    variety: str | None = Field(default=None, max_length=80)
    season: str | None = None
    area_ha: float | None = Field(default=None, gt=0, le=1_000_000)
    sowing_date: date | None = None
    status: Literal["planned", "active", "harvested", "abandoned"] | None = None
    expected_harvest_start: date | None = None
    expected_harvest_end: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    expenses_inr: float | None = Field(default=None, ge=0, le=1e9)
    loss_percent: float | None = Field(default=None, ge=0, le=100)
    loss_notes: str | None = Field(default=None, max_length=500)
    generate_schedule: bool = True

    @field_validator("crop")
    @classmethod
    def _crop(cls, v):
        if v is None:
            return v
        v = " ".join(v.split())
        return next((c for c in options.CROPS if c.lower() == v.lower()), v.lower())

    @field_validator("season")
    @classmethod
    def _season(cls, v):
        from ..farm.schemas import _choice
        return _choice(v, options.SEASONS, "a season")

    @field_validator("sowing_date")
    @classmethod
    def _sow(cls, v): return _check_date(v, "Sowing date")

    @model_validator(mode="after")
    def _window(self):
        a, b = self.expected_harvest_start, self.expected_harvest_end
        if a and b and b < a:
            raise ValueError("Expected harvest end can't be before its start.")
        return self


class HarvestIn(_B):
    actual_harvest_date: date
    harvest_quantity: float = Field(ge=0, le=1e9)
    harvest_unit: Literal["kg", "quintal", "tonne"]
    expenses_inr: float | None = Field(default=None, ge=0, le=1e9)
    loss_percent: float | None = Field(default=None, ge=0, le=100)
    loss_notes: str | None = Field(default=None, max_length=500)

    @field_validator("actual_harvest_date")
    @classmethod
    def _d(cls, v):
        if v > date.today() + timedelta(days=1):
            raise ValueError("Harvest date can't be in the future; record it once it has happened.")
        return _check_date(v, "Harvest date")


class ActivityIn(_B):
    cycle_id: int | None = None
    farm_id: int | None = None
    kind: Kind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    due_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)
    status: Literal["pending", "done", "skipped"] | None = None
    completed_on: date | None = None

    @field_validator("due_date", "completed_on")
    @classmethod
    def _d(cls, v): return _check_date(v, "Date")
