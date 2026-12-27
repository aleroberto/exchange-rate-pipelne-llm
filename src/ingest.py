from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
import structlog
from dotenv import load_dotenv
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

load_dotenv()
logger = structlog.get_logger()
BASE_URL = os.getenv("EXCHANGE_BASE_URL", "https://v6.exchangerate-api.com/v6").rstrip("/")
API_KEY = os.getenv("EXCHANGE_API_KEY")
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


@retry(
    retry=retry_if_exception_type(requests.RequestException),
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=2, max=30),
)
def fetch_exchange_rates(base_currency: str = "USD") -> str:
    api_key = os.getenv("EXCHANGE_API_KEY") or API_KEY
    base_url = os.getenv("EXCHANGE_BASE_URL", BASE_URL).rstrip("/")
    if not api_key:
        raise ValueError("Configure EXCHANGE_API_KEY no ambiente ou no arquivo .env.")

    currency = base_currency.strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("A moeda base deve ser um código ISO de três letras.")

    endpoint = f"{base_url}/{api_key}/latest/{currency}"
    response = requests.get(endpoint, timeout=(5, 20))
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("result") not in (None, "success"):
        raise ValueError("A API retornou uma resposta de erro.")
    if not isinstance(payload.get("conversion_rates"), dict):
        raise ValueError("A API retornou uma resposta sem conversion_rates válida.")

    retrieved_at = datetime.now(timezone.utc)
    payload["_metadata"] = {
        "timestamp": retrieved_at.isoformat(),
        "status_code": response.status_code,
        "endpoint": f"latest/{currency}",
    }

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    filename = retrieved_at.strftime("%Y-%m-%d_%H%M%S_%f.json")
    destination = RAW_DIR / filename
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(destination)
    logger.info("exchange_rates_ingested", file=filename, base_currency=currency)
    return str(destination)


def load_local_file(filepath: str | Path):
    import pandas as pd

    source = Path(filepath)
    if not source.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {source}")
    payload = json.loads(source.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return pd.DataFrame(payload)
    if isinstance(payload, dict) and isinstance(payload.get("conversion_rates"), dict):
        return pd.DataFrame([
            {"currency": code, "rate": rate}
            for code, rate in payload["conversion_rates"].items()
        ])
    raise ValueError("Formato de arquivo não suportado.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta cotações cambiais para a camada Raw.")
    parser.add_argument("--base-currency", default="USD")
    args = parser.parse_args()
    print(fetch_exchange_rates(args.base_currency))


if __name__ == "__main__":
    main()
