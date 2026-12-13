# Cloud build of the Finance app + Finance MCP connector.
# Build from the repository root:  fly deploy --config finance_cloud/fly.toml
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 \
    TZ=Pacific/Auckland \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    PIP_NO_CACHE_DIR=1
RUN pip install mcp==1.30.0 playwright==1.62.0 websocket-client==1.9.2 uvicorn==0.52.4 starlette==1.6.0 sse-starlette==3.4.11 pydantic==2.13.5 \
 && playwright install --with-deps --only-shell chromium \
 && apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# The same app files the Home Assistant add-on ships (the connector pins app.js by hash).
COPY financial/akahu-proxy.py financial/state_store.py financial/financial-plan-dashboard.html financial/app.js financial/calculations.js financial/migrations.js financial/sync.js financial/reference.html /finance-app/
COPY finance_connector/server/ /app/
COPY finance_cloud/cloud_auth.py /app/
COPY finance_cloud/import_data.py /usr/local/bin/import_data.py
COPY finance_cloud/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && rm -f /app/test_*.py
EXPOSE 8080
CMD ["/entrypoint.sh"]
