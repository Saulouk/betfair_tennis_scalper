FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    openssl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY bot/ bot/
COPY monitor/ monitor/
COPY scripts/ scripts/
COPY live_model_monitor.py backtest_match.py check_monitor.sh ./

RUN pip install --no-cache-dir -e ".[monitor]"

RUN mkdir -p data logs certs

ENV PYTHONUNBUFFERED=1

CMD ["python3", "-m", "bot.main"]
