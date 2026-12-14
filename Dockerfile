# Runs the API and the built React UI in one container.
# Works on Render, Railway, Fly.io, Hugging Face Spaces (Docker) and Google Cloud Run.
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8000

COPY requirements.txt pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -r requirements.txt

COPY frontend/dist ./frontend/dist
COPY samples ./samples

EXPOSE 8000
CMD ["python", "-m", "scout.server"]
