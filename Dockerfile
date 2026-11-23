FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app
COPY server.py ./
COPY battlesnake ./battlesnake

RUN useradd --create-home --uid 10001 snake
USER snake
EXPOSE 8000

CMD ["python3", "server.py"]
