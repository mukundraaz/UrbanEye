FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    YOLO_CONFIG_DIR=/app/ai_module/.ultralytics

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc g++ libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.txt
COPY ai_module/requirements.txt ai_module/requirements.txt
RUN pip install --upgrade pip \
    && pip install -r backend/requirements.txt -r ai_module/requirements.txt

COPY backend ./backend
COPY ai_module ./ai_module

RUN mkdir -p uploads/videos uploads/frames uploads/gps reports ai_module/.ultralytics

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
