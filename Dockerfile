FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.6 /uv /bin/uv

WORKDIR /app

COPY pyproject.toml uv.lock .
RUN uv sync --locked --no-dev --no-cache
ENV PATH="/app/.venv/bin:$PATH"

COPY main.py utils.py database.py .

USER 10001:10001
EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
