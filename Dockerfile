FROM python:3.11-slim

WORKDIR /app

# System deps for reportlab (font handling) - safe for slim images.
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT=5000
EXPOSE 5000

# Run via gunicorn for production-like startup.
CMD ["gunicorn", "-b", "0.0.0.0:5000", "app:app"]

