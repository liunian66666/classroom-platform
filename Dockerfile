FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1
RUN pip install uv==0.12.3

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY runner ./runner
COPY scripts ./scripts

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
