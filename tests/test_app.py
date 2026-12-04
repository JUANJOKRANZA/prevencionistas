"""Pruebas de integración para reglas SST, proveedores visuales y rutas Flask."""
import base64
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image
from werkzeug.security import generate_password_hash

import catalog
import ipvr
import vision
from app import create_app


def sample_photo():
    """Genera una imagen JPEG pequeña para probar validaciones y flujos de fotos."""
    buffer = io.BytesIO()
    Image.new("RGB", (320, 240), (120, 140, 160)).save(buffer, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


class Base(unittest.TestCase):
    """Prepara una base SQLite temporal, cuentas de prueba y utilidades HTTP."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app({"DATABASE": str(Path(self.tmp.name) / "t.sqlite3"), "TESTING": True,
                               "SECRET_KEY": "test", "GEMINI_API_KEY": ""})
        db = sqlite3.connect(self.app.config["DATABASE"])
        for name, role in (("admin", "Administrador"), ("insp", "Inspector"),
                           ("other", "Inspector"), ("rev", "Revisor SST")):
            db.execute("INSERT INTO users VALUES (?,?,?)", (name, generate_password_hash("clave-segura-123"), role))
        db.commit(); db.close()

    def tearDown(self):
        self.tmp.cleanup()

    def login(self, name):
        """Inicia sesión en el cliente de prueba y guarda su token CSRF."""
        client = self.app.test_client()
        client.get("/")
        with client.session_transaction() as s:
            token = s["csrf"]
        res = client.post("/api/login", json={"username": name, "password": "clave-segura-123"},
                          headers={"X-CSRF-Token": token})
        self.assertEqual(res.status_code, 200)
        client.token = res.get_json()["csrf"]
        return client

    def post(self, client, path, data):
        """Envía un JSON POST con el token CSRF esperado por la aplicación."""
        return client.post(path, json=data, headers={"X-CSRF-Token": client.token})


class Scoring(unittest.TestCase):
    """Comprueba cálculos IPVR, clasificación y análisis visual/local."""

    def test_gtc45_levels(self):
        self.assertEqual(ipvr.score("6", "3", "25"), {"np": 18, "nr": 450, "prob": "Alto", "level": "II"})
        self.assertEqual(ipvr.score("10", "4", "100")["level"], "I")
        self.assertEqual(ipvr.score("2", "1", "10")["level"], "IV")
        self.assertEqual(ipvr.score("2", "2", "25")["level"], "III")
        self.assertEqual(ipvr.score("Bajo", "3", "25"), {})

    def test_category_canonical(self):
        self.assertEqual(ipvr.canonical_category("físico"), "Físico")
        self.assertEqual(ipvr.canonical_category("Biomecánicos"), "Biomecánico")
        self.assertEqual(ipvr.canonical_category("inventada"), "")

    def test_local_vision_validates_photo_references(self):
        model_output = {
            "summary": "Se observa una escalera sobre una superficie irregular.",
            "findings": [{
                "photo_numbers": [1], "category": "Condiciones de seguridad",
                "subcategory": "Trabajo en alturas", "hazard": "Caída a distinto nivel",
                "visual_evidence": "La escalera se apoya junto a un borde irregular.",
                "possible_effects": "Lesiones por caída.", "verify": "Verificar estabilidad en campo.",
                "controls": {"engineering": "Usar una plataforma estable."}
            }]
        }
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "message": {"content": json.dumps(model_output, ensure_ascii=False)}
        }).encode()
        with mock.patch("vision.urllib.request.urlopen", return_value=response) as urlopen:
            result = vision.analyze([sample_photo()], "Escaleras", "Acceso", "Bodega")
        request = urlopen.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, vision.ENDPOINT)
        self.assertIsNone(request.get_header("X-goog-api-key"))
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["model"], vision.MODEL)
        self.assertEqual(len(payload["messages"][1]["images"]), 1)
        self.assertEqual(result["rows"][0]["evidence"],
                         "Foto(s) 1: La escalera se apoya junto a un borde irregular.")
        self.assertEqual(result["rows"][0]["status"], "Pendiente de revisión")
        self.assertNotIn("nd", result["rows"][0])

        model_output["findings"].append({
            **model_output["findings"][0], "photo_numbers": [2],
            "visual_evidence": "La segunda foto muestra el mismo apoyo irregular."
        })
        grouped = vision._parse_findings(json.dumps(model_output), 2, "Escaleras", "Acceso")
        self.assertEqual(len(grouped["rows"]), 1)
        self.assertEqual(grouped["rows"][0]["photo_refs"], [1, 2])
        self.assertIn("Foto(s) 2:", grouped["rows"][0]["evidence"])

        model_output["findings"][0]["photo_numbers"] = [3]
        with self.assertRaises(vision.ProviderError):
            vision._parse_findings(json.dumps(model_output), 1, "Escaleras", "Acceso")

    def test_local_chat_answers_from_guide_rules_without_photo_analysis(self):
        response = catalog.answer_local_chat(
            "escaleras_superficies_elevadas",
            {"access_type": "Escalera portátil", "support_surface": "Irregular o inestable"},
            "¿Qué controles recomienda?",
            "Cambio de luminaria",
        )
        self.assertIn("Caída de personas a distinto nivel", response["reply"])
        self.assertIn("plataforma estable", response["reply"])
        self.assertEqual(len(response["rows"]), 1)

        no_rule = catalog.answer_local_chat(
            "escaleras_superficies_elevadas", {}, "¿Qué peligros puede haber?"
        )
        self.assertIn("no demuestra que la actividad sea segura", no_rule["reply"])
        self.assertIn("Escalera portátil", no_rule["reply"])

        photo_question = catalog.answer_local_chat(
            "escaleras_superficies_elevadas", {}, "¿Qué ves en la foto?"
        )
        self.assertIn("no puede ver ni interpretar fotos", photo_question["reply"])


class Api(Base):
    """Verifica autenticación, permisos, persistencia, análisis y exportación de la API."""

    def test_config_has_catalog(self):
        client = self.login("insp")
        config = client.get("/api/config").get_json()
        self.assertEqual(len(config["catalog"]["categories"]), 7)
        self.assertTrue(config["catalog"]["templates"])
        self.assertIn("guide", config["catalog"])
        self.assertNotIn("vision", config)
        for t in config["catalog"]["templates"]:
            self.assertIn(t["category"], ipvr.CATEGORY_NAMES)

    def test_ladder_irregular_support_suggests_fall_with_foundation(self):
        client = self.login("insp")
        res = self.post(client, "/api/evaluate", {
            "activity_id": "escaleras_superficies_elevadas",
            "task": "Reemplazo de luminaria",
            "answers": {"access_type": "Escalera portátil", "support_surface": "Irregular o inestable"}
        })
        self.assertEqual(res.status_code, 200)
        row = res.get_json()["rows"][0]
        self.assertEqual(row["hazard"], "Caída de personas a distinto nivel")
        self.assertEqual(row["status"], "Pendiente de revisión")
        self.assertIn("superficie de apoyo", row["evidence"])
        self.assertEqual(row["origin"], "Sugerencia del catálogo local")

    def test_unverifiable_observation_is_pending_not_negative(self):
        client = self.login("insp")
        res = self.post(client, "/api/evaluate", {
            "activity_id": "escaleras_superficies_elevadas",
            "answers": {"visible_damage": "No se puede verificar"}
        })
        self.assertEqual(res.status_code, 200)
        result = res.get_json()
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["pending_checks"][0]["status"], "Por verificar")
        self.assertEqual(result["pending_checks"][0]["answer"], "No se puede verificar")
        self.assertEqual(result["message"], "No se generaron sugerencias con las respuestas registradas")

    def test_multiple_rules_for_same_hazard_are_grouped(self):
        client = self.login("insp")
        result = self.post(client, "/api/evaluate", {
            "activity_id": "escaleras_superficies_elevadas", "task": "Subir a plataforma",
            "answers": {"access_type": "Escalera portátil", "support_surface": "Irregular o inestable",
                        "visible_damage": "Sí"}
        }).get_json()
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(len(result["rows"][0]["rule_ids"]), 2)
        self.assertIn("daños o piezas sueltas", result["rows"][0]["evidence"])

    def test_local_evaluation_needs_no_api_key_or_network(self):
        client = self.login("insp")
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call")):
            response = self.post(client, "/api/evaluate", {
                "activity_id": "otra_actividad", "answers": {}
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["rows"], [])
        self.assertEqual(client.post("/api/analyze", json={}, headers={"X-CSRF-Token": client.token}).status_code, 404)

    def test_vision_offline_leaves_guide_available(self):
        client = self.login("insp")
        with mock.patch("vision.urllib.request.urlopen", side_effect=ConnectionRefusedError()):
            unavailable = self.post(client, "/api/analyze-image", {"photos": [sample_photo()]})
        self.assertEqual(unavailable.status_code, 503)
        self.assertIn("Ollama", unavailable.get_json()["error"])
        guide = self.post(client, "/api/evaluate", {"activity_id": "otra_actividad", "answers": {}})
        self.assertEqual(guide.status_code, 200)

    def test_local_chat_works_without_gemini_or_network(self):
        client = self.login("insp")
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call")):
            response = self.post(client, "/api/local-chat", {
                "activity_id": "escaleras_superficies_elevadas",
                "task": "Cambio de luminaria",
                "answers": {"access_type": "Escalera portátil", "support_surface": "Irregular o inestable"},
                "question": "¿Qué controles recomienda?"
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn("plataforma estable", response.get_json()["reply"])
        self.assertEqual(response.get_json()["rows"][0]["status"], "Pendiente de revisión")

    def test_gemini_requires_consent_and_uses_configured_model(self):
        self.app.config.update(GEMINI_API_KEY="dummy", GEMINI_MODEL="test-vision")
        client = self.login("insp")
        photo = {"photos": [sample_photo()]}
        with mock.patch("vision._call_gemini", return_value='{"summary":"Escena visible","findings":[]}') as provider:
            response = self.post(client, "/api/analyze-image", photo)
            self.assertEqual(response.status_code, 400)
            provider.assert_not_called()
            response = self.post(client, "/api/analyze-image", {**photo, "consent": True})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(provider.call_args.args[-2:], ("test-vision", "dummy"))
            instruction = provider.call_args.args[2]
            self.assertIn("evalúa el EPP pertinente a la tarea", instruction)
            self.assertIn("sin afirmar incumplimiento", instruction)
        self.assertNotIn("dummy", client.get("/api/config").get_data(as_text=True))

    def test_image_analysis_can_prefill_without_context(self):
        client = self.login("insp")
        report = {
            "summary": "Se observa una escalera.",
            "activity": "Escaleras y superficies elevadas",
            "task": "Acceso por escalera",
            "findings": [{
                "photo_numbers": [1], "category": "Condiciones de seguridad",
                "hazard": "Caída a distinto nivel", "visual_evidence": "Se observa un apoyo irregular.",
                "verify": "Comprobar la estabilidad en campo.",
            }],
        }
        with mock.patch("vision._call_provider", return_value=json.dumps(report)):
            response = self.post(client, "/api/analyze-image", {"photos": [sample_photo()]})
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["task"], "Acceso por escalera")
        self.assertEqual(result["rows"][0]["photo_refs"], [1])
        self.assertEqual(result["rows"][0]["origin"], "Sugerencia visual IA local")
        self.assertNotIn("nd", result["rows"][0])
        saved = self.post(client, "/api/save", {
            "area": "Bodega", "process": result["activity"], "context": result["task"],
            "photos": [sample_photo()], "vision_report": result["summary"], "rows": result["rows"],
        })
        self.assertEqual(saved.status_code, 200)
        cases = client.get("/api/cases").get_json()
        case = next(item["data"] for item in cases if item["id"] == saved.get_json()["id"])
        self.assertEqual(case["rows"][0]["status"], "Pendiente de revisión")
        photo = client.get("/evidencia/" + case["photo_ids"][0])
        self.assertEqual(photo.status_code, 200)
        excel = client.get("/exportar")
        self.assertEqual(excel.status_code, 200)
        self.assertTrue(excel.data.startswith(b"PK"))

    def test_manual_hazard_and_missing_photo_can_be_saved_pending(self):
        client = self.login("insp")
        response = self.post(client, "/api/save", {
            "process": "Mantenimiento", "area": "Taller",
            "vision_report": "Borrador visual para revisar.",
            "vision_chat": "Inspector: ¿Qué se observa?\n\nGemini: Apoyo por verificar.",
            "local_chat": "Inspector: ¿Qué controles?\n\nAsistente local: Revisar apoyo.",
            "assistant_chat": (
                "Inspector: ¿Qué se observa?\n\nAsistente (Gemini): Apoyo por verificar.\n\n"
                "Inspector: ¿Qué controles?\n\nAsistente (Local): Revisar apoyo."
            ),
            "guide_activity": "otra_actividad", "answers": {}, "photos": [],
            "evidence_missing": True,
            "pending_checks": [{"question": "Estado de la condición", "answer": "No se puede verificar",
                                "status": "Por verificar"}],
            "rows": [{"activity": "Otra actividad", "task": "Inspección manual",
                      "category": "Físico", "hazard": "Exposición a ruido",
                      "origin": "Agregado manualmente", "status": "Pendiente de revisión"}]
        })
        self.assertEqual(response.status_code, 200)
        item = next(case for case in client.get("/api/cases").get_json() if case["id"] == response.get_json()["id"])
        self.assertTrue(item["data"]["evidence_missing"])
        self.assertEqual(item["data"]["rows"][0]["status"], "Pendiente de revisión")
        self.assertEqual(item["data"]["rows"][0]["origin"], "Agregado manualmente")
        self.assertEqual(item["data"]["vision_report"], "Borrador visual para revisar.")
        self.assertEqual(item["data"]["vision_chat"],
                         "Inspector: ¿Qué se observa?\n\nGemini: Apoyo por verificar.")
        self.assertEqual(item["data"]["local_chat"],
                         "Inspector: ¿Qué controles?\n\nAsistente local: Revisar apoyo.")
        self.assertIn("Asistente (Gemini)", item["data"]["assistant_chat"])
        self.assertIn("Asistente (Local)", item["data"]["assistant_chat"])
        self.assertIn("Por verificar: Estado de la condición", item["data"]["rows"][0]["verify"])
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(client.get("/exportar").data))
        sheet = workbook["Matriz IPVR"]
        headers = [cell.value for cell in sheet[1]]
        values = [cell.value for cell in sheet[2]]
        self.assertEqual(values[headers.index("Estado")], "Pendiente de revisión")
        self.assertIn("Por verificar", values[headers.index("Pendiente de verificar")])
        self.assertEqual(values[headers.index("Informe preliminar del análisis visual")],
                         "Borrador visual para revisar.")
        self.assertEqual(values[headers.index("Conversación del asistente")],
                         item["data"]["assistant_chat"])

    def test_inspection_photos_are_private_to_owner(self):
        owner = self.login("insp")
        saved = self.post(owner, "/api/save", {
            "process": "P", "area": "A", "photos": [sample_photo()],
            "rows": [{"hazard": "Caída", "category": "Condiciones de seguridad"}]
        })
        self.assertEqual(saved.status_code, 200)
        item = next(case for case in owner.get("/api/cases").get_json() if case["id"] == saved.get_json()["id"])
        photo_url = "/evidencia/" + item["data"]["photo_ids"][0]
        photo = owner.get(photo_url)
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(photo.headers["Cache-Control"], "no-store")
        self.assertEqual(self.login("other").get(photo_url).status_code, 404)

    def test_photo_upload_checks_count_and_format(self):
        client = self.login("insp")
        base = {"process": "P", "area": "A",
                "rows": [{"hazard": "Caída", "category": "Condiciones de seguridad"}]}
        too_many = self.post(client, "/api/save", {**base, "photos": [sample_photo()] * 3})
        self.assertEqual(too_many.status_code, 400)
        unsupported = self.post(client, "/api/save", {
            **base, "photos": ["data:image/gif;base64," + base64.b64encode(b"not an image").decode()]
        })
        self.assertEqual(unsupported.status_code, 400)

    def test_save_rejects_unknown_category_and_exports(self):
        client = self.login("rev")
        base = {"office": "Sede", "process": "Mantenimiento", "area": "Taller",
                "rows": [{"hazard": "Caída", "category": "Nada"}]}
        res = self.post(client, "/api/save", base)
        self.assertEqual(res.status_code, 400)
        base["rows"] = [{"hazard": "Caída", "category": "condiciones de seguridad", "subcategory": "Trabajo en alturas",
                         "activity": "Mto", "task": "Cambiar luminaria", "nd": "6", "ne": "3", "nc": "25",
                         "accept": "No aceptable o aceptable con control específico", "status": "Validado en campo",
                         "height": "2,5"}]
        res = self.post(client, "/api/save", base)
        self.assertEqual(res.status_code, 200, res.get_json())
        cases = client.get("/api/cases").get_json()
        row = cases[0]["data"]["rows"][0]
        self.assertEqual((row["category"], row["level"], row["nr"]), ("Condiciones de seguridad", "II", 450))
        self.assertIn("Supera 2,0 m", row["height_rule"])
        sheet = client.get("/exportar")
        self.assertEqual(sheet.status_code, 200)
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(sheet.data))
        self.assertEqual(wb.sheetnames, ["Matriz IPVR", "Método", "Plan de intervención"])
        headers = [c.value for c in wb["Matriz IPVR"][1]]
        self.assertIn("Tipo específico", headers)
        self.assertIn("Origen del indicio", headers)

    def test_inspector_cannot_validate(self):
        client = self.login("insp")
        res = self.post(client, "/api/save", {"process": "P", "area": "A", "rows": [
            {"hazard": "H", "status": "Validado en campo"}]})
        self.assertEqual(res.status_code, 403)

    def test_findings_stay_pending_until_reviewer_confirms_values(self):
        inspector = self.login("insp")
        saved = self.post(inspector, "/api/save", {
            "process": "Mantenimiento", "area": "Taller",
            "rows": [{"activity": "Escaleras", "task": "Acceso", "category": "Condiciones de seguridad",
                      "hazard": "Caída a distinto nivel", "origin": "Sugerencia del catálogo local"}]
        })
        self.assertEqual(saved.status_code, 200)
        item = next(case for case in inspector.get("/api/cases").get_json() if case["id"] == saved.get_json()["id"])
        row = item["data"]["rows"][0]
        self.assertEqual(row["status"], "Pendiente de revisión")
        self.assertEqual((row["nd"], row["ne"], row["nc"], row["nr"]), ("", "", "", ""))

        reviewer = self.login("rev")
        review_payload = {**item["data"], "id": item["id"], "revision": item["revision"]}
        review_payload["rows"][0].update({
            "status": "Validado en campo", "nd": "6", "ne": "3", "nc": "25",
            "accept": "No aceptable o aceptable con control específico"
        })
        reviewed = self.post(reviewer, "/api/save", review_payload)
        self.assertEqual(reviewed.status_code, 200, reviewed.get_json())
        confirmed = next(case for case in reviewer.get("/api/cases").get_json() if case["id"] == saved.get_json()["id"])
        confirmed_row = confirmed["data"]["rows"][0]
        self.assertEqual(confirmed_row["status"], "Validado en campo")
        self.assertEqual((confirmed_row["np"], confirmed_row["nr"]), (18, 450))

    def test_csrf_required(self):
        client = self.login("insp")
        res = client.post("/api/evaluate", json={})
        self.assertEqual(res.status_code, 403)

    def test_legacy_inspection_opens_and_exports(self):
        db = sqlite3.connect(self.app.config["DATABASE"])
        old_data = {
            "office": "Sede antigua", "process": "Aseo", "area": "Pasillo",
            "vision_chat": "Inspector: ¿Qué se observa?\nGemini: Apoyo por verificar.",
            "local_chat": "Inspector: ¿Qué control?\nAsistente local: Revisar en campo.",
            "reviewer": "", "context": "", "rows": [
                {"activity": "Aseo", "task": "Limpieza", "hazard": "Piso mojado",
                 "category": "Condiciones de seguridad", "status": "Pendiente de revisión"}
            ], "actions": []
        }
        db.execute("INSERT INTO inspections VALUES (?,?,?,?,?)",
                   ("legacy-case", "insp", "2024-01-01T00:00:00+00:00", 1, json.dumps(old_data)))
        db.commit()
        db.close()
        client = self.login("insp")
        cases = client.get("/api/cases").get_json()
        legacy = next(case for case in cases if case["id"] == "legacy-case")
        self.assertEqual(legacy["data"]["area"], "Pasillo")
        self.assertEqual(legacy["data"]["rows"][0]["hazard"], "Piso mojado")
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(client.get("/exportar").data))
        sheet = workbook["Matriz IPVR"]
        headers = [cell.value for cell in sheet[1]]
        hazard_column = headers.index("Peligro")
        self.assertIn("Piso mojado", [row[hazard_column] for row in sheet.iter_rows(min_row=2, values_only=True)])
        chat_column = headers.index("Conversación del asistente")
        legacy_chat = next(row[chat_column] for row in sheet.iter_rows(min_row=2, values_only=True)
                           if row[hazard_column] == "Piso mojado")
        self.assertIn("Gemini: Apoyo por verificar.", legacy_chat)
        self.assertIn("Asistente local: Revisar en campo.", legacy_chat)


if __name__ == "__main__":
    unittest.main()
