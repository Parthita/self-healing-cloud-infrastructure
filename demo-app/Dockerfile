FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "fastapi>=0.115,<1" "uvicorn[standard]>=0.30,<1" "prometheus-client>=0.21,<1" \
 && useradd --no-create-home --uid 10001 --shell /usr/sbin/nologin app
COPY --chown=10001:10001 app.py .
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
