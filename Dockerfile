FROM python:3.13-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

ENV TZ=Europe/Istanbul \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BESIN_DB_PATH=/veri/besin_sinerji.db

WORKDIR /uygulama
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt
COPY besin_sinerji besin_sinerji
COPY data/seed data/seed

RUN useradd --uid 1000 --create-home besin && mkdir /veri && chown besin /veri
USER besin
VOLUME /veri
EXPOSE 8000
CMD ["python", "-m", "besin_sinerji.api", "--public"]
