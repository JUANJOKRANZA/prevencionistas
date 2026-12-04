"""Punto de entrada Flask para inspecciones, revisión SST y seguimiento."""
import base64
import hmac
import io
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file, session
from werkzeug.security import check_password_hash, generate_password_hash

import catalog
from ipvr import COLUMNS, clean, export, normalize, photo_data, score
import vision

ROOT = Path(__file__).resolve().parent
# Roles disponibles; solo Revisor SST y Administrador pueden validar hallazgos.
ROLES = ("Inspector", "Revisor SST", "Administrador")


def create_app(config=None):
    """Configura Flask, prepara la base de datos y registra la API del portal."""
    app = Flask(__name__, instance_relative_config=True)
    try:
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    local_secret = Path(app.instance_path) / ".secret_key"
    secret_key = os.getenv("SECRET_KEY")
    if not secret_key and not config:
        if local_secret.exists():
            secret_key = local_secret.read_text(encoding="utf-8").strip()
        if not secret_key:
            secret_key = secrets.token_hex(32)
            try:
                local_secret.write_text(secret_key, encoding="utf-8")
            except OSError:
                pass
    app.config.update(
        SECRET_KEY=secret_key or secrets.token_hex(32),
        DATABASE_URL=os.getenv("DATABASE_URL", ""),
        DATABASE=os.getenv("SQLITE_PATH", "/tmp/prevencionistas.sqlite3" if os.getenv("VERCEL") else str(Path(app.instance_path) / "prevencionistas.sqlite3")),
        GEMINI_API_KEY=os.getenv("GEMINI_API_KEY", "").strip(),
        GEMINI_MODEL=os.getenv("GEMINI_MODEL") or vision.GEMINI_MODEL,
        OLLAMA_MODEL=os.getenv("OLLAMA_MODEL") or vision.MODEL,
        MAX_CONTENT_LENGTH=30_000_000,
        SESSION_COOKIE_SECURE=os.getenv("SESSION_SECURE") == "1",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config:
        app.config.update(config)
    if app.config["SESSION_COOKIE_SECURE"] and not os.getenv("SECRET_KEY") and not config:
        raise RuntimeError("Configura SECRET_KEY antes de publicar.")
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def database():
        """Abre SQLite o PostgreSQL y entrega una función común para ejecutar consultas."""
        dsn = app.config["DATABASE_URL"]
        if dsn:
            import psycopg
            from psycopg.rows import dict_row
            conn = psycopg.connect(dsn.replace("postgres://", "postgresql://", 1), row_factory=dict_row)
        else:
            conn = sqlite3.connect(app.config["DATABASE"], timeout=12)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield lambda query, args=(): conn.execute(query.replace("?", "%s") if dsn else query, args)
        finally:
            conn.close()

    def timestamp():
        """Devuelve la hora UTC en formato ISO para registros y auditoría."""
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def id_new():
        """Genera identificadores aleatorios para inspecciones y adjuntos."""
        return secrets.token_hex(10)

    # Crea las tablas mínimas al iniciar, sin borrar datos existentes.
    with database() as query:
        for statement in (
            "CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, password TEXT NOT NULL, role TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS inspections (id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(name), updated TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS attachments (id TEXT PRIMARY KEY, inspection TEXT NOT NULL REFERENCES inspections(id), jpeg TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS audit (id TEXT PRIMARY KEY, inspection TEXT NOT NULL REFERENCES inspections(id), actor TEXT NOT NULL, event TEXT NOT NULL, moment TEXT NOT NULL)",
        ):
            query(statement)

    @app.cli.command("crear-admin")
    def create_admin():
        """Crea el primer administrador desde la terminal sin guardar la contraseña en texto plano."""
        import click
        username = click.prompt("Usuario").strip().lower()
        password = click.prompt("Contraseña", hide_input=True, confirmation_prompt=True)
        if not username or len(username) > 80 or len(password) < 12:
            raise click.ClickException("Usuario válido y contraseña de al menos 12 caracteres.")
        with database() as query:
            if query("SELECT name FROM users WHERE name=?", (username,)).fetchone():
                raise click.ClickException("Ese usuario ya existe.")
            query("INSERT INTO users VALUES (?,?,?)", (username, generate_password_hash(password), ROLES[2]))
        click.echo("Administrador creado.")

    def user():
        """Busca el usuario de la sesión y devuelve solo su nombre y rol."""
        if not session.get("username"):
            return None
        with database() as query:
            row = query("SELECT name, role FROM users WHERE name=?", (session["username"],)).fetchone()
            return dict(row) if row else None

    def authenticated():
        """Exige una sesión válida y devuelve el usuario autenticado."""
        actor = user()
        if not actor:
            abort(401)
        return actor

    def allowed(row, actor):
        """Limita a cada inspector a sus propios registros; otros roles pueden revisar todos."""
        return actor["role"] != ROLES[0] or row["owner"] == actor["name"]

    def public_case(row):
        """Convierte una fila de base de datos en un registro JSON utilizable por la interfaz."""
        result = dict(row)
        result["data"] = json.loads(result["data"])
        return result

    def scoped_cases(actor):
        """Carga inspecciones que el rol indicado tiene permiso para consultar."""
        with database() as query:
            rows = query("SELECT * FROM inspections ORDER BY updated DESC").fetchall()
            return [public_case(row) for row in rows if allowed(row, actor)]

    def payload():
        """Valida que la solicitud incluya un objeto JSON."""
        data = request.get_json()
        if not isinstance(data, dict):
            raise ValueError("Solicitud inválida.")
        return data

    @app.before_request
    def check_csrf():
        """Comprueba el token CSRF antes de procesar cualquier solicitud POST."""
        if request.method == "POST":
            token = session.get("csrf", "")
            if not token or not hmac.compare_digest(token, request.headers.get("X-CSRF-Token", "")):
                abort(403)

    @app.after_request
    def headers(response):
        """Añade cabeceras de seguridad y evita guardar respuestas privadas en caché."""
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(ValueError)
    def invalid(error):
        """Devuelve al cliente los errores de validación como respuestas HTTP 400."""
        return jsonify(error=str(error)), 400

    for status, message in {400: "Solicitud inválida.", 401: "Inicia sesión.",
                            403: "Acceso denegado.", 404: "Registro no disponible.",
                            413: "La carga supera el tamaño permitido."}.items():
        app.register_error_handler(status, lambda error, msg=message: (jsonify(error=msg), error.code))

    # Rutas de interfaz y sesión.
    @app.get("/")
    def index():
        """Entrega la página principal con un token CSRF para el formulario de acceso."""
        session.setdefault("csrf", secrets.token_urlsafe(32))
        return render_template("index.html", csrf=session["csrf"])

    @app.post("/api/login")
    def login():
        """Verifica las credenciales y crea una sesión nueva con un token CSRF."""
        values = payload()
        data = clean(values, ("username",), 80)
        password = values.get("password", "")
        if not isinstance(password, str) or len(password) > 500:
            abort(400)
        with database() as query:
            row = query("SELECT * FROM users WHERE name=?", (data["username"].lower(),)).fetchone()
        if not row or not check_password_hash(row["password"], password):
            return jsonify(error="Usuario o contraseña incorrectos."), 401
        token = secrets.token_urlsafe(32)
        session.clear()
        session.update(username=row["name"], csrf=token)
        return jsonify(csrf=token)

    @app.post("/api/logout")
    def logout():
        """Cierra la sesión eliminando sus datos del navegador."""
        session.clear()
        return jsonify(ok=True)

    # Datos iniciales y endpoints de lectura para la interfaz.
    @app.get("/api/config")
    def configuration():
        """Entrega el rol, columnas y catálogo que necesita la aplicación web."""
        return jsonify(user=user(), columns=COLUMNS, roles=ROLES, catalog=catalog.public(),
                       gemini=bool(app.config["GEMINI_API_KEY"]))

    @app.get("/api/cases")
    def cases():
        """Lista las inspecciones visibles para el usuario autenticado."""
        return jsonify(scoped_cases(authenticated()))

    # Evaluación local basada en respuestas y análisis de imágenes con el proveedor configurado.
    @app.post("/api/evaluate")
    def evaluate():
        """Aplica las reglas de la guía SST sin enviar datos a un proveedor externo."""
        authenticated()
        data = payload()
        return jsonify(catalog.evaluate_guide(
            data.get("activity_id"), data.get("answers", {}), data.get("task", "")))

    @app.post("/api/local-chat")
    def local_chat():
        """Responde preguntas usando la guía y el catálogo locales, sin analizar imágenes."""
        authenticated()
        data = payload()
        activity_id = data.get("activity_id")
        activity = next((item for item in catalog.GUIDE_ACTIVITIES if item["id"] == activity_id), None)
        if activity is None:
            raise ValueError("Selecciona una actividad válida.")
        task = data.get("task") or activity["default_task"]
        return jsonify(catalog.answer_local_chat(
            activity_id, data.get("answers", {}), data.get("question", ""), task
        ))

    @app.post("/api/analyze-image")
    def analyze_image():
        """Solicita un borrador visual y exige consentimiento cuando las fotos van a Gemini."""
        authenticated()
        data = payload()
        key = app.config["GEMINI_API_KEY"]
        if key and data.get("consent") is not True:
            raise ValueError("Confirma que autorizas enviar las fotos a Gemini.")
        activity_id = data.get("activity_id") or ""
        activity = next((item for item in catalog.GUIDE_ACTIVITIES if item["id"] == activity_id), None)
        if activity_id and activity is None:
            raise ValueError("Selecciona una actividad válida.")
        try:
            result = vision.analyze(
                data.get("photos"), activity["name"] if activity else "",
                data.get("task", ""), data.get("area", ""), app.config["OLLAMA_MODEL"],
                api_key=key, gemini_model=app.config["GEMINI_MODEL"]
            )
        except vision.ConfigurationError as error:
            return jsonify(error=str(error)), 503
        except vision.ProviderError as error:
            return jsonify(error=str(error)), 502
        return jsonify(result)

    # Persistencia de inspecciones, fotos y eventos de auditoría.
    @app.post("/api/save")
    def save():
        """Valida y guarda una inspección, conservando adjuntos e historial de revisión."""
        actor = authenticated()
        data = payload()
        if data.get("id") is not None and not isinstance(data["id"], str):
            abort(400)
        if not isinstance(data.get("rows"), list):
            raise ValueError("Agrega al menos un hallazgo.")
        ident = data.get("id") or id_new()
        with database() as query:
            existing = query("SELECT * FROM inspections WHERE id=?", (ident,)).fetchone()
            if data.get("id") and (not existing or not allowed(existing, actor)):
                abort(404)
            if actor["role"] == ROLES[0]:
                if any(isinstance(row, dict) and row.get("status") == "Validado en campo" for row in data.get("rows", [])):
                    abort(403)
                if existing and any(row.get("status") == "Validado en campo" for row in json.loads(existing["data"])["rows"]):
                    abort(403)
                data["reviewer"] = ""
            else:
                data["reviewer"] = actor["name"]
            case = normalize(data)
            previous = json.loads(existing["data"]) if existing else {}
            case["actions"] = previous.get("actions", [])
            if "vision_report" not in data:
                case["vision_report"] = previous.get("vision_report", "")
            if "vision_chat" not in data:
                case["vision_chat"] = previous.get("vision_chat", "")
            if "local_chat" not in data:
                case["local_chat"] = previous.get("local_chat", "")
            if "assistant_chat" not in data:
                case["assistant_chat"] = previous.get("assistant_chat") or "\n\n".join(filter(None, (
                    previous.get("vision_chat", ""), previous.get("local_chat", "")
                )))[-32000:]
            case["evidence_missing"] = bool(data.get("evidence_missing", previous.get("evidence_missing", False)))
            pending_notes = [
                f'{check["question"]}: {check["answer"]}'
                for check in case["pending_checks"] if check["question"]
            ]
            for hazard in case["rows"]:
                missing_notes = [note for note in pending_notes if note not in hazard["verify"]]
                if missing_notes:
                    hazard["verify"] = " ".join(filter(None, (
                        hazard["verify"], "Por verificar: " + "; ".join(missing_notes)
                    )))
            photos = data.get("photos")
            if photos is not None:
                if not isinstance(photos, list) or len(photos) > 2:
                    raise ValueError("Adjunta máximo dos fotos por inspección.")
                photos = [photo_data(photo) for photo in photos]
                for attachment_id in previous.get("photo_ids", []):
                    query("DELETE FROM attachments WHERE id=? AND inspection=?", (attachment_id, ident))
                case["photo_ids"] = []
            else:
                case["photo_ids"] = previous.get("photo_ids", [])
            now = timestamp()
            if existing:
                revision = data.get("revision")
                if type(revision) is not int or revision != existing["revision"]:
                    return jsonify(error="Hay cambios recientes. Vuelve a abrir la inspección."), 409
                updated = query("UPDATE inspections SET data=?,updated=?,revision=revision+1 WHERE id=? AND revision=?",
                                (json.dumps(case, ensure_ascii=False), now, ident, revision))
                if updated.rowcount != 1:
                    return jsonify(error="Hay cambios recientes. Vuelve a abrir la inspección."), 409
            else:
                query("INSERT INTO inspections VALUES (?,?,?,?,?)",
                      (ident, actor["name"], now, 1, json.dumps(case, ensure_ascii=False)))
            if photos is not None:
                for photo in photos:
                    attachment_id = id_new()
                    query("INSERT INTO attachments VALUES (?,?,?)",
                          (attachment_id, ident, photo.split(",", 1)[1]))
                    case["photo_ids"].append(attachment_id)
                query("UPDATE inspections SET data=? WHERE id=?",
                      (json.dumps(case, ensure_ascii=False), ident))
            query("INSERT INTO audit VALUES (?,?,?,?,?)", (id_new(), ident, actor["name"], "Inspección guardada", now))
        return jsonify(id=ident)

    @app.post("/api/action")
    def action():
        """Crea o actualiza una medida de intervención y su evidencia de implementación."""
        actor = authenticated()
        if actor["role"] == ROLES[0]:
            abort(403)
        data = payload()
        fields = clean(data, ("hazard", "measure", "responsible", "due", "state", "evidence", "recheck", "new_nd", "new_ne", "new_nc"), 1500)
        if not all(fields[key] for key in ("hazard", "measure", "responsible", "due")):
            raise ValueError("Completa peligro, medida, responsable y fecha.")
        try:
            date.fromisoformat(fields["due"])
        except ValueError as exc:
            raise ValueError("Selecciona una fecha objetivo válida.") from exc
        attachment = photo_data(data["attachment"]) if data.get("attachment") else None
        if fields["state"] not in ("Pendiente", "En ejecución", "Completada"):
            raise ValueError("Estado de medida inválido.")
        if fields["state"] == "Completada" and not (fields["evidence"] or attachment or data.get("action_id")):
            raise ValueError("Describe o referencia la evidencia de implementación.")
        fields["new_risk"] = ""
        if fields["new_nd"] == "Bajo":
            fields["new_risk"] = "Nivel IV · ND bajo"
        elif any(fields[key] for key in ("new_nd", "new_ne", "new_nc")):
            residual = score(fields["new_nd"], fields["new_ne"], fields["new_nc"])
            if not residual:
                raise ValueError("Completa ND, NE y NC para la reevaluación.")
            fields["new_risk"] = f'NR {residual["nr"]} · Nivel {residual["level"]}'
        if fields["new_risk"] and fields["state"] != "Completada":
            raise ValueError("Confirma la implementación para registrar una valoración posterior.")
        with database() as query:
            row = query("SELECT * FROM inspections WHERE id=?", (data.get("id"),)).fetchone()
            if not row:
                abort(404)
            case = json.loads(row["data"])
            linked = [hazard for hazard in case["rows"] if hazard["hazard"] == fields["hazard"]]
            if not linked:
                raise ValueError("Selecciona un peligro de esta inspección.")
            baseline = linked[0]
            fields["initial_risk"] = (f'Nivel {baseline["level"]}' +
                                      (f' · NR {baseline["nr"]}' if baseline["nr"] != "" else "")
                                      if baseline["level"] else "Pendiente de valoración")
            actions = case.setdefault("actions", [])
            if data.get("action_id"):
                previous = next((item for item in actions if item["id"] == data["action_id"]), None)
                if previous is None:
                    abort(404)
                if previous["hazard"] == fields["hazard"]:
                    fields["initial_risk"] = previous.get("initial_risk", fields["initial_risk"])
                previous.update(fields)
            else:
                previous = {"id": id_new(), **fields}
                actions.append(previous)
            if attachment:
                attachment_id = previous.get("attachment_id") or id_new()
                query("INSERT INTO attachments VALUES (?,?,?) ON CONFLICT (id) DO UPDATE SET jpeg=excluded.jpeg",
                      (attachment_id, row["id"], attachment.split(",", 1)[1]))
                previous["attachment_id"] = attachment_id
            if fields["state"] == "Completada" and not (fields["evidence"] or previous.get("attachment_id")):
                raise ValueError("Agrega evidencia de implementación.")
            now = timestamp()
            if query("UPDATE inspections SET data=?,updated=?,revision=revision+1 WHERE id=? AND revision=?",
                     (json.dumps(case, ensure_ascii=False), now, row["id"], row["revision"])).rowcount != 1:
                abort(409, description="La inspección cambió. Actualiza y vuelve a intentarlo.")
            query("INSERT INTO audit VALUES (?,?,?,?,?)", (id_new(), row["id"], actor["name"], "Medida actualizada", now))
        return jsonify(ok=True)

    @app.get("/evidencia/<ident>")
    def evidence(ident):
        """Entrega una foto solo si el usuario puede acceder a la inspección asociada."""
        actor = authenticated()
        with database() as query:
            row = query("SELECT a.jpeg,i.owner FROM attachments a JOIN inspections i ON i.id=a.inspection WHERE a.id=?",
                        (ident,)).fetchone()
            if not row or not allowed(row, actor):
                abort(404)
        return send_file(io.BytesIO(base64.b64decode(row["jpeg"])), mimetype="image/jpeg")

    @app.errorhandler(409)
    def conflict(error):
        """Explica los conflictos de edición simultánea con una respuesta JSON."""
        return jsonify(error=error.description), 409

    @app.get("/api/audit/<ident>")
    def audit(ident):
        """Devuelve los eventos de auditoría de una inspección autorizada."""
        actor = authenticated()
        with database() as query:
            row = query("SELECT * FROM inspections WHERE id=?", (ident,)).fetchone()
            if not row or not allowed(row, actor):
                abort(404)
            return jsonify([dict(item) for item in query(
                "SELECT actor,event,moment FROM audit WHERE inspection=? ORDER BY moment DESC", (ident,)).fetchall()])

    # Administración y exportación de datos.
    @app.post("/api/users")
    def create_user():
        """Permite solo a administradores crear usuarios y guarda el hash de su contraseña."""
        if authenticated()["role"] != ROLES[2]:
            abort(403)
        values = payload()
        data = clean(values, ("username", "role"), 500)
        password = values.get("password", "")
        if not isinstance(password, str) or len(password) > 500:
            abort(400)
        name = data["username"].lower()
        if not name or len(name) > 80 or len(password) < 12 or data["role"] not in ROLES:
            raise ValueError("Indica usuario, rol y contraseña de al menos 12 caracteres.")
        with database() as query:
            result = query("INSERT INTO users VALUES (?,?,?) ON CONFLICT (name) DO NOTHING",
                           (name, generate_password_hash(password), data["role"]))
            if result.rowcount != 1:
                raise ValueError("Ese usuario ya existe.")
        return jsonify(ok=True)

    @app.get("/exportar")
    def spreadsheet():
        """Exporta a Excel las inspecciones permitidas y aplica filtros opcionales."""
        items = scoped_cases(authenticated())
        area = request.args.get("area", "").strip().casefold()
        status = request.args.get("status", "").strip()
        if area:
            items = [i for i in items if area in i["data"]["area"].casefold()]
        if status:
            for item in items:
                item["data"]["rows"] = [row for row in item["data"]["rows"] if row["status"] == status]
        return send_file(io.BytesIO(export(items)), as_attachment=True, download_name="Matriz_IPVR.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    @app.get("/salud")
    def health():
        """Expone una respuesta breve para comprobar que el servidor está activo."""
        return jsonify(ok=True)

    return app


app = create_app()

if __name__ == "__main__":
    app.run()
