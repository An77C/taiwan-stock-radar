from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

SIGNAL_TYPES = ("蓄勢突破候選", "族群補漲候選", "轉弱預警")


@dataclass
class ModelParams:
    trade_date: str
    min_signal_score: int = 75
    base_min_signal_score: int = 75
    enabled_signal_types: dict[str, bool] = field(
        default_factory=lambda: {t: True for t in SIGNAL_TYPES}
    )
    adjustments: list[dict[str, Any]] = field(default_factory=list)
    data_qa: dict[str, Any] = field(default_factory=dict)
    validation_summary: dict[str, Any] = field(default_factory=dict)
    updated_at: str = ""

    def __post_init__(self) -> None:
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat(timespec="seconds")

    def is_type_enabled(self, signal_type: str) -> bool:
        return self.enabled_signal_types.get(signal_type, True)

    def to_dict(self) -> dict:
        return {
            "trade_date": self.trade_date,
            "min_signal_score": self.min_signal_score,
            "base_min_signal_score": self.base_min_signal_score,
            "enabled_signal_types": self.enabled_signal_types,
            "adjustments": self.adjustments,
            "data_qa": self.data_qa,
            "validation_summary": self.validation_summary,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ModelParams:
        enabled = data.get("enabled_signal_types") or {t: True for t in SIGNAL_TYPES}
        for t in SIGNAL_TYPES:
            enabled.setdefault(t, True)
        return cls(
            trade_date=str(data.get("trade_date", "")),
            min_signal_score=int(data.get("min_signal_score", 75)),
            base_min_signal_score=int(data.get("base_min_signal_score", 75)),
            enabled_signal_types=enabled,
            adjustments=list(data.get("adjustments") or []),
            data_qa=dict(data.get("data_qa") or {}),
            validation_summary=dict(data.get("validation_summary") or {}),
            updated_at=str(data.get("updated_at", "")),
        )

    @classmethod
    def default_for(cls, trade_date: str, base_score: int = 75) -> ModelParams:
        return cls(
            trade_date=trade_date,
            min_signal_score=base_score,
            base_min_signal_score=base_score,
        )


def model_params_path(data_dir: Path) -> Path:
    return data_dir / "model_params.json"


def load_model_params(data_dir: Path, trade_date: str, base_score: int = 75) -> ModelParams:
    path = model_params_path(data_dir)
    if not path.exists():
        return ModelParams.default_for(trade_date, base_score)
    data = json.loads(path.read_text(encoding="utf-8"))
    params = ModelParams.from_dict(data)
    if params.trade_date != trade_date:
        # 沿用門檻設定，更新日期
        params.trade_date = trade_date
    return params


def save_model_params(data_dir: Path, params: ModelParams) -> None:
    path = model_params_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    params.updated_at = datetime.now().isoformat(timespec="seconds")
    path.write_text(json.dumps(params.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
