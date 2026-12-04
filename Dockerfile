# Imagen base de Python y carpeta desde la que se ejecuta el servicio.
FROM python:3.12-slim
WORKDIR /app

# Instala dependencias y crea un usuario sin privilegios para ejecutar Flask.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home web

# Copia únicamente la aplicación y sus recursos estáticos y plantillas.
COPY --chown=web:web app.py ipvr.py catalog.py vision.py ./
COPY --chown=web:web templates ./templates
COPY --chown=web:web static ./static

# Prepara el directorio de datos escribible y publica Gunicorn en el puerto del proveedor.
RUN mkdir /app/instance && chown web:web /app/instance
USER web
ENV PORT=8000
EXPOSE 8000
CMD ["sh","-c","exec gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 210 app:app"]
