FROM python:3.14-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system cashlume && mkdir /data && chown cashlume /data
USER cashlume
VOLUME /data
EXPOSE 8000
CMD ["gunicorn", "app:app", "--preload", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", "--access-logfile", "-", "--access-logformat", "%(h)s %(m)s %(s)s %(L)ss"]
