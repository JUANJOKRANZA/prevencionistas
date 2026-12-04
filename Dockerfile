FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home web
COPY --chown=web:web app.py ipvr.py catalog.py vision.py ./
COPY --chown=web:web templates ./templates
COPY --chown=web:web static ./static
RUN mkdir /app/instance && chown web:web /app/instance
USER web
ENV PORT=8000
EXPOSE 8000
CMD ["sh","-c","exec gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 210 app:app"]
