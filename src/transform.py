from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
SILVER_DIR = BASE_DIR / "data" / "silver"


def clean_data(df: pd.DataFrame, base_currency: str = "USD", date_str: str | None = None) -> pd.DataFrame:
    """Normalize exchange-rate rows and discard records without a positive numeric rate."""
    if df.empty:
        return pd.DataFrame(columns=[
            "date", "base_currency", "target_currency", "rate", "retrieved_at"
        ])

    normalized = df.copy()
    if "target_currency" not in normalized.columns:
        if "currency" not in normalized.columns:
            raise ValueError("Entrada precisa conter 'currency' ou 'target_currency'.")
        normalized = normalized.rename(columns={"currency": "target_currency"})

    if "rate" not in normalized.columns:
        raise ValueError("Entrada precisa conter a coluna 'rate'.")

    if "base_currency" not in normalized.columns:
        normalized["base_currency"] = base_currency

    normalized["rate"] = pd.to_numeric(normalized["rate"], errors="coerce")
    normalized = normalized.dropna(subset=["target_currency", "rate"])
    normalized = normalized[normalized["rate"] > 0].copy()
    normalized["target_currency"] = normalized["target_currency"].astype(str).str.upper().str.strip()
    normalized = normalized[normalized["target_currency"] != ""]
    normalized["base_currency"] = normalized["base_currency"].astype(str).str.upper().str.strip()

    if "date" not in normalized.columns:
        normalized["date"] = date_str or datetime.now(timezone.utc).date().isoformat()
    if "retrieved_at" not in normalized.columns:
        normalized["retrieved_at"] = datetime.now(timezone.utc).isoformat()

    normalized["date"] = pd.to_datetime(normalized["date"], errors="coerce").dt.date.astype("string")
    normalized = normalized.dropna(subset=["date"])
    normalized = normalized.drop_duplicates(
        subset=["date", "base_currency", "target_currency"], keep="last"
    )
    return normalized[[
        "date", "base_currency", "target_currency", "rate", "retrieved_at"
    ]].reset_index(drop=True)


def transform_data(df: pd.DataFrame, date_str: str, base_currency: str = "USD") -> Path:
    SILVER_DIR.mkdir(parents=True, exist_ok=True)
    normalized = clean_data(df, base_currency=base_currency, date_str=date_str)
    if normalized.empty:
        raise ValueError("Nenhuma cotação válida encontrada para materializar em Silver.")
    silver_file = SILVER_DIR / f"{date_str}.parquet"
    normalized.to_parquet(silver_file, index=False, compression="snappy")
    return silver_file


def transform_file(filepath: str | Path) -> Path:
    source = Path(filepath)
    with source.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)

    if not isinstance(payload, dict) or not isinstance(payload.get("conversion_rates"), dict):
        raise ValueError("JSON de origem não contém um objeto 'conversion_rates' válido.")

    base_currency = payload.get("base_code") or payload.get("base_currency") or "USD"
    metadata = payload.get("_metadata") or {}
    retrieved_at = metadata.get("timestamp") or datetime.now(timezone.utc).isoformat()
    date_str = str(retrieved_at)[:10]
    rows = [
        {
            "target_currency": currency,
            "rate": rate,
            "base_currency": base_currency,
            "date": date_str,
            "retrieved_at": retrieved_at,
        }
        for currency, rate in payload["conversion_rates"].items()
    ]
    return transform_data(pd.DataFrame(rows), date_str=date_str, base_currency=base_currency)


def main(date_str: str) -> Path:
    raise SystemExit(
        "Use transform_file(caminho_json) para transformar um arquivo bruto de ingestão."
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Transforma um JSON bruto em Parquet Silver.")
    parser.add_argument("input_file", help="Caminho do JSON bruto")
    args = parser.parse_args()
    print(transform_file(args.input_file))
