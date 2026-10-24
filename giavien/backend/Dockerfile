FROM python:3.10-slim-bookworm AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    VIRTUAL_ENV=/opt/venv

RUN apt-get update \
    && apt-get install --yes --no-install-recommends build-essential gcc g++ libpq-dev \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv "$VIRTUAL_ENV"
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --upgrade pip setuptools wheel \
    && pip install --requirement /tmp/requirements.txt


FROM python:3.10-slim-bookworm AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install --yes --no-install-recommends \
        gosu \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
        libmagic1 \
        libpq5 \
        libreoffice-writer libreoffice-calc libreoffice-impress \
        fontconfig fonts-dejavu-core fonts-liberation2 fonts-noto-core \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 kpi \
    && useradd --uid 10001 --gid kpi --create-home --shell /usr/sbin/nologin kpi

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

COPY --chown=kpi:kpi backend/ /app/
COPY backend/fonts/ /usr/local/share/fonts/chat-office/
COPY --chown=kpi:kpi ["chuẩn DS chấm công P.GV.xlsx", "/app/import-data/personnel.xlsx"]
COPY --chown=kpi:kpi ["DM công việc gửi kèm QĐ 15.6.xlsx", "/app/import-data/work-catalog.xlsx"]
COPY --chown=kpi:kpi ["Bản đánh giá cá nhân -  Đ.c Tùng Trp KT.docx", "/app/import-data/nguyen-huu-tung-kpi.docx"]
COPY --chown=kpi:kpi ["qd_ban_hanh_tieu_chi_335_2026020260615104129128_Signed.pdf", "/app/import-data/decision283.pdf"]
COPY --chmod=755 backend/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN mkdir -p /app/storage/uploads /app/storage/kuzu_db /app/storage/imports \
    && fc-cache -f \
    && chown -R kpi:kpi /app/storage /app/import-data

EXPOSE 8018

HEALTHCHECK --interval=15s --timeout=5s --start-period=45s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8018/health', timeout=3)" || exit 1

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8018", "--workers", "1", "--ws-max-size", "16384", "--proxy-headers", "--forwarded-allow-ips=*"]
