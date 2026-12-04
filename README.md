# PREVENCIONISTAS S.A.S

Aplicación web para inspecciones de SST, identificación de peligros, valoración de riesgos y seguimiento de medidas. Python y Flask ejecutan el flujo. La interfaz usa HTML, JavaScript, CSS y Bootstrap 5, incluido en el proyecto.

## Mapa del código

| Archivo | Responsabilidad |
|---|---|
| `app.py` | Crea la aplicación Flask, configura la base de datos, autentica usuarios y publica las rutas de la API. |
| `catalog.py` | Define clasificaciones y plantillas SST, preguntas y reglas de la guía, y respuestas del asistente local. |
| `ipvr.py` | Valida registros, calcula niveles IPVR, prepara fotos y genera los libros Excel. |
| `vision.py` | Solicita borradores a Ollama o Gemini y valida sus hallazgos antes de entregarlos a la interfaz. |
| `templates/index.html` | Contiene la estructura HTML de inicio de sesión, navegación y área de trabajo. |
| `static/app.js` | Administra sesión, navegación, formularios, guía, catálogo y comunicación con la API. |
| `static/app.css` | Define estilos visuales, componentes y adaptación para móvil, tableta y escritorio. |
| `static/service-worker.js` | Precarga recursos de la interfaz y administra su caché para uso como PWA. |
| `tests/test_app.py` | Prueba reglas de valoración, permisos, API, fotos, proveedores y exportación. |
| `Dockerfile` / `vercel.json` | Describen empaquetado con Docker y entrada del despliegue en Vercel. |

## Qué hace la aplicación

| Módulo | Función |
|---|---|
| **Panel de control** | Indicadores, peligros por nivel de riesgo y por tipo, inspecciones recientes. |
| **Evaluación guiada** | Completa un borrador editable a partir de hasta dos fotos con IA local. Incluye una guía por reglas y un catálogo. |
| **Nueva inspección** | Datos generales, peligros manuales o del catálogo general y valoración de campo con **cálculo en vivo** de NP, NR, nivel y aceptabilidad sugerida. |
| **Hallazgos por revisar / Matriz IPVR** | Filtros por área, tipo de peligro y estado. Exportación a Excel con niveles coloreados y hoja de método. |
| **Plan de intervención** | Medidas, responsable, fecha, evidencia y reevaluación del riesgo. |
| **Catálogo de peligros** | Los 7 tipos de peligro de la GTC 45, subtipos, peligros frecuentes, controles y escalas ND, NE, NC y NR. Las preguntas y reglas de la guía se mantienen en el catálogo local del servidor. |

Tipos de peligro (GTC 45, Anexo A): Biológico, Físico, Químico, Psicosocial, Biomecánico, Condiciones de seguridad y Fenómenos naturales.

## Iniciar en Windows con VS Code

1. Extrae el ZIP y abre la carpeta **Prevencionistas**.
2. En una terminal PowerShell, instala las dependencias y crea el primer usuario:

   ```powershell
   py -m pip install -r requirements.txt
   py -m flask --app app crear-admin
   ```

3. Inicia el servidor local:

   ```powershell
   py app.py
   ```

4. Abre `http://127.0.0.1:5000` e inicia sesión. Desde **Usuarios** puedes crear cuentas de Inspector y Revisor SST. El asistente local y las preguntas de la guía no requieren clave ni llamadas a servicios externos; el navegador sí debe poder conectarse al servidor de la aplicación. Para el análisis visual puedes usar Ollama en el equipo que ejecuta Flask o configurar Gemini.

La base SQLite local se crea en `instance/prevencionistas.sqlite3`. Las fotos de inspección y de intervención se guardan como adjuntos privados asociados a su inspección, sujetos a los mismos permisos que el registro. Copia ese archivo con el servidor detenido para respaldar datos y fotos.

## Usar Gemini en lugar de Ollama

Con el servidor detenido, abre PowerShell en la carpeta de `app.py` y ejecuta:

```powershell
$clave = Read-Host "Clave de Gemini" -AsSecureString
$env:GEMINI_API_KEY = ([System.Net.NetworkCredential]::new("", $clave)).Password.Trim()
py app.py
```

