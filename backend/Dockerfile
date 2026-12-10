FROM python:3.12-slim
WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY backend/pyproject.toml .
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn[standard]>=0.30" "pydantic>=2.7" "sqlalchemy>=2.0" \
    "alembic>=1.13" "psycopg[binary]>=3.2" "osmnx>=2.0" "networkx>=3.3" "numpy>=1.26" "shapely>=2.0" \
    "scipy>=1.11" \
    "geoalchemy2>=0.15" "ortools>=9.10" "pyyaml>=6" pytest hypothesis httpx
COPY backend/ .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
