# Twiggy Genie backend: Commerce API + MCP server (/mcp) + Genie agent.
# Build from the project root so the dataset is included:
#   az acr build -r <registry> -t twiggy-backend:v1 -f backend/Dockerfile .
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/ backend/
COPY twiggy_genie_v1/ twiggy_genie_v1/

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

WORKDIR /app/backend
EXPOSE 8000
# One worker: the order simulator, event bus and MCP sessions live in process memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