El modelo predeterminado es `gemini-3.5-flash-lite`. Al pulsar **Analizar foto y llenar borrador**, el navegador pide autorización para enviar las fotos a Gemini. El servidor usa la clave y conserva el borrador en la app al guardar la inspección. El uso de Gemini está sujeto a la cuota del proyecto. Configura `GEMINI_API_KEY` en el panel privado del hosting si publicas la app. Si inicias Flask sin esa variable, la misma función usa Ollama.

## Activar el análisis de fotos en Windows

1. Instala y abre [Ollama para Windows](https://ollama.com/download/windows).
2. Desde PowerShell, descarga el modelo visual una vez. La descarga requiere Internet:

   ```powershell
   ollama pull qwen2.5vl:3b
   ollama list
   ```

3. Deja Ollama abierto y arranca Flask con `py app.py`. En **Crear inspección desde una foto**, carga una imagen y presiona **Analizar foto y llenar borrador**.
4. Revisa la tarea, los hallazgos, la foto que sustenta cada sugerencia y lo que queda por verificar. Completa el área y confirma la actividad antes de guardar.

Flask consulta Ollama en `127.0.0.1:11434`. Puedes elegir otro modelo visual local con `$env:OLLAMA_MODEL = "nombre:etiqueta"` antes de arrancar Flask. La guía sigue disponible si Ollama o el modelo faltan. Las fotos se guardan al guardar la inspección y el chat de la guía utiliza las respuestas y el catálogo.

Si actualizas una instalación previa, respalda `instance/prevencionistas.sqlite3` con el servidor detenido y conserva ese archivo al copiar los cambios. El ZIP de entrega viene sin base preexistente. Para una instalación nueva, usa el comando `crear-admin` indicado arriba.

## Publicar para abrirlo desde el celular

### Desplegar en Vercel con Gemini

Vercel puede ejecutar Flask, pero Ollama no funcionará en sus funciones serverless. Para activar el análisis de fotos público, usa Gemini y una base PostgreSQL persistente.

1. Crea un proyecto PostgreSQL administrado y copia su URL.
2. Obtén una clave de Gemini en Google AI Studio. No la guardes en el repositorio.
3. Importa el repositorio en Vercel y configura estas variables de entorno:

| Variable | Valor |
|---|---|
| `DATABASE_URL` | URL PostgreSQL de producción. |
| `GEMINI_API_KEY` | Clave privada de Gemini. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` (opcional). |
| `SECRET_KEY` | Secreto aleatorio largo y estable. |
| `SESSION_SECURE` | `1` para HTTPS. |

4. Desplega el proyecto. Vercel usa `vercel.json` y `app.py` como punto de entrada.
5. Crea el administrador ejecutando `python -m flask --app app crear-admin` con acceso a la base configurada.

Ollama queda disponible únicamente para pruebas locales. En Vercel no habrá una dirección `127.0.0.1:11434`, por lo que la aplicación usará Gemini cuando tenga una clave válida.

Usa un proveedor compatible con Python o Docker y PostgreSQL. El repositorio debe contener esta carpeta como raíz o señalarla como contexto de build. El Dockerfile instala dependencias y sirve la aplicación con Gunicorn en `PORT`. Para un servicio sin Docker el comando de arranque en Linux es `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 210 app:app`.

Configura las variables del servicio en su panel privado:

| Variable | Uso |
|---|---|
| `DATABASE_URL` | URL de PostgreSQL de producción. Conserva datos entre despliegues. |
| `SECRET_KEY` | Secreto aleatorio largo y estable, generado con `python -c "import secrets; print(secrets.token_hex(32))"`. |
| `SESSION_SECURE` | Valor `1` para HTTPS. |

Ejecuta `python -m flask --app app crear-admin` desde la consola del servicio con acceso a la misma base de producción. Abre el dominio HTTPS desde el celular. La opción **Tomar foto** usa el selector de cámara del dispositivo. El comportamiento del selector depende del navegador. También puedes cargar fotos desde la galería. La ruta `/salud` responde a la comprobación básica de disponibilidad.

El asistente local y la guía por respuestas no requieren servicios externos. Para usar la IA desde un celular, Ollama y el modelo deben quedar en el servidor de Flask, accesibles en su misma red de loopback. En Docker, el contenedor requiere compartir esa red. Si el hosting no permite ejecutar el modelo, la guía sigue disponible. En un teléfono, el navegador debe poder conectarse al servidor donde esté alojada; HTTPS es necesario para el acceso a la cámara en muchos navegadores.

## Instalar como aplicación móvil

La aplicación incluye soporte PWA. Publícala mediante HTTPS y abre el dominio desde Chrome o Edge en Android, o desde Safari en iPhone.

- Android: abre el menú del navegador y selecciona **Instalar aplicación** o **Agregar a pantalla principal**.
- iPhone/iPad: abre Safari, pulsa **Compartir** y selecciona **Agregar a pantalla de inicio**.

Desde el portal también aparece el botón **Instalar aplicación** cuando el navegador admite la instalación automática. `http://127.0.0.1:5000` puede instalarse como PWA local solo con fines de prueba; en producción debe utilizar HTTPS.

## Recorrido de sustentación

1. Abre **Crear inspección desde una foto** y toma o carga hasta dos fotos JPEG, PNG o WEBP.
2. Presiona **Analizar foto y llenar borrador**. Si el modelo no está disponible, completa la inspección con **Continuar con guía**.
3. Revisa las tarjetas: las sugerencias visuales indican foto e indicio observado; las de la guía muestran las respuestas que las activaron. Edita, descarta o agrega hallazgos del catálogo o manualmente.
4. Guarda la inspección. Los hallazgos quedan **Pendiente de revisión**; el informe, sus fundamentos y las fotos quedan asociados al registro y fuera de la caché del service worker.
5. Un Revisor SST autorizado confirma ND, NE, NC y aceptabilidad. El sistema conserva el cálculo existente de NP y NR. Abre **Matriz IPVR** y descarga Excel; desde **Plan de intervención** registra medidas, responsables, fechas y evidencia.

## Pruebas

```powershell
py -m unittest discover -s tests -v
```

Cubren la puntuación GTC 45, reglas guiadas, respuestas del asistente local sin red ni clave, respuestas de Ollama simuladas, precarga sin contexto, validación de referencias a fotos, guardado y exportación de los informes y conversaciones, permisos de evidencia, revisión por rol, CSRF e inspecciones antiguas.

## Permisos y alcance

El inspector edita sus inspecciones pendientes. El Revisor SST puede validar y gestionar medidas. El administrador también puede crear cuentas. Las fotos de inspección y del plan se guardan en la base y su consulta requiere permisos sobre la inspección. Esta entrega corresponde a una organización con varias sedes. Los revisores y administradores tienen acceso a todas las sedes dentro de esa organización. Los registros existentes se conservan; los campos nuevos de respuestas y evidencia son opcionales para inspecciones anteriores.

Las sugerencias visuales y de la guía son hipótesis, no una evaluación definitiva de seguridad ni una valoración de riesgo. No estiman alturas, voltajes, concentraciones, niveles de exposición ni cumplimiento. La persona responsable verifica las condiciones y determina los controles aplicables. Para uso institucional, la organización define acceso, retención de evidencias y reglas de tratamiento de datos.

## Referencias

- [Decreto 1072 de 2015, SG-SST](https://www.cancilleria.gov.co/sites/default/files/Normograma/docs/decreto_1072_2015_pr009.htm)
- [Resolución 0312 de 2019, estándares mínimos](https://normograma.mincultura.gov.co/compilacion/docs/resolucion_mtra_0312_2019.htm)
- [Resolución 4272 de 2021, trabajo en alturas](https://cancilleria.gov.co/sites/default/files/Normograma/docs/resolucion_mtra_4272_2021.htm)
- [GTC 45:2012, copia de consulta](https://www.contaduria.gov.co/documents/115223/1516030/GTC%2B45%2BDE%2B2012.pdf/a327e06c-2bbc-954a-ba69-7dbe10a17880?download=true)
- [SIC, fotografías como datos personales](https://sedeelectronica.sic.gov.co/noticias/sic-expide-guia-para-el-correcto-tratamiento-de-las-fotografias-como-datos-personales)
