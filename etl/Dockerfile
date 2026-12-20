FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/etl
WORKDIR /app
COPY etl/requirements.txt /app/etl/requirements.txt
RUN pip install --no-cache-dir -r /app/etl/requirements.txt
COPY database /app/database
COPY etl /app/etl
CMD ["python", "-m", "gh_etl", "schedule"]
