# Образ демо «Пункта» (docs/DEPLOY.md). Собирается из корня проекта: docker compose build в папке deploy.
# Что попадает в образ, перечислено в Dockerfile.dockerignore: ключей, наборов оценки и отчётов там нет.
FROM python:3.12.16-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base

# Веса поиска e5 (около 470 МБ) закреплённой ревизии: отдельный этап, качается вместе с пакетами.
# refs/main нужен, потому что сервер ищет модель в кэше без сети.
FROM base AS weights
ARG E5_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
ENV HF_HOME=/opt/huggingface
RUN --mount=type=cache,target=/root/.cache/pip pip install huggingface_hub==2.6.0
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-small', revision='$E5_REVISION', ignore_patterns=['onnx/*', 'openvino/*', 'pytorch_model.bin'])" \
 && mkdir -p $HF_HOME/hub/models--intfloat--multilingual-e5-small/refs \
 && printf %s "$E5_REVISION" > $HF_HOME/hub/models--intfloat--multilingual-e5-small/refs/main
RUN chmod -R a+rX $HF_HOME

FROM base

# Чтение .doc, .odt, .rtf и .pages. Прибавляет около 300 МБ, поэтому по умолчанию выключено.
ARG WITH_LIBREOFFICE=0
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng \
      fonts-dejavu-core libglib2.0-0 $([ "$WITH_LIBREOFFICE" = 1 ] && echo libreoffice-writer-nogui) \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /punkt
# Свежий pip докачивает оборванные файлы сам, а скачанное держит в кэше сборщика: медленная сеть не сорвёт сборку.
RUN pip install --no-cache-dir --timeout 60 pip==26.3.1
COPY requirements.lock requirements-v2.txt requirements-v2-e5.txt ./
RUN --mount=type=cache,target=/root/.cache/pip pip install --require-hashes -r requirements.lock
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements-v2.txt -r requirements-v2-e5.txt

COPY --from=weights /opt/huggingface /opt/huggingface
COPY . .
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin punkt \
 && install -d -o punkt -g punkt -m 700 /data
USER punkt

# PUNKT_V2_DEMO=1: без адреса и хэша пароля сервер не запустится, даже если образ запустили без compose.
ENV PUNKT_V2_DEMO=1 PUNKT_V2_HOST=0.0.0.0 PUNKT_V2_PORT=8790 PUNKT_V2_DATA_DIR=/data \
    HF_HOME=/opt/huggingface HF_HUB_OFFLINE=1 HOME=/tmp PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
VOLUME /data
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --start-interval=3s CMD ["python", "-c", "\
import os, urllib.request as r; from urllib.parse import urlsplit; e = os.environ; \
r.urlopen(r.Request('http://127.0.0.1:8790/', headers={'Host': urlsplit(e['PUNKT_V2_DEMO_URL']).netloc, \
'X-Punkt-Demo-Key': e['PUNKT_V2_DEMO_PASSWORD_HASH']}), timeout=8)"]
CMD ["python", "-m", "punkt_v2"]
