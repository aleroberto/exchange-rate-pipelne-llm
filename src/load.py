from __future__ import annotations

import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text

from src.logging_config import get_logger, log_metrics

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent.parent
SILVER_DIR = BASE_DIR / "data" / "silver"
GOLD_DIR = BASE_DIR / "data" / "gold"
DB_URI = os.getenv("DB_URI") or os.getenv("DATABASE_URL")


def aggregate_silver_files(run_id: str | None = None, date_str: str | None = None) -> str | None:
    run_id = run_id or uuid.uuid4().hex
    logger = get_logger(run_id=run_id, service="load")
    started = time.perf_counter()
    date_str = date_str or datetime.now(timezone.utc).date().isoformat()

    files = sorted(SILVER_DIR.glob(f"{date_str}*.parquet")) if SILVER_DIR.exists() else []
    if not files:
        logger.warning("no_silver_files", date=date_str)
        return None

    frames = [pd.read_parquet(path) for path in files]
    df = pd.concat(frames, ignore_index=True)
    required = {"date", "base_currency", "target_currency", "rate", "retrieved_at"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Silver sem colunas obrigatórias: {', '.join(sorted(missing))}")

    df["rate"] = pd.to_numeric(df["rate"], errors="coerce")
    df = df.dropna(subset=["rate", "target_currency", "base_currency"])
    df = df[df["rate"] > 0].copy()
    df["retrieved_at"] = pd.to_datetime(df["retrieved_at"], utc=True, errors="coerce")
    df = df.dropna(subset=["retrieved_at"])
    df = df.sort_values("retrieved_at").drop_duplicates(
        subset=["date", "base_currency", "target_currency"], keep="last"
    )
    if df.empty:
        raise ValueError(f"Nenhum registro válido para a data {date_str}.")

    df["run_id"] = run_id
    df["pipeline_version"] = "1.1"
    GOLD_DIR.mkdir(parents=True, exist_ok=True)
    gold_file = GOLD_DIR / f"{date_str}.parquet"
    temp_file = GOLD_DIR / f".{date_str}.{run_id}.tmp.parquet"
    df.to_parquet(temp_file, engine="pyarrow", compression="snappy", index=False)
    temp_file.replace(gold_file)

    if DB_URI:
        engine = create_engine(DB_URI)
        try:
            with engine.begin() as connection:
                if inspect(connection).has_table("exchange_rates"):
                    connection.execute(
                        text("DELETE FROM exchange_rates WHERE date = :date"),
                        {"date": date_str},
                    )
                df.to_sql(
                    "exchange_rates",
                    con=connection,
                    if_exists="append",
                    index=False,
                    method="multi",
                    chunksize=1000,
                )
        finally:
            engine.dispose()

    log_metrics(logger, "load", len(df), time.perf_counter() - started)
    logger.info("gold_materialized", file=gold_file.name, records=len(df))
    return str(gold_file)


def save_to_parquet(df: pd.DataFrame, outfile: str | Path) -> None:
    destination = Path(outfile)
    destination.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(destination, index=False)


def save_to_sqlite(
    df: pd.DataFrame,
    dbfile: str | Path,
    table_name: str,
    date_str: str | None = None,
) -> None:
    connection = sqlite3.connect(dbfile)
    try:
        if date_str:
            # Table names are caller-controlled in this local utility; values stay parameterized.
            connection.execute(f'DELETE FROM "{table_name}" WHERE date = ?', (date_str,))
        df.to_sql(table_name, connection, if_exists="append", index=False)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main(date_str: str | None = None) -> None:
    result = aggregate_silver_files(date_str=date_str)
    if result:
        print(f"Gold criado: {result}")
    else:
        print(f"Nenhum arquivo Silver encontrado para {date_str or 'a data atual'}.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Materializa arquivos Silver na camada Gold.")
    parser.add_argument("--date")
    args = parser.parse_args()
    main(date_str=args.date)
