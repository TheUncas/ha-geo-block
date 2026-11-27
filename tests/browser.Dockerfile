FROM mcr.microsoft.com/playwright/python:v1.57.0-noble
RUN apt-get update && apt-get install -y --no-install-recommends libnss3-tools && pip install --no-cache-dir playwright==1.57.0
