FROM python:3.12-slim
WORKDIR /probe
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY probe.py .
USER 65534
EXPOSE 9101
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9101/metrics', timeout=2)"]
CMD ["python", "-u", "probe.py"]
