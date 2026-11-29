# Image of the Streamlit dashboard. Separate from the pipeline image: Kestra's task containers don't
# need Streamlit, and the dashboard doesn't need the ingestion code or the pipeline key.
#   docker compose --profile dashboard build dashboard
FROM python:3.13.11-slim-bookworm

WORKDIR /app/dashboard

COPY dashboard/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY dashboard/ ./

RUN useradd --create-home dashboard
USER dashboard

ENV PYTHONUNBUFFERED=1
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "app.py"]
