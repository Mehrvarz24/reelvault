FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY reelvault ./reelvault
RUN --mount=type=secret,id=pip_ca,target=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir ".[s3]"
ENV REELVAULT_DATA_DIR=/data
VOLUME /data
EXPOSE 8080
CMD ["reelvault"]
