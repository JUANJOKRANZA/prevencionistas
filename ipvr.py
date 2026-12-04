"""Normalización de inspecciones, valoración IPVR, fotos y exportación a Excel."""
import base64
import binascii
import io
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from PIL import Image, ImageOps

from catalog import ACCEPTABILITY, CATEGORY_NAMES, INTERVENTION, SCALES

# Campos internos y etiquetas de las columnas usadas en la interfaz y el archivo Excel.
COLUMNS = {
    "activity": "Actividad", "task": "Tarea", "routine": "Rutinaria",
    "category": "Clasificación", "subcategory": "Tipo específico", "hazard": "Peligro",
    "evidence": "Evidencia o fundamento", "answers": "Respuestas que lo sustentan",
    "origin": "Origen del hallazgo", "basis": "Origen del indicio",
    "effects": "Efectos posibles", "verify": "Pendiente de verificar",
    "source": "Control existente en fuente", "medium": "Control existente en medio",
    "worker": "Control existente en trabajador", "exposed": "N.º expuestos",
    "worst": "Peor consecuencia", "legal": "Requisito aplicable",
    "nd": "ND", "ne": "NE", "np": "NP", "prob": "Interpretación NP",
    "nc": "NC", "nr": "NR", "level": "Nivel", "accept": "Aceptabilidad",
    "eliminate": "Eliminación", "replace": "Sustitución", "engineering": "Ingeniería",
    "admin": "Administrativos", "ppe": "EPP", "owner": "Responsable de intervención",
    "due": "Fecha objetivo", "follow": "Seguimiento", "status": "Estado",
    "height": "Altura medida (m)", "access": "Medio de acceso", "aggravants": "Agravantes de caída",
    "documents": "Verificación de documentos y rescate", "height_rule": "Evaluación del umbral"
}
# Colores para distinguir visualmente los niveles de riesgo en la matriz.
LEVEL_COLORS = {"I": "B3261E", "II": "D9742B", "III": "F2C14E", "IV": "7FB77E"}
CASE_FIELDS = ("office", "process", "area", "reviewer", "context", "vision_report")


def score(nd, ne, nc):
    """Calcula NP, NR y nivel GTC 45 usando valores confirmados por el revisor."""
    if nd not in ("2", "6", "10") or ne not in ("1", "2", "3", "4") or nc not in ("10", "25", "60", "100"):
        return {}
    np = int(nd) * int(ne)
    nr = np * int(nc)
    prob = ("Muy alto" if np >= 24 else "Alto" if np >= 10 else
            "Medio" if np >= 6 else "Bajo")
    level = "I" if nr >= 600 else "II" if nr >= 150 else "III" if nr >= 40 else "IV"
    return {"np": np, "nr": nr, "prob": prob, "level": level}


def canonical_category(value):
    """Devuelve la clasificación GTC 45 exacta o una cadena vacía si no corresponde."""
    wanted = str(value or "").strip().casefold()
    wanted = {"biomecánicos": "biomecánico", "biomecanico": "biomecánico"}.get(wanted, wanted)
    return next((name for name in CATEGORY_NAMES if name.casefold() == wanted), "")


def clean(data, keys, limit=2500):
    """Extrae campos permitidos de un objeto y recorta sus textos al límite indicado."""
    if not isinstance(data, dict):
        raise ValueError("Formato de registro inválido.")
    return {key: str(data.get(key) or "").strip()[:limit] for key in keys}


