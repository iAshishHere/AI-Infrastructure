FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY app/server.py ./server.py

EXPOSE 8080
USER 10001:10001
CMD ["python", "server.py"]