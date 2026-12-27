import json
import os

from src import ingest


def test_fetch_exchange_rates(monkeypatch, tmp_path):
    class MockResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"result": "success", "base_code": "USD", "conversion_rates": {"USD": 1.0, "EUR": 0.9}}

    def mock_get(*args, **kwargs):
        assert "secret-test-key" in args[0]
        assert kwargs["timeout"] == (5, 20)
        return MockResponse()

    monkeypatch.setenv("EXCHANGE_API_KEY", "secret-test-key")
    monkeypatch.setenv("EXCHANGE_BASE_URL", "https://example.test/v6")
    monkeypatch.setattr(ingest, "RAW_DIR", tmp_path)
    monkeypatch.setattr("requests.get", mock_get)

    filepath = ingest.fetch_exchange_rates(base_currency="USD")
    assert os.path.exists(filepath)

    with open(filepath, encoding="utf-8") as handle:
        data = json.load(handle)
    assert "conversion_rates" in data
    assert data["_metadata"]["endpoint"] == "latest/USD"
    assert "secret-test-key" not in json.dumps(data["_metadata"])
