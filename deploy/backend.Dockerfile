FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --disable-pip-version-check --retries 5 -r requirements.txt
COPY backend backend
COPY assets/manifest.json assets/
COPY assets/characters/styles.json assets/characters/
COPY scenes/breeze_bay.json scenes/
USER 65534
CMD ["python","-m","uvicorn","backend.api:app","--host","0.0.0.0","--port","8000"]
