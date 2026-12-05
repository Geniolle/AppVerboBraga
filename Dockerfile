FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN python scripts/operations/download_face_models.py /app/ml_models
ENV ATTENDANCE_MODELS_DIR=/app/ml_models

EXPOSE 8000

CMD ["sh", "-c", "python init_db.py && uvicorn appgenesis.web_app:app --host 0.0.0.0 --port 8000"]
