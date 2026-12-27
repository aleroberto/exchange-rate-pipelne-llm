# Exchange Rate Pipeline — Python, Parquet e enriquecimento opcional com LLM

Pipeline local de dados de câmbio que coleta cotações por API, preserva a resposta bruta, normaliza registros e materializa arquivos Parquet para análise. O enriquecimento com LLM é opcional e fica desativado por padrão.

> **Escopo atual:** implementação local em Python. O repositório não implementa Airflow, Kafka, Spark distribuído, cloud storage ou uma plataforma Lakehouse transacional. Raw/Silver/Gold são diretórios locais que representam etapas do fluxo.

## Fluxo

```mermaid
flowchart LR
    A[Exchange Rate API] --> B[Raw JSON]
    B --> C[Normalização e validação]
    C --> D[Silver Parquet]
    D --> E[Deduplicação e metadados]
    E --> F[Gold Parquet]
    F --> G[Consumo analítico]
    D --> H[LLM opcional]
    H --> I[Resumo textual]
```

## O que está implementado

- Coleta de cotações com timeout e tentativas de repetição.
- Configuração por variáveis de ambiente.
- Preservação da resposta original em JSON.
- Normalização de moeda base, moeda de destino, taxa e instante de coleta.
- Remoção de taxas ausentes ou não positivas.
- Deduplicação por data, moeda base e moeda de destino.
- Materialização de Silver e Gold em Parquet com Snappy.
- Substituição transacional dos registros do dia quando a persistência SQL opcional está configurada.
- Métricas básicas e logs estruturados.
- Enriquecimento opcional com LLM; o modo simulado não faz chamada externa.

## O que não está implementado

- Orquestração por Airflow ou outro scheduler.
- Processamento distribuído com Spark.
- Streaming ou mensageria.
- Catálogo de dados, lineage corporativo ou controle de acesso multiusuário.
- Garantia transacional entre o arquivo Parquet e o banco SQL: são destinos distintos e não participam de uma única transação distribuída.

## Estrutura principal

```text
.
├── main.py
├── app.py
├── .env.example
├── requirements.txt
├── src/
│   ├── ingest.py
│   ├── transform.py
│   ├── load.py
│   ├── llm_enrich.py
│   ├── llm_insights.py
│   └── logging_config.py
├── samples/
└── tests/
```

Dados brutos, arquivos Silver/Gold, banco local, logs, ambientes virtuais e segredos são artefatos locais e não devem ser versionados.

## Requisitos

- Python 3.10 ou superior.
- Chave da API de câmbio para executar a ingestão real.
- Para persistência SQL opcional, uma URI compatível com SQLAlchemy.
- Para enriquecimento real, uma chave OpenAI. Não é necessária para o modo simulado.

## Instalação

```bash
git clone https://github.com/aleroberto/exchange-rate-pipelne-llm.git
cd exchange-rate-pipelne-llm

python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

pip install -r requirements.txt
```

Copie `.env.example` para `.env` e configure pelo menos:

```dotenv
EXCHANGE_BASE_URL=https://v6.exchangerate-api.com/v6
EXCHANGE_API_KEY=your_exchange_rate_api_key
SIMULATE_LLM=true
```

Não compartilhe nem versione o arquivo `.env`. A chave de API é usada apenas na chamada HTTP; ela não é gravada nos metadados do arquivo Raw ou nos logs da aplicação.

## Execução

Executar o pipeline completo:

```bash
python main.py
```

Executar etapas isoladas:

```bash
python -m src.ingest --base-currency USD
python -m src.transform caminho/para/arquivo_raw.json
python -m src.load --date YYYY-MM-DD
```

A ingestão cria um arquivo em `data/raw/`. A transformação cria um arquivo em `data/silver/`. A carga procura arquivos Silver da data indicada e cria `data/gold/YYYY-MM-DD.parquet`.

### Banco SQL opcional

Configure `DB_URI` no `.env`. A carga substitui os registros da data dentro de uma transação SQL. A gravação Parquet e a gravação SQL são operações independentes; se uma delas falhar, a outra não é revertida automaticamente.

### LLM opcional

Por padrão, `SIMULATE_LLM=true` calcula as métricas localmente e não realiza chamadas externas. Para habilitar uma chamada real, configure `OPENAI_API_KEY` e `OPENAI_MODEL`, depois defina `SIMULATE_LLM=false`.

O log de auditoria registra hash do prompt e identificador da execução, não o conteúdo completo do prompt.

## Testes

```bash
pytest -q
```

Os testes cobrem parsing/ingestão simulada, normalização, materialização Parquet e operações auxiliares. Execute a suíte no ambiente local antes de integrar novas alterações.

## Decisões e limitações conhecidas

- O pipeline é batch e local; a frequência de execução depende de quem o inicia.
- A chave natural de deduplicação é data + moeda base + moeda de destino.
- Uma execução posterior para a mesma data substitui o artefato Gold daquele dia.
- A camada Silver mantém um arquivo por data no fluxo principal; múltiplas coletas do mesmo dia podem exigir política de retenção/append mais sofisticada.
- A métrica de variação compara a cotação mais recente com o registro anterior disponível; isso não equivale necessariamente a uma comparação de fechamento mensal.
- O projeto é demonstrativo e não deve ser tratado como recomendação financeira.

## Próximas evoluções

1. Definir política de retenção e particionamento de Raw.
2. Tornar a Silver capaz de preservar múltiplas execuções por janela sem sobrescrita silenciosa.
3. Adicionar testes de falha HTTP, reexecução, schema inválido e consistência entre destinos.
4. Adicionar CI para executar lint e testes.
5. Avaliar orquestração somente quando houver requisito operacional real.

---

Projeto independente para estudo de engenharia de dados com Python.
