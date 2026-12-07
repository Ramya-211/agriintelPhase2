from typing import Any
from pydantic import BaseModel, Field, field_validator, model_validator

from . import options


def _blank_to_none(v: Any):
    return None if isinstance(v, str) and not v.strip() else v


def _choice(v, allowed: list[str], what: str):
    """Case-insensitive match against the allowed list, returning the canonical spelling."""
    if v is None:
        return None
    for a in allowed:
        if a.lower() == str(v).strip().lower():
            return a
    raise ValueError(f"Choose {what} from the list.")


class FarmIn(BaseModel):
    """Partial update: only fields present in the request are changed; an explicit null clears a field."""
    name: str | None = Field(default=None, max_length=120)
    state: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    area_ha: float | None = Field(default=None, gt=0, le=1_000_000)
    soil_type: str | None = None
    soil_ph: float | None = Field(default=None, ge=0, le=14)
    nitrogen: float | None = Field(default=None, ge=0, le=1000)
    phosphorus: float | None = Field(default=None, ge=0, le=1000)
    potassium: float | None = Field(default=None, ge=0, le=1000)
    irrigation: str | None = None
    current_crop: str | None = None
    season: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _blanks(cls, data):
        return {k: _blank_to_none(v) for k, v in data.items()} if isinstance(data, dict) else data

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return v.strip() if v else v

    @field_validator("state")
    @classmethod
    def _state(cls, v): return _choice(v, options.STATES, "a state")

    @field_validator("soil_type")
    @classmethod
    def _soil(cls, v): return _choice(v, options.SOIL_TYPES, "a soil type")

    @field_validator("irrigation")
    @classmethod
    def _irr(cls, v): return _choice(v, options.IRRIGATION, "an irrigation type")

    @field_validator("current_crop")
    @classmethod
    def _crop(cls, v): return _choice(v, options.CROPS, "a crop")

    @field_validator("season")
    @classmethod
    def _season(cls, v): return _choice(v, options.SEASONS, "a season")

    @model_validator(mode="after")
    def _coords_together(self):
        sent = self.model_fields_set
        if {"latitude", "longitude"} & sent and (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both latitude and longitude, or neither.")
        return self
