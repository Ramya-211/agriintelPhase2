"""Request schemas. Hard limits reject physically impossible values (422); the models' training ranges only produce warnings.
`extra="forbid"` so a misspelt field is an error instead of being silently ignored."""
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator



from ..farm import options
from ..farm.schemas import _choice

F = dict(allow_inf_nan=False)


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")
    use_profile: bool = Field(default=False, description="Fill fields you leave out from your farm profile. Nothing is ever invented.")
    crop_cycle_id: int | None = Field(default=None, description="Optional: link this analysis to one of your crop cycles (its crop is used when `crop` is left out).")


class CropIn(_Base):
    N: float | None = Field(default=None, ge=0, le=1000, **F)
    P: float | None = Field(default=None, ge=0, le=1000, **F)
    K: float | None = Field(default=None, ge=0, le=1000, **F)
    temperature: float | None = Field(default=None, ge=-10, le=60, **F)
    humidity: float | None = Field(default=None, ge=0, le=100, **F)
    ph: float | None = Field(default=None, ge=0, le=14, **F)
    rainfall: float | None = Field(default=None, ge=0, le=5000, **F)


class FertilizerIn(_Base):
    crop: str | None = None
    test_date: date | None = Field(default=None, description="When the soil was tested/sampled (optional).")
    value_source: Literal["farmer_entered", "laboratory"] = Field(default="farmer_entered", description="Where the N, P, K values come from.")
    N: float | None = Field(default=None, ge=0, le=1000, **F)
    P: float | None = Field(default=None, ge=0, le=1000, **F)
    K: float | None = Field(default=None, ge=0, le=1000, **F)

    @field_validator("crop")
    @classmethod
    def _crop(cls, v): return _choice(v, options.CROPS, "a crop")

    @field_validator("test_date")
    @classmethod
    def _td(cls, v):
        if v is not None and not (date(2000, 1, 1) <= v <= date.today() + timedelta(days=1)):
            raise ValueError("Test date must be between 2000 and today.")
        return v


 
class YieldIn(_Base):
    crop: str | None = None
    state: str | None = None
    season: str | None = None
    rainfall_mm: float | None = Field(default=None, ge=0, le=10000, **F)
    temp_avg: float | None = Field(default=None, ge=-10, le=50, **F)
    temp_max: float | None = Field(default=None, ge=-10, le=60, **F)
    temp_min: float | None = Field(default=None, ge=-30, le=50, **F)
    fert_kg_per_ha: float | None = Field(default=None, ge=0, le=2000, **F)
    pest_kg_per_ha: float | None = Field(default=None, ge=0, le=100, **F)

    @field_validator("crop")
    @classmethod
    def _crop(cls, v):
        if v is None:
            return None

        from ..ml.yield_model import crop_map

        supported_crops = crop_map().get("supported", {})

        for crop_key in supported_crops:
            if crop_key.lower() == str(v).strip().lower():
                return crop_key

        raise ValueError("Choose a supported yield crop from the list.")

    @field_validator("state")
    @classmethod
    def _state(cls, v):
        return _choice(v, options.STATES, "a state")

    @field_validator("season")
    @classmethod
    def _season(cls, v):
        return _choice(v, options.SEASONS, "a season")
