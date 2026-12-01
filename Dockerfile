FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh \
    && deno --version \
    && ffmpeg -version | head -n 1

WORKDIR /srv/mira

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY app/ ./app/

RUN useradd --create-home --uid 1000 mira \
    && mkdir -p /data \
    && chown mira:mira /data

USER mira
VOLUME ["/data"]

CMD ["python", "-m", "app.main"]
