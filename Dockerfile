FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 finyups && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin finyups \
    && mkdir -p /app /data && chown 10001:10001 /data && chmod 770 /data
WORKDIR /app
COPY finyups.py research.py income.py portfolio.py forecast.py setup_finyups.py cloud_worker.py sources.json universe.json /app/
USER 10001:10001
ENV FINYUPS_DATABASE=/data/finyups.sqlite3
CMD ["python", "cloud_worker.py"]
