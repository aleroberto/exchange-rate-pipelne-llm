from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

from src import ingest, transform, load, llm_enrich
from src.logging_config import get_logger, get_run_id, log_metrics

load_dotenv()


def main() -> None:
    run_id = get_run_id()
    logger = get_logger(run_id=run_id, service="exchange-rate-pipeline")
    started = time.perf_counter()
    logger.info("pipeline_started")

    try:
        step = time.perf_counter()
        raw_file = ingest.fetch_exchange_rates(base_currency=os.getenv("BASE_CURRENCY", "USD"))
        log_metrics(logger, "ingest", 1, time.perf_counter() - step)

        step = time.perf_counter()
        silver_file = transform.transform_file(raw_file)
        silver_df = pd.read_parquet(silver_file)
        log_metrics(logger, "transform", len(silver_df), time.perf_counter() - step)

        step = time.perf_counter()
        gold_file = load.aggregate_silver_files(run_id=run_id, date_str=Path(silver_file).stem)
        if not gold_file:
            raise RuntimeError("A etapa Gold não gerou um arquivo de saída.")
        log_metrics(logger, "load", len(silver_df), time.perf_counter() - step)

        simulate = os.getenv("SIMULATE_LLM", "true").strip().lower() in {"1", "true", "yes", "sim"}
        step = time.perf_counter()
        summary = llm_enrich.enrich_with_llm(silver_df, run_id=run_id, simulate_llm=simulate)
        logger.info("llm_enrichment_complete", summary=summary[:500])
        log_metrics(logger, "llm_enrichment", 1, time.perf_counter() - step)
        logger.info("pipeline_succeeded", raw_file=Path(raw_file).name, silver_file=Path(silver_file).name, gold_file=Path(gold_file).name)
    except Exception:
        logger.exception("pipeline_failed")
        raise
    finally:
        logger.info("pipeline_finished", elapsed_seconds=round(time.perf_counter() - started, 3))


if __name__ == "__main__":
    main()
