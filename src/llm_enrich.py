from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import structlog
from dotenv import load_dotenv

load_dotenv()
logger = structlog.get_logger()
LOG_FILE = Path(__file__).resolve().parent.parent / "logs" / "llm_prompts.jsonl"


def calculate_metrics(df: pd.DataFrame, window: int = 30) -> pd.DataFrame:
    required = {"date", "target_currency", "rate"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Colunas ausentes para calcular métricas: {', '.join(sorted(missing))}")

    data = df.copy()
    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    data["rate"] = pd.to_numeric(data["rate"], errors="coerce")
    data = data.dropna(subset=["date", "rate", "target_currency"])
    data = data[data["rate"] > 0].sort_values(["target_currency", "date"])
    if data.empty:
        return pd.DataFrame(columns=["target_currency", "current_rate", "pct_change", "volatility"])

    latest_date = data["date"].max()
    current = data[data["date"] == latest_date][["target_currency", "rate"]].rename(
        columns={"rate": "current_rate"}
    ).set_index("target_currency")

    prior = data[data["date"] < latest_date].sort_values("date").groupby("target_currency").tail(1)
    prior = prior.set_index("target_currency")["rate"].rename("previous_rate")
    result = current.join(prior, how="left")
    result["pct_change"] = ((result["current_rate"] - result["previous_rate"]) / result["previous_rate"] * 100)
    result["volatility"] = data.groupby("target_currency")["rate"].apply(
        lambda values: values.pct_change().tail(window).std() * 100
    )
    result = result.reset_index()
    result["abs_change"] = result["pct_change"].abs()
    return result.sort_values("abs_change", ascending=False).head(5).drop(columns="abs_change")


def generate_llm_prompt(metrics: pd.DataFrame) -> str:
    records = metrics.where(pd.notna(metrics), None).to_dict(orient="records")
    return (
        "Analise os indicadores cambiais abaixo. Diferencie fatos observados de hipóteses, "
        "não invente causas externas e sinalize quando não houver histórico suficiente. "
        "Produza um resumo curto e até três pontos de atenção. Dados: "
        + json.dumps(records, ensure_ascii=False, default=str)
    )


def _log_prompt(prompt: str, run_id: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    }
    with LOG_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def enrich_with_llm(df: pd.DataFrame, run_id: str, simulate_llm: bool = True) -> str:
    metrics = calculate_metrics(df)
    prompt = generate_llm_prompt(metrics)
    if simulate_llm:
        logger.info("llm_simulation", run_id=run_id, currencies=metrics.get("target_currency", pd.Series(dtype=str)).tolist())
        return "Simulação: métricas calculadas localmente; nenhuma chamada externa foi realizada."

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY não configurada. Use SIMULATE_LLM=true ou informe a chave.")

    from openai import OpenAI

    _log_prompt(prompt, run_id)
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=350,
    )
    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("O provedor de LLM retornou uma resposta vazia.")
    logger.info("llm_enrichment_complete", run_id=run_id, model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
    return content.strip()
