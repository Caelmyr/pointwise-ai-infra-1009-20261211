FROM python:3.11-slim
WORKDIR /app
COPY src src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
CMD ["python3", "-m", "beltstep", "--db", "/data/beltstep.sqlite3", "serve", "--host", "0.0.0.0", "--port", "8080"]
