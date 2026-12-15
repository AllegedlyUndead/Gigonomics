FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=8080

RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ocr.py ./
COPY templates ./templates
COPY static ./static

VOLUME ["/data"]
EXPOSE 8080

CMD ["sh", "-c", "waitress-serve --host=0.0.0.0 --port=${PORT} app:app"]
