"""Loading of configuration files and environment settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"


@dataclass(frozen=True)
class ColumnSpec:
    """One Excel column and how it maps into the Python data model."""

    excel: str
    field: str
    type: str
    form_question: str | None = None


@dataclass(frozen=True)
class ColumnConfig:
    table_name: str
    columns: tuple[ColumnSpec, ...]

    @property
    def excel_headers(self) -> list[str]:
        return [c.excel for c in self.columns]

    def by_excel(self) -> dict[str, ColumnSpec]:
        return {c.excel: c for c in self.columns}


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Configuration file {path} must contain a mapping at the top level.")
    return data


def load_column_config(path: str | Path | None = None) -> ColumnConfig:
    """Load config/columns.yaml (Excel header -> internal field mapping)."""
    data = _read_yaml(Path(path) if path else CONFIG_DIR / "columns.yaml")
    columns = tuple(ColumnSpec(**c) for c in data["columns"])
    fields = [c.field for c in columns]
    if len(fields) != len(set(fields)):
        raise ValueError("columns.yaml contains duplicate field names.")
    return ColumnConfig(table_name=data.get("table_name", "Responses"), columns=columns)


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    """Load the (illustrative) validation rules file."""
    rules = _read_yaml(Path(path) if path else CONFIG_DIR / "validation_rules.yaml")
    for key in ("statuses", "mandatory_fields", "allowed_values"):
        if key not in rules:
            raise ValueError(f"Validation rules file is missing the '{key}' section.")
    return rules


def env_path(name: str, default: str) -> Path:
    """Read a path from the environment (or .env), relative to the project root."""
    value = os.getenv(name, default)
    p = Path(value)
    return p if p.is_absolute() else PROJECT_ROOT / p
