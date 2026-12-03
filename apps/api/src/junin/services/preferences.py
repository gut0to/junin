from __future__ import annotations

import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from junin.config import get_settings
from junin.errors import conflict
from junin.models import Preferences, Workspace
from junin.timeutil import valid_timezone

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
Band = Literal["critical", "high", "moderate", "low"]


class Thresholds(BaseModel):
    critical: int = Field(90, ge=1, le=100)
    high: int = Field(70, ge=1, le=100)
    moderate: int = Field(40, ge=1, le=100)
    low: int = Field(20, ge=1, le=100)

    @model_validator(mode="after")
    def _ordered(self) -> Thresholds:
        if not (self.critical > self.high > self.moderate > self.low):
            raise ValueError("limiares devem ser decrescentes: crítica > alta > moderada > contexto")
        return self


class PreferencesData(BaseModel):
    timezone: str = "America/Sao_Paulo"
    quiet_start: str = "22:00"
    quiet_end: str = "07:00"
    critical_exceptions: bool = False
    briefing_morning: str | None = "07:30"
    briefing_midday: str | None = None
    briefing_evening: str | None = "18:30"
    premeeting_minutes: int = Field(30, ge=0, le=240)
    followup_business_days: int = Field(3, ge=1, le=30)
    alert_cooldown_minutes: int = Field(60, ge=0, le=1440)
    thresholds: Thresholds = Field(default_factory=Thresholds)
    push_min_band: Band = "high"
    grok_min_band: Band = "high"
    retention_messages_days: int = Field(90, ge=1, le=3650)
    retention_audio_hours: int = Field(24, ge=1, le=720)
    ai_daily_token_limit: int | None = Field(None, ge=0)
    ai_monthly_cost_limit_usd: float | None = Field(None, ge=0)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if not valid_timezone(v):
            raise ValueError("fuso horário inválido")
        return v

    @field_validator("quiet_start", "quiet_end", "briefing_morning", "briefing_midday", "briefing_evening")
    @classmethod
    def _hhmm(cls, v: str | None) -> str | None:
        if v is not None and not HHMM.match(v):
            raise ValueError("use o formato HH:MM")
        return v

    def daily_token_limit(self) -> int:
        return self.ai_daily_token_limit if self.ai_daily_token_limit is not None else get_settings().ai_daily_token_limit

    def monthly_cost_limit(self) -> float:
        if self.ai_monthly_cost_limit_usd is not None:
            return self.ai_monthly_cost_limit_usd
        return get_settings().ai_monthly_cost_limit_usd


def get_prefs(db: Session, workspace_id: uuid.UUID) -> PreferencesData:
    row = db.get(Preferences, workspace_id)
    return PreferencesData.model_validate(row.data if row else {})


def update_prefs(db: Session, workspace_id: uuid.UUID, patch: dict[str, object], version: int) -> tuple[PreferencesData, int]:
    row = db.get(Preferences, workspace_id)
    if row is None:
        row = Preferences(workspace_id=workspace_id, data={}, version=1)
        db.add(row)
        db.flush()
    if row.version != version:
        raise conflict()
    merged = {**PreferencesData.model_validate(row.data).model_dump(), **patch}
    data = PreferencesData.model_validate(merged)
    row.data = data.model_dump()
    row.version += 1
    ws = db.get(Workspace, workspace_id)
    if ws is not None:
        ws.timezone = data.timezone
    return data, row.version


def band_for(score: int, prefs: PreferencesData) -> str | None:
    t = prefs.thresholds
    if score >= t.critical:
        return "critical"
    if score >= t.high:
        return "high"
    if score >= t.moderate:
        return "moderate"
    if score >= t.low:
        return "low"
    return None


BAND_ORDER = {"low": 0, "moderate": 1, "high": 2, "critical": 3}
