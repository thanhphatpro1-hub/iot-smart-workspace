"""AI inference engine (T09) with plugin RandomForest model and rule fallback.

Features (exact order locked in PROJECT_SPEC.md):
    1. temperature
    2. humidity
    3. delta_temp
    4. delta_hum

Classes (exact labels locked in PROJECT_SPEC.md):
    - Normal
    - Warning
    - Anomaly
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_PATH = ROOT_DIR / "ai" / "models" / "anomaly_rf.joblib"
FEATURE_COLUMNS = ["temperature", "humidity", "delta_temp", "delta_hum"]
VALID_LABELS = ("Normal", "Warning", "Anomaly")


@dataclass(frozen=True)
class PredictionResult:
    """Structured result returned by AIEngine.predict()."""

    label: str
    confidence: float
    inference_ms: float
    delta_temp: float
    delta_hum: float
    engine_mode: str


class AIEngine:
    """Plugin anomaly classifier supporting trained RandomForest and rule fallback."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        temp_warn_threshold: float | None = None,
        temp_alert_threshold: float | None = None,
        hum_alert_threshold: float | None = None,
    ) -> None:
        resolved_model = (
            DEFAULT_MODEL_PATH
            if model_path is None
            else (
                Path(model_path)
                if Path(model_path).is_absolute()
                else ROOT_DIR / Path(model_path)
            )
        )
        self.model_path: Path = resolved_model

        self.temp_warn_threshold: float = (
            float(temp_warn_threshold)
            if temp_warn_threshold is not None
            else float(os.getenv("TEMP_WARN_THRESHOLD", "32.0"))
        )
        self.temp_alert_threshold: float = (
            float(temp_alert_threshold)
            if temp_alert_threshold is not None
            else float(os.getenv("TEMP_ALERT_THRESHOLD", "35.0"))
        )
        self.hum_alert_threshold: float = (
            float(hum_alert_threshold)
            if hum_alert_threshold is not None
            else float(os.getenv("HUM_ALERT_THRESHOLD", "80.0"))
        )
        # Humidity warning band sits 8% below alert threshold (default 72.0% when alert=80.0%).
        self.hum_warn_threshold: float = max(0.0, self.hum_alert_threshold - 8.0)

        self._model: Any = None
        self._engine_mode: str = "fallback_rule"
        self._prev_temp: float | None = None
        self._prev_hum: float | None = None

        self._load_model_if_available()

    @property
    def engine_mode(self) -> str:
        """Return active inference mode: 'rf_model' or 'fallback_rule'."""
        return self._engine_mode

    def _load_model_if_available(self) -> None:
        if self.model_path.is_file():
            self._model = joblib.load(self.model_path)
            self._engine_mode = "rf_model"
        else:
            self._model = None
            self._engine_mode = "fallback_rule"

    def reset_state(self) -> None:
        """Reset previous reading memory used to compute delta_temp and delta_hum."""
        self._prev_temp = None
        self._prev_hum = None

    def _predict_fallback(
        self,
        temperature: float,
        humidity: float,
        delta_temp: float,
        delta_hum: float,
    ) -> tuple[str, float]:
        """Deterministic rule-based classification before Gate 3 real training data."""
        temp_over_alert = temperature >= self.temp_alert_threshold
        hum_over_alert = humidity >= self.hum_alert_threshold
        rapid_hot_spike = delta_temp >= 6.0 and temperature >= self.temp_warn_threshold
        rapid_hum_spike = delta_hum >= 15.0 and humidity >= self.hum_warn_threshold

        if temp_over_alert or hum_over_alert or rapid_hot_spike or rapid_hum_spike:
            margin_t = max(0.0, temperature - self.temp_alert_threshold)
            margin_h = max(0.0, humidity - self.hum_alert_threshold)
            confidence = min(0.99, 0.90 + 0.02 * margin_t + 0.008 * margin_h)
            return "Anomaly", round(confidence, 4)

        temp_over_warn = temperature >= self.temp_warn_threshold
        hum_over_warn = humidity >= self.hum_warn_threshold
        moderate_spike = delta_temp >= 2.5 and temperature >= (self.temp_warn_threshold - 1.5)

        if temp_over_warn or hum_over_warn or moderate_spike:
            margin_t = max(0.0, temperature - self.temp_warn_threshold)
            margin_h = max(0.0, humidity - self.hum_warn_threshold)
            confidence = min(0.94, 0.84 + 0.02 * margin_t + 0.008 * margin_h)
            return "Warning", round(confidence, 4)

        headroom_t = max(0.0, self.temp_warn_threshold - temperature)
        headroom_h = max(0.0, self.hum_warn_threshold - humidity)
        confidence = min(0.98, 0.88 + 0.015 * headroom_t + 0.005 * headroom_h)
        return "Normal", round(confidence, 4)

    def predict(self, temperature: float, humidity: float) -> PredictionResult:
        """Predict microclimate status from current temperature and humidity."""
        temp_val = float(temperature)
        hum_val = float(humidity)

        delta_temp = 0.0 if self._prev_temp is None else round(temp_val - self._prev_temp, 4)
        delta_hum = 0.0 if self._prev_hum is None else round(hum_val - self._prev_hum, 4)

        self._prev_temp = temp_val
        self._prev_hum = hum_val

        t0 = time.perf_counter()

        if self._model is not None and self._engine_mode == "rf_model":
            features_df = pd.DataFrame(
                [[temp_val, hum_val, delta_temp, delta_hum]],
                columns=FEATURE_COLUMNS,
            )
            raw_pred = self._model.predict(features_df)[0]
            label = str(raw_pred)
            if label not in VALID_LABELS:
                label = "Anomaly"
            if hasattr(self._model, "predict_proba"):
                probs = self._model.predict_proba(features_df)[0]
                confidence = round(float(max(probs)), 4)
            else:
                confidence = 1.0
        else:
            label, confidence = self._predict_fallback(
                temp_val, hum_val, delta_temp, delta_hum
            )

        inference_ms = round((time.perf_counter() - t0) * 1000.0, 4)
        confidence = max(0.0, min(1.0, float(confidence)))

        return PredictionResult(
            label=label,
            confidence=confidence,
            inference_ms=inference_ms,
            delta_temp=delta_temp,
            delta_hum=delta_hum,
            engine_mode=self._engine_mode,
        )


def detect_ai_engine_mode(model_path: str | Path | None = None) -> str:
    """Lightweight helper for UI/diagnostics to report active AI engine mode."""
    resolved = (
        DEFAULT_MODEL_PATH
        if model_path is None
        else (
            Path(model_path)
            if Path(model_path).is_absolute()
            else ROOT_DIR / Path(model_path)
        )
    )
    return "rf_model" if resolved.is_file() else "fallback_rule"
