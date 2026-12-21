"""Runtime configuration from environment variables (all optional)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Settings:
    project_name: str = "SafarLog Fleet Tracker"
    currency: str = "PKR"
    max_daily_km: float = 700.0
    low_mileage_ratio: float = 0.85
    price_deviation_pct: float = 12.0

    @classmethod
    def from_env(cls) -> "Settings":
        def number(name: str, default: float) -> float:
            raw = os.getenv(name)
            if raw is None:
                return default
            try:
                return float(raw)
            except ValueError as exc:
                raise ValueError(f"{name} must be a number, got {raw!r}") from exc

        settings = cls(
            project_name=os.getenv("SAFARLOG_PROJECT_NAME", cls.project_name),
            currency=os.getenv("SAFARLOG_CURRENCY", cls.currency),
            max_daily_km=number("SAFARLOG_MAX_DAILY_KM", cls.max_daily_km),
            low_mileage_ratio=number(
                "SAFARLOG_LOW_MILEAGE_RATIO", cls.low_mileage_ratio),
            price_deviation_pct=number(
                "SAFARLOG_PRICE_DEVIATION_PCT", cls.price_deviation_pct),
        )
        if settings.max_daily_km <= 0:
            raise ValueError("SAFARLOG_MAX_DAILY_KM must be positive")
        if not 0 < settings.low_mileage_ratio < 1:
            raise ValueError("SAFARLOG_LOW_MILEAGE_RATIO must be between 0 and 1")
        if settings.price_deviation_pct <= 0:
            raise ValueError("SAFARLOG_PRICE_DEVIATION_PCT must be positive")
        return settings