def normalize(data):
    """Valida y normaliza los datos de una inspección antes de guardarlos."""
    case = clean(data, CASE_FIELDS)
    if not case["process"] or not case["area"]:
        raise ValueError("Indica el proceso y el área.")
    vision_chat = data.get("vision_chat", "")
    if not isinstance(vision_chat, str):
        raise ValueError("La conversación del análisis visual no tiene un formato válido.")
    case["vision_chat"] = vision_chat.strip()[-20000:]
    local_chat = data.get("local_chat", "")
    if not isinstance(local_chat, str):
        raise ValueError("La conversación del asistente local no tiene un formato válido.")
    case["local_chat"] = local_chat.strip()[-20000:]
    assistant_chat = data.get("assistant_chat", "")
    if not isinstance(assistant_chat, str):
        raise ValueError("La conversación del asistente no tiene un formato válido.")
    case["assistant_chat"] = assistant_chat.strip()[-32000:]
    case["guide_activity"] = str(data.get("guide_activity") or "").strip()[:100]
    answers = data.get("answers", {})
    if not isinstance(answers, dict) or len(answers) > 40:
        raise ValueError("Las respuestas de la guía no tienen un formato válido.")
    case["answers"] = {
        str(key)[:100]: str(value or "").strip()[:250]
        for key, value in answers.items()
    }
    pending_checks = data.get("pending_checks", [])
    if not isinstance(pending_checks, list) or len(pending_checks) > 40 or \
            any(not isinstance(check, dict) for check in pending_checks):
        raise ValueError("Las verificaciones pendientes no tienen un formato válido.")
    case["pending_checks"] = [
        clean(check, ("question_id", "question", "answer", "status"), 500)
        for check in pending_checks
    ]
    case["evidence_missing"] = bool(data.get("evidence_missing", False))
    if not isinstance(data.get("rows"), list) or not 1 <= len(data["rows"]) <= 100:
        raise ValueError("La inspección debe tener entre 1 y 100 peligros.")
    case["rows"] = []
    for raw in data["rows"]:
        row = clean(raw, COLUMNS)
        if not row["hazard"]:
            raise ValueError("Escribe la descripción de cada peligro.")
        if row["category"]:
            row["category"] = canonical_category(row["category"])
            if not row["category"]:
                raise ValueError("Selecciona una clasificación de peligro válida de la GTC 45.")
        for key in ("np", "nr", "prob", "level"):
            row[key] = ""
        if row["status"] == "Validado en campo":
            if not case["reviewer"] or not all(row[k] for k in ("activity", "task", "hazard", "category")):
                raise ValueError("Completa actividad, tarea, clasificación, peligro y revisor para validar.")
            result = score(row["nd"], row["ne"], row["nc"])
            if not result and row["nd"] != "Bajo":
                raise ValueError("Selecciona ND, NE y NC válidos para cada peligro validado.")
            if not row["accept"]:
                raise ValueError("Registra la aceptabilidad conforme al criterio de tu organización.")
            row.update(result or {"level": "IV"})
        else:
            row.update(status="Pendiente de revisión", nd="", ne="", nc="", accept="")
        row["height_rule"] = ""
        if row["height"]:
            try:
                height = Decimal(row["height"].replace(",", "."))
                if not height.is_finite() or height < 0 or height > 1000:
                    raise InvalidOperation()
            except InvalidOperation as exc:
                raise ValueError("Escribe una altura medida válida en metros.") from exc
            row["height_rule"] = ("Supera 2,0 m; revisar aplicabilidad de la Resolución 4272."
                                  if height > 2 else "Hasta 2,0 m; revisar condiciones agravantes.")
        case["rows"].append(row)
    return case


