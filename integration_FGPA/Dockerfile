FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# ffmpeg — снимки с камеры стенда (CAMERA_INPUT)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .

# Quartus в образ не кладём: каталог с ним монтируется с хоста (см. docker-compose.yaml).
# Работаем от root: так проще получить доступ к USB-устройству программатора и камере.
CMD ["python", "-u", "main.py"]
