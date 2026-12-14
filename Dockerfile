FROM python:3.12-slim
WORKDIR /app
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Seoul
COPY requirements.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 xvfb xauth \
    && pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && chmod -R a+rX /opt/playwright \
    && groupadd --gid 1000 clubreview \
    && useradd --uid 1000 --gid clubreview --create-home clubreview \
    && rm -rf /var/lib/apt/lists/*
COPY --chown=clubreview:clubreview . .
RUN mkdir -p private && chown clubreview:clubreview private
USER clubreview
ENV REMOTE_UI=1 CRAWL_HEADLESS=0
EXPOSE 8501
CMD ["sh", "-c", "exec python -m streamlit run app.py --server.address=0.0.0.0 --server.port=${PORT:-8501} --server.headless=true"]