def photo_data(encoded):
    """Valida una imagen codificada y la convierte a JPEG reducido para almacenarla."""
    if not isinstance(encoded, str) or not encoded.startswith("data:image/"):
        raise ValueError("Selecciona una imagen.")
    try:
        _, data = encoded.split(",", 1)
    except ValueError as exc:
        raise ValueError("El archivo no se pudo leer como imagen.") from exc
    if len(data) > 14_000_000:
        raise ValueError("Cada foto debe pesar menos de 10 MB.")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("El archivo no se pudo leer como imagen.") from exc
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.width * source.height > 30_000_000:
                raise ValueError("La foto supera 30 megapíxeles.")
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Usa una foto JPEG, PNG o WEBP.")
            source.thumbnail((1600, 1600))
            photo = ImageOps.exif_transpose(source).convert("RGB")
            out = io.BytesIO()
            photo.save(out, format="JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("El archivo no se pudo leer como imagen.") from exc


def export(items):
    """Construye el libro Excel con la matriz, el método de valoración y las medidas."""
    workbook = Workbook()
    # La hoja principal reúne una fila por peligro e incluye el contexto de la inspección.
    sheet = workbook.active
    sheet.title = "Matriz IPVR"
    context = dict(office="Empresa", process="Proceso", area="Área", reviewer="Revisor", context="Contexto",
                   vision_report="Informe preliminar del análisis visual",
                   assistant_chat="Conversación del asistente")
    headers = {"id": "Inspección", "updated": "Actualización", **context, **COLUMNS}
    sheet.append(list(headers.values()))
    for item in items:
        for row in item["data"]["rows"]:
            combined = {**item, **item["data"], **row}
            if not combined.get("assistant_chat"):
                legacy_chat = "\n\n".join(filter(None, (
                    combined.get("vision_chat", ""), combined.get("local_chat", "")
                )))
                combined["assistant_chat"] = legacy_chat[-32000:]
            sheet.append([combined.get(k, "") for k in headers])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            sheet.row_dimensions[sheet.max_row].height = 70
            level_cell = sheet.cell(sheet.max_row, list(headers).index("level") + 1)
            if level_cell.value in LEVEL_COLORS:
                level_cell.fill = PatternFill("solid", fgColor=LEVEL_COLORS[level_cell.value])
                level_cell.font = Font(bold=True, color="FFFFFF" if level_cell.value in ("I", "II") else "1F2A30")
                level_cell.alignment = Alignment(horizontal="center", vertical="top")
    sheet.freeze_panes = "C2"
    sheet.auto_filter.ref = sheet.dimensions
    for i, cell in enumerate(sheet[1], 1):
        cell.fill = PatternFill("solid", fgColor="173D43")
        cell.font = Font(bold=True, color="FFFFFF")
        sheet.column_dimensions[get_column_letter(i)].width = max(16, min(35, len(cell.value) + 4))
    # La hoja de método conserva las fórmulas, escalas y criterios que acompañan al cálculo.
    notes = workbook.create_sheet("Método")
    notes.append(["Matriz IPVR", "Las sugerencias del catálogo local se basan en respuestas del inspector; deben revisarse en campo."])
    notes.append(["Análisis visual IA", "Borrador basado en indicios visibles de las fotos; puede equivocarse y requiere verificación humana. No asigna niveles IPVR."])
    notes.append(["GTC 45:2012", "NP = ND × NE. NR = NP × NC. Para ND Bajo no se asigna valor numérico."])
    notes.append(["Decreto 1072 de 2015", "Artículos 2.2.4.6.15 y 2.2.4.6.24."])
    notes.append([])
    for title, key in (("Nivel de deficiencia (ND)", "nd"), ("Nivel de exposición (NE)", "ne"),
                       ("Nivel de consecuencias (NC)", "nc")):
        notes.append([title])
        notes[notes.max_row][0].font = Font(bold=True)
        for value, name, meaning in SCALES[key]:
            notes.append([f"{value} · {name}", meaning])
        notes.append([])
    notes.append(["Nivel de riesgo (NR)"])
    notes[notes.max_row][0].font = Font(bold=True)
    ranges = {"I": "600 o más", "II": "150 a 599", "III": "40 a 149", "IV": "menos de 40"}
    for level, rng in ranges.items():
        notes.append([f"Nivel {level} · NR {rng}", f"{ACCEPTABILITY[level]}. {INTERVENTION[level]}"])
        notes[notes.max_row][0].fill = PatternFill("solid", fgColor=LEVEL_COLORS[level])
    notes.column_dimensions["A"].width = 34
    notes.column_dimensions["B"].width = 110
    # La tercera hoja facilita revisar responsables, fechas y evidencia de cada medida.
    actions = workbook.create_sheet("Plan de intervención")
    action_columns = ("hazard", "measure", "responsible", "due", "state", "evidence", "recheck", "initial_risk", "new_risk")
    actions.append(["Inspección", "Área", "Peligro", "Medida", "Responsable", "Vencimiento", "Estado", "Evidencia", "Reevaluación", "Riesgo inicial", "Riesgo posterior"])
    for item in items:
        for action in item["data"].get("actions", []):
            values = [action.get(key, "") for key in action_columns]
            if action.get("attachment_id"):
                values[5] = (values[5] + " · " if values[5] else "") + "Foto adjunta en el portal"
            actions.append([item["id"], item["data"]["area"], *values])
            for cell in actions[actions.max_row]:
                cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    for column in actions.columns:
        actions.column_dimensions[column[0].column_letter].width = 24
        column[0].font = Font(bold=True, color="FFFFFF")
        column[0].fill = PatternFill("solid", fgColor="173D43")
    actions.freeze_panes = "C2"
    actions.auto_filter.ref = actions.dimensions
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


