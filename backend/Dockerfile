FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    # L'environnement virtuel vit hors de /app : le code peut être monté en volume sans l'écraser.
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project

# Chromium pour lire les boutiques Shopify qui refusent les programmes (products/browser.py).
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
# libatomic1 : nécessaire au programme d'installation de Playwright lui-même.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

COPY . .

EXPOSE 8000
# Les flux de suivi en direct restent ouverts : ne pas attendre leur fin pour s'arrêter.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "5"]
