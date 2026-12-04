"""Catálogo de peligros según la clasificación de la GTC 45 (Anexo A) y tablas de valoración.

Fuente de la clasificación y de las tablas de nivel de riesgo: GTC 45 (primera actualización,
ICONTEC 2012). Las plantillas son punto de partida para el inspector: cada dato debe
confirmarse en campo antes de validar un hallazgo.
"""
import re
import unicodedata

# Clasificaciones GTC 45 que alimentan los filtros, iconos y sugerencias de la interfaz.
# Cada categoría describe sus subtipos y pistas observables; una pista no confirma por sí sola un peligro.
CATEGORIES = [
    {
        "name": "Biológico", "slug": "biologico",
        "summary": "Microorganismos y animales que pueden causar infección, alergia o intoxicación.",
        "cues": "Residuos orgánicos, humedad con hongos, plagas, fluidos, zonas de aseo o contacto con animales.",
        "subtypes": ["Virus", "Bacterias", "Hongos", "Rickettsias", "Parásitos",
                     "Picaduras", "Mordeduras", "Fluidos o excrementos"],
    },
    {
        "name": "Físico", "slug": "fisico",
        "summary": "Agentes del ambiente de trabajo que actúan por energía: ruido, luz, calor, vibración o radiación.",
        "cues": "Maquinaria ruidosa, hornos o fuentes de calor, iluminación deficiente o con deslumbramiento, herramientas que vibran, soldadura.",
        "subtypes": ["Ruido (impacto, intermitente, continuo)", "Iluminación (exceso o deficiencia)",
                     "Vibración (cuerpo entero o segmentaria)", "Temperaturas extremas (calor o frío)",
                     "Presión atmosférica", "Radiaciones ionizantes",
                     "Radiaciones no ionizantes (láser, UV, infrarroja, radiofrecuencia)"],
    },
    {
        "name": "Químico", "slug": "quimico",
        "summary": "Sustancias en forma de polvo, líquido, gas, vapor o humo que pueden entrar al cuerpo o dañar por contacto.",
        "cues": "Envases sin rotular, derrames, polvo en suspensión, humos de soldadura, vapores de pintura o solventes, bodegas de químicos.",
        "subtypes": ["Polvos orgánicos e inorgánicos", "Fibras", "Líquidos (nieblas y rocíos)",
                     "Gases y vapores", "Humos metálicos y no metálicos", "Material particulado"],
    },
    {
        "name": "Psicosocial", "slug": "psicosocial",
        "summary": "Condiciones de la organización, la tarea y las relaciones laborales que afectan la salud mental y el estrés.",
        "cues": "No se determina mediante una foto. Requiere entrevista, revisión de la organización del trabajo o evaluación psicosocial.",
        "subtypes": ["Gestión organizacional", "Características de la organización del trabajo",
                     "Características del grupo social de trabajo", "Condiciones de la tarea",
                     "Interfase persona-tarea", "Jornada de trabajo"],
    },
    {
        "name": "Biomecánico", "slug": "biomecanico",
        "summary": "Posturas, esfuerzos, movimientos repetitivos y manejo de cargas que lesionan músculos, tendones y columna.",
        "cues": "Personas cargando, torso inclinado o torcido, brazos por encima del hombro, puestos de trabajo mal ajustados, tareas repetitivas.",
        "subtypes": ["Postura (prolongada, forzada, antigravitacional)", "Esfuerzo",
                     "Movimiento repetitivo", "Manipulación manual de cargas"],
    },
    {
        "name": "Condiciones de seguridad", "slug": "seguridad",
        "summary": "Condiciones de instalaciones, equipos y entorno que pueden causar un accidente de forma inmediata.",
        "cues": "Partes móviles sin guarda, cables expuestos, pisos mojados o con desniveles, desorden, escaleras, trabajo en alturas, material almacenado en altura.",
        "subtypes": ["Mecánico", "Eléctrico", "Locativo", "Tecnológico (explosión, fuga, derrame, incendio)",
                     "Accidentes de tránsito", "Públicos", "Trabajo en alturas", "Espacios confinados"],
    },
    {
        "name": "Fenómenos naturales", "slug": "naturales",
        "summary": "Eventos de la naturaleza que pueden afectar a las personas durante la actividad.",
        "cues": "Taludes inestables, cauces o zonas inundables, estructuras expuestas a vendavales, trabajo a la intemperie con lluvia o tormenta.",
        "subtypes": ["Sismo", "Terremoto", "Vendaval", "Inundación", "Derrumbe",
                     "Precipitaciones (lluvias, granizadas, heladas)"],
    },
]

CATEGORY_NAMES = tuple(c["name"] for c in CATEGORIES)

# Etiquetas para explicar si el fundamento es visual, contextual o está pendiente de campo.
BASIS = ("Visible en la foto", "Inferido del contexto", "Por confirmar en campo")

# Criterios de aceptabilidad, intervención y escalas ND/NE/NC según la GTC 45.
ACCEPTABILITY = {
    "I": "No aceptable",
    "II": "No aceptable o aceptable con control específico",
    "III": "Aceptable",
    "IV": "Aceptable",
}
INTERVENTION = {
    "I": "Situación crítica. Suspender actividades hasta controlar el riesgo. Intervención urgente.",
    "II": "Corregir y adoptar medidas de control de inmediato. Suspender si el NR es igual o superior a 360.",
    "III": "Mejorar si es posible. Conviene justificar la intervención y su rentabilidad.",
    "IV": "Mantener los controles existentes y realizar comprobaciones periódicas.",
}
SCALES = {
    "nd": [["10", "Muy alto", "Medidas preventivas nulas o inexistentes"],
           ["6", "Alto", "Medidas preventivas bajas"],
           ["2", "Medio", "Medidas preventivas moderadas"],
           ["Bajo", "Bajo", "Riesgo controlado: no se asigna valor numérico"]],
    "ne": [["4", "Continua", "Sin interrupción o varias veces por largos periodos"],
           ["3", "Frecuente", "Varias veces en la jornada por periodos cortos"],
           ["2", "Ocasional", "Alguna vez en la jornada por un periodo corto"],
           ["1", "Esporádica", "De manera eventual"]],
    "nc": [["100", "Mortal o catastrófico", "Una o más muertes"],
           ["60", "Muy grave", "Lesión o enfermedad grave irreparable"],
           ["25", "Grave", "Lesión o enfermedad con incapacidad temporal"],
           ["10", "Leve", "Lesión o enfermedad sin incapacidad"]],
}

# Referencias normativas sugeridas para los temas más frecuentes del catálogo.
LEGAL = {
    "alturas": "Resolución 4272 de 2021 (trabajo en alturas).",
    "general": "Resolución 2400 de 1979 (disposiciones generales de higiene y seguridad).",
    "psico": "Resolución 2646 de 2008 (factores de riesgo psicosocial).",
    "retie": "RETIE (Reglamento Técnico de Instalaciones Eléctricas).",
    "confinado": "Resolución 0491 de 2020 (espacios confinados).",
    "ruido": "Resolución 1792 de 1990 (valores límites permisibles de ruido).",
    "sga": "Decreto 1496 de 2018 (Sistema Globalmente Armonizado).",
    "emergencia": "Decreto 1072 de 2015, art. 2.2.4.6.25 (prevención y respuesta ante emergencias).",
}


def _t(category, subcategory, hazard, effects, verify, eliminate="", replace="",
       engineering="", admin="", ppe="", legal=""):
    """Construye una plantilla con peligro, efectos, verificaciones y jerarquía de controles."""
    return {"category": category, "subcategory": subcategory, "hazard": hazard,
            "effects": effects, "verify": verify, "eliminate": eliminate, "replace": replace,
            "engineering": engineering, "admin": admin, "ppe": ppe, "legal": legal}


# Plantillas generales para iniciar un registro; el inspector debe confirmar su pertinencia en campo.
TEMPLATES = [
    _t("Condiciones de seguridad", "Trabajo en alturas", "Caída de personas a distinto nivel",
       "Fracturas, traumatismo craneoencefálico, muerte",
       "Altura medida (m), medio de acceso, puntos de anclaje, permiso de trabajo y plan de rescate",
       "Realizar la tarea desde el piso o con herramientas extensibles",
       "Plataforma con barandas en lugar de escalera de mano",
       "Barandas, líneas de vida y puntos de anclaje certificados",
       "Permiso de trabajo en alturas, certificación vigente, plan de rescate",
       "Arnés de cuerpo entero, eslinga con absorbedor, casco con barboquejo", LEGAL["alturas"]),
    _t("Condiciones de seguridad", "Locativo", "Caída de personas al mismo nivel por piso mojado o desordenado",
       "Contusiones, esguinces, fracturas",
       "Estado de pisos, drenajes, iluminación y orden de pasillos",
       "Eliminar fugas y objetos en la ruta", "Piso antideslizante",
       "Drenajes, demarcación y rampas", "Programa de orden y aseo, señalización de piso húmedo",
       "Calzado antideslizante", LEGAL["general"]),
    _t("Condiciones de seguridad", "Locativo", "Caída de objetos por almacenamiento inadecuado",
       "Golpes, contusiones, aplastamiento",
       "Altura de apilamiento, capacidad de estantes, anclaje a pared o piso",
       "Reducir el almacenamiento en altura", "Estantería certificada",
       "Anclaje de estanterías, topes y mallas de contención",
       "Inspección periódica de estanterías, límites de carga rotulados", "Casco, calzado de seguridad"),
    _t("Condiciones de seguridad", "Mecánico", "Atrapamiento o corte por partes móviles sin protección",
       "Amputaciones, cortes, aplastamiento",
       "Guardas, paros de emergencia, bloqueo y etiquetado, mantenimiento del equipo",
       "Retirar la operación manual en zona de riesgo", "Equipo con protección integrada",
       "Guardas fijas, enclavamientos y paros de emergencia",
       "Procedimiento de bloqueo y etiquetado, capacitación del operario",
       "Guantes y gafas según la tarea; sin ropa suelta ni joyas", LEGAL["general"]),
    _t("Condiciones de seguridad", "Mecánico", "Proyección de partículas por herramientas de corte o esmerilado",
       "Lesiones oculares, heridas",
       "Protecciones del disco, estado de la herramienta, uso de protección facial",
       "", "Herramienta con captación o menor proyección",
       "Pantallas de protección, mamparas",
       "Inspección de herramientas, entrenamiento del trabajador",
       "Gafas con protección lateral o careta, guantes"),
    _t("Condiciones de seguridad", "Eléctrico", "Contacto eléctrico por cables expuestos o instalaciones deterioradas",
       "Quemaduras, fibrilación, electrocución",
       "Estado de cables, tomas, tablero con tapa, protección diferencial y puesta a tierra",
       "Desenergizar y retirar instalaciones provisionales", "Equipos de baja tensión",
       "Canalización, tableros cerrados, interruptores diferenciales y polo a tierra",
       "Inspección eléctrica periódica, personal calificado, señalización",
       "Guantes dieléctricos y calzado dieléctrico cuando aplique", LEGAL["retie"]),
    _t("Condiciones de seguridad", "Eléctrico", "Sobrecarga de tomas y extensiones",
       "Incendio, cortocircuito, quemaduras",
       "Cantidad de equipos por circuito, estado de extensiones y regletas",
       "Retirar extensiones permanentes", "Instalar tomas adicionales",
       "Circuitos dimensionados y protecciones termomagnéticas",
       "Inspecciones y prohibición de conexiones en cadena", "", LEGAL["retie"]),
    _t("Condiciones de seguridad", "Tecnológico (explosión, fuga, derrame, incendio)", "Incendio por almacenamiento de combustibles o inflamables",
       "Quemaduras, intoxicación por humo, muerte",
       "Cantidad almacenada, fuentes de ignición, extintores vigentes, rutas de evacuación",
       "Reducir el inventario de inflamables", "Sustituir por producto menos inflamable",
       "Gabinetes para inflamables, detección y extinción, ventilación",
       "Plan de emergencia, brigada, simulacros, señalización",
       "Ropa y calzado según la tarea", LEGAL["emergencia"]),
    _t("Condiciones de seguridad", "Espacios confinados", "Atmósfera peligrosa o falta de oxígeno en espacio confinado",
       "Asfixia, intoxicación, explosión, muerte",
       "Permiso de ingreso, medición de atmósfera, ventilación, vigía y plan de rescate",
       "Realizar la tarea desde el exterior", "Equipos de inspección remota",
       "Ventilación forzada y monitoreo continuo de gases",
       "Permiso de entrada, vigía, plan de rescate, capacitación específica",
       "Equipo de respiración y arnés de rescate según evaluación", LEGAL["confinado"]),
    _t("Condiciones de seguridad", "Accidentes de tránsito", "Atropellamiento o colisión en áreas de circulación de vehículos",
       "Politraumatismos, muerte",
       "Separación de peatones y vehículos, señalización, visibilidad, velocidad",
       "Separar físicamente las rutas", "",
       "Demarcación, barreras y espejos en esquinas ciegas",
       "Plan de seguridad vial, control de velocidad, señalización",
       "Chaleco reflectivo"),
    _t("Físico", "Ruido (impacto, intermitente, continuo)", "Exposición a ruido de maquinaria",
       "Hipoacusia neurosensorial, estrés, fatiga",
       "Medición de dBA y tiempo de exposición, fuentes principales, programa de conservación auditiva",
       "Retirar la fuente ruidosa", "Equipos de menor emisión sonora",
       "Encerramientos acústicos, silenciadores, mantenimiento",
       "Rotación, señalización de áreas ruidosas, audiometrías",
       "Protección auditiva con atenuación adecuada", LEGAL["ruido"]),
    _t("Físico", "Iluminación (exceso o deficiencia)", "Iluminación deficiente en el puesto de trabajo",
       "Fatiga visual, errores y accidentes",
       "Medición de lux por puesto frente a lo requerido por la tarea",
       "", "Luminarias de mayor eficiencia",
       "Más luminarias, iluminación localizada, limpieza de luminarias",
       "Mantenimiento programado, reporte de luminarias dañadas", "", LEGAL["general"]),
    _t("Físico", "Temperaturas extremas (calor o frío)", "Estrés térmico por calor",
       "Deshidratación, golpe de calor, calambres",
       "Temperatura, humedad, tiempo de exposición, acceso a hidratación y sombra",
       "", "Procesos con menor generación de calor",
       "Ventilación, aislamiento de superficies calientes, zonas de sombra",
       "Pausas de recuperación, hidratación, aclimatación, vigilancia médica",
       "Ropa ligera y transpirable"),
    _t("Físico", "Vibración (cuerpo entero o segmentaria)", "Vibración mano-brazo por herramientas manuales",
       "Síndrome de vibración, trastornos vasculares y nerviosos",
       "Tipo de herramienta, tiempo de uso diario y mantenimiento",
       "", "Herramientas antivibración",
       "Soportes y balanceadores", "Rotación de tareas, pausas, mantenimiento",
       "Guantes antivibración"),
    _t("Físico", "Radiaciones no ionizantes (láser, UV, infrarroja, radiofrecuencia)", "Radiación óptica por soldadura",
       "Quemaduras en piel, lesión ocular (fotoqueratitis)",
       "Protección de la zona, pantallas, uso de careta con filtro adecuado",
       "", "", "Biombos o cortinas de soldadura",
       "Delimitar el área, señalización", "Careta con filtro, guantes y ropa de manga larga"),
    _t("Químico", "Líquidos (nieblas y rocíos)", "Contacto con sustancias químicas por derrame o manejo sin rotular",
       "Quemaduras químicas, dermatitis, irritación",
       "Fichas de datos de seguridad, rotulado SGA, compatibilidades, kit de derrames, ducha lavaojos",
       "Eliminar el producto si no es necesario", "Sustituir por uno menos peligroso",
       "Bandejas de contención, ventilación, dispensadores cerrados",
       "Inventario y fichas de seguridad, capacitación, procedimiento de derrames",
       "Guantes, gafas y delantal compatibles con el producto", LEGAL["sga"]),
    _t("Químico", "Gases y vapores", "Inhalación de vapores de solventes o pinturas",
       "Irritación respiratoria, mareo, efectos crónicos",
       "Ventilación, tiempo de exposición, mediciones ambientales y fichas de seguridad",
       "", "Pinturas o solventes de base acuosa",
       "Extracción localizada y cabina de pintura",
       "Tapar recipientes, limitar tiempos, capacitación",
       "Respirador con cartucho para vapores orgánicos", LEGAL["sga"]),
    _t("Químico", "Polvos orgánicos e inorgánicos", "Exposición a polvo por corte, lijado o manejo de materiales",
       "Enfermedades respiratorias, irritación ocular",
       "Generación de polvo, humedad, extracción, mediciones",
       "", "Procesos húmedos o de menor generación de polvo",
       "Extracción localizada, encerramiento, humectación",
       "Limpieza por aspirado (no barrido en seco), rotación",
       "Respirador contra material particulado y gafas"),
    _t("Químico", "Humos metálicos y no metálicos", "Humos de soldadura",
       "Fiebre de los humos metálicos, daño pulmonar",
       "Ventilación, tipo de material, extracción en el punto",
       "", "Procesos de menor emisión",
       "Extracción localizada y ventilación general",
       "Posicionamiento del trabajador, limitar tiempos", "Respirador con filtro apropiado"),
    _t("Biomecánico", "Manipulación manual de cargas", "Levantamiento manual de cargas pesadas",
       "Lumbalgia, hernia discal, lesiones musculoesqueléticas",
       "Peso, frecuencia, distancia de transporte, altura de levantamiento, ayudas disponibles",
       "Eliminar el levantamiento manual", "Cargas más livianas o fraccionadas",
       "Carretillas, montacargas, mesas elevadoras",
       "Capacitación en manipulación de cargas, límites de peso, pausas activas",
       "Calzado de seguridad, guantes"),
    _t("Biomecánico", "Postura (prolongada, forzada, antigravitacional)", "Postura prolongada o forzada en el puesto de trabajo",
       "Dolor lumbar y cervical, trastornos musculoesqueléticos",
       "Tiempo en la postura, ajuste de silla, mesa y pantalla, alcances",
       "", "", "Mobiliario ajustable, soportes, reubicación de elementos",
       "Pausas activas, rotación, programa de vigilancia osteomuscular", ""),
    _t("Biomecánico", "Movimiento repetitivo", "Movimientos repetitivos de miembros superiores",
       "Síndrome del túnel carpiano, tendinitis",
       "Ciclo de trabajo, ritmo, fuerza, tiempos de recuperación",
       "Automatizar tareas repetitivas", "Herramientas ergonómicas",
       "Rediseño del puesto y de la herramienta",
       "Rotación, pausas activas, vigilancia médica", ""),
    _t("Biológico", "Fluidos o excrementos", "Contacto con residuos biológicos o material contaminado",
       "Infecciones, enfermedades transmisibles",
       "Clasificación de residuos, vacunación, rutas de recolección, lavado de manos",
       "", "", "Contenedores rotulados y de tapa hermética",
       "Protocolo de residuos, vacunación, capacitación en bioseguridad",
       "Guantes, tapabocas y bata según el riesgo"),
    _t("Biológico", "Picaduras", "Presencia de plagas o vectores (roedores, insectos)",
       "Infecciones, alergias, picaduras",
       "Fuentes de alimento y agua, residuos, control de plagas vigente",
       "Eliminar residuos y focos de agua", "",
       "Sellado de accesos, mallas, trampas",
       "Plan de control integrado de plagas, orden y aseo", ""),
    _t("Biológico", "Hongos", "Humedad y moho en instalaciones",
       "Alergias, afecciones respiratorias",
       "Origen de la humedad, ventilación, extensión del moho",
       "Corregir filtraciones", "", "Ventilación y deshumidificación",
       "Limpieza y mantenimiento programados", "Respirador y guantes durante la limpieza"),
    _t("Psicosocial", "Jornada de trabajo", "Jornadas extensas, turnos rotativos o trabajo nocturno",
       "Estrés, fatiga, trastornos del sueño",
       "Horas extra, descansos, rotación de turnos, resultados de la batería psicosocial",
       "", "", "",
       "Ajuste de jornadas y descansos, programa de vigilancia epidemiológica psicosocial, canales de comunicación",
       "", LEGAL["psico"]),
    _t("Psicosocial", "Condiciones de la tarea", "Alta carga mental o ritmo de trabajo elevado",
       "Estrés laboral, ansiedad, errores",
       "Demandas de la tarea, autonomía, resultados de la batería psicosocial",
       "", "", "",
       "Redistribución de tareas, definición de roles, pausas, apoyo del jefe inmediato",
       "", LEGAL["psico"]),
    _t("Fenómenos naturales", "Inundación", "Inundación o encharcamiento por lluvias intensas",
       "Ahogamiento, aislamiento, daño de equipos",
       "Historial de eventos, drenajes, rutas de evacuación y puntos de encuentro",
       "", "", "Drenajes y barreras",
       "Plan de emergencia, alerta temprana, simulacros", "", LEGAL["emergencia"]),
    _t("Fenómenos naturales", "Sismo", "Sismo con estructuras o elementos sin sujeción",
       "Caída de objetos, atrapamiento, lesiones",
       "Anclaje de equipos y estantes, rutas de evacuación, brigada",
       "", "", "Anclaje de equipos y elementos pesados",
       "Plan de emergencia, simulacros, señalización de rutas", "", LEGAL["emergencia"]),
]

# Preguntas cerradas compartidas por las actividades de la evaluación guiada.
GUIDE_ANSWERS = ["Sí", "No", "No se puede verificar", "No aplica"]
# Actividades, tareas predeterminadas y preguntas que la interfaz muestra en el asistente.
GUIDE_ACTIVITIES = [
    {
        "id": "escaleras_superficies_elevadas",
        "name": "Escaleras y superficies elevadas",
        "default_task": "Acceso o labor en superficie elevada",
        "questions": [
            {"id": "access_type", "label": "¿Qué medio de acceso se utiliza?",
             "options": ["Escalera portátil", "Escalera fija", "Andamio", "Plataforma",
                         "Otro medio", "No se puede verificar", "No aplica"]},
            {"id": "support_surface", "label": "¿Cómo es la superficie de apoyo?",
             "options": ["Firme y nivelada", "Irregular o inestable", "Resbalosa",
                         "No se puede verificar", "No aplica"]},
            {"id": "visible_damage", "label": "¿Se observan daños o piezas sueltas en el medio de acceso?",
             "options": GUIDE_ANSWERS},
            {"id": "height_m", "label": "Altura medida (m), si se conoce",
             "type": "number", "unit": "m"},
        ],
    },
    {
        "id": "herramientas_maquinaria",
        "name": "Herramientas y maquinaria",
        "default_task": "Uso de herramientas o maquinaria",
        "questions": [
            {"id": "unguarded_parts", "label": "¿Hay partes móviles accesibles sin guarda?",
             "options": GUIDE_ANSWERS},
            {"id": "damaged_tool", "label": "¿La herramienta presenta daño visible o una pieza suelta?",
             "options": GUIDE_ANSWERS},
            {"id": "noise_source", "label": "¿La tarea incluye una fuente de ruido que requiere valoración?",
             "options": GUIDE_ANSWERS},
        ],
    },
    {
        "id": "electricidad",
        "name": "Electricidad",
        "default_task": "Inspección o intervención eléctrica",
        "questions": [
            {"id": "damaged_insulation", "label": "¿Se observan cables, tomas o componentes eléctricos deteriorados?",
             "options": GUIDE_ANSWERS},
            {"id": "energized_work", "label": "¿Se confirmó que el equipo está desenergizado antes de intervenir?",
             "options": GUIDE_ANSWERS},
            {"id": "overloaded_outlet", "label": "¿Se observan tomas sobrecargadas o extensiones conectadas en cadena?",
             "options": GUIDE_ANSWERS},
        ],
    },
    {
        "id": "manipulacion_cargas",
        "name": "Manipulación de cargas",
        "default_task": "Levantamiento o traslado manual de cargas",
        "questions": [
            {"id": "manual_handling", "label": "¿La tarea requiere levantar o trasladar cargas manualmente?",
             "options": GUIDE_ANSWERS},
            {"id": "high_force", "label": "¿La tarea exige esfuerzo físico importante según lo observado por el inspector?",
             "options": GUIDE_ANSWERS},
            {"id": "forced_posture", "label": "¿Se mantiene una postura forzada durante la tarea?",
             "options": GUIDE_ANSWERS},
        ],
    },
    {
        "id": "orden_aseo",
        "name": "Orden y aseo",
        "default_task": "Circulación y permanencia en el área",
        "questions": [
            {"id": "obstructed_route", "label": "¿Hay objetos que obstruyen la ruta de circulación?",
             "options": GUIDE_ANSWERS},
            {"id": "wet_floor", "label": "¿Se observa el piso mojado o resbaloso?",
             "options": GUIDE_ANSWERS},
            {"id": "unstable_storage", "label": "¿Se observan materiales almacenados de forma inestable?",
             "options": GUIDE_ANSWERS},
        ],
    },
    {
        "id": "sustancias_quimicas",
        "name": "Sustancias químicas",
        "default_task": "Almacenamiento o manipulación de sustancias químicas",
        "questions": [
            {"id": "unlabelled_container", "label": "¿Hay recipientes sin rótulo legible?",
             "options": GUIDE_ANSWERS},
            {"id": "chemical_leak", "label": "¿Se observa fuga, derrame o envase deteriorado?",
             "options": GUIDE_ANSWERS},
            {"id": "chemical_use", "label": "¿La tarea implica manipular una sustancia química?",
             "options": GUIDE_ANSWERS},
        ],
    },
    {
        "id": "desplazamientos",
        "name": "Desplazamientos",
        "default_task": "Desplazamiento peatonal por el área",
        "questions": [
            {"id": "shared_traffic", "label": "¿Peatones y vehículos comparten la ruta de circulación?",
             "options": GUIDE_ANSWERS},
            {"id": "uneven_route", "label": "¿La ruta presenta desniveles, huecos u obstáculos?",
             "options": GUIDE_ANSWERS},
            {"id": "poor_visibility", "label": "¿La iluminación o visibilidad de la ruta es deficiente según lo observado?",
             "options": GUIDE_ANSWERS},
        ],
    },
    {
        "id": "otra_actividad",
        "name": "Otra actividad",
        "default_task": "Actividad descrita por el inspector",
        "questions": [],
    },
]

# Reglas deterministas: se activan solo cuando las respuestas explícitas coinciden con "when".
# Una respuesta no verificable se registra como pendiente y nunca se interpreta como ausencia.
GUIDE_RULES = [
    {
        "id": "ladder-portable-uneven-support",
        "activity_id": "escaleras_superficies_elevadas",
        "when": [{"question_id": "access_type", "values": ["Escalera portátil"]},
                 {"question_id": "support_surface", "values": ["Irregular o inestable"]}],
        "category": "Condiciones de seguridad", "subcategory": "Trabajo en alturas",
        "hazard": "Caída de personas a distinto nivel",
        "effects": "Fracturas, traumatismo craneoencefálico o lesiones graves.",
        "verify": "Altura medida, estabilidad del apoyo, estado del acceso, protecciones y método seguro definido por personal competente.",
        "engineering": "Priorizar una plataforma estable con protección colectiva cuando sea viable.",
        "admin": "Inspeccionar el acceso y definir el procedimiento y rescate con personal competente.",
        "ppe": "Definir EPP contra caídas según evaluación competente.",
    },
    {
        "id": "ladder-visible-damage",
        "activity_id": "escaleras_superficies_elevadas",
        "when": [{"question_id": "visible_damage", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Trabajo en alturas",
        "hazard": "Caída de personas a distinto nivel",
        "effects": "Fracturas, traumatismo craneoencefálico o lesiones graves.",
        "verify": "Identificar el daño, retirar el equipo de servicio si corresponde y comprobar altura y controles aplicables.",
        "admin": "Inspeccionar y retirar de servicio los equipos defectuosos conforme al procedimiento.",
    },
    {
        "id": "unguarded-moving-parts",
        "activity_id": "herramientas_maquinaria",
        "when": [{"question_id": "unguarded_parts", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Mecánico",
        "hazard": "Atrapamiento por partes móviles sin protección",
        "effects": "Cortes, atrapamiento, aplastamiento o amputación.",
        "verify": "Guardas, enclavamientos, parada de emergencia y controles de energía peligrosa.",
        "engineering": "Instalar guardas y enclavamientos adecuados al equipo.",
        "admin": "Definir inspección, mantenimiento y control de energías peligrosas.",
        "ppe": "Seleccionar EPP según evaluación de la tarea; no sustituye las guardas.",
    },
    {
        "id": "damaged-tool",
        "activity_id": "herramientas_maquinaria",
        "when": [{"question_id": "damaged_tool", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Mecánico",
        "hazard": "Corte o proyección de partículas por herramienta deteriorada",
        "effects": "Heridas, lesiones oculares o golpes.",
        "verify": "Tipo y estado de herramienta, accesorios, resguardos y forma de uso.",
        "replace": "Reemplazar la herramienta o accesorio deteriorado por uno compatible.",
        "engineering": "Usar resguardos y pantallas adecuados cuando aplique.",
        "admin": "Retirar de servicio e inspeccionar antes de usar.",
        "ppe": "Usar protección ocular o facial definida para la tarea.",
    },
    {
        "id": "noise-source",
        "activity_id": "herramientas_maquinaria",
        "when": [{"question_id": "noise_source", "values": ["Sí"]}],
        "category": "Físico", "subcategory": "Ruido (impacto, intermitente, continuo)",
        "hazard": "Exposición a ruido de herramientas o maquinaria",
        "effects": "Hipoacusia, fatiga o dificultad de comunicación.",
        "verify": "Medir niveles de ruido y tiempo de exposición; no estimar niveles por la imagen o la respuesta.",
        "engineering": "Evaluar mantenimiento, aislamiento o encerramiento acústico de la fuente.",
        "admin": "Realizar medición higiénica y aplicar el programa de conservación auditiva.",
        "ppe": "Seleccionar protección auditiva después de la evaluación.",
    },
    {
        "id": "damaged-electrical-components",
        "activity_id": "electricidad",
        "when": [{"question_id": "damaged_insulation", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Eléctrico",
        "hazard": "Contacto eléctrico por componentes deteriorados",
        "effects": "Quemaduras, choque eléctrico o electrocución.",
        "verify": "Estado de aislamiento, protecciones, puesta a tierra y verificación por personal calificado.",
        "eliminate": "Desenergizar y retirar de servicio el componente deteriorado mediante personal autorizado.",
        "engineering": "Restablecer aislamiento y protecciones conforme al diseño eléctrico.",
        "admin": "Restringir el acceso y gestionar reparación por personal competente.",
        "ppe": "Definir EPP eléctrico según evaluación y procedimiento autorizado.",
    },
    {
        "id": "unverified-deenergization",
        "activity_id": "electricidad",
        "when": [{"question_id": "energized_work", "values": ["No"]}],
        "category": "Condiciones de seguridad", "subcategory": "Eléctrico",
        "hazard": "Contacto eléctrico durante intervención sin desenergización verificada",
        "effects": "Quemaduras, choque eléctrico o electrocución.",
        "verify": "Confirmar aislamiento, bloqueo, etiquetado y ausencia de tensión por personal autorizado.",
        "eliminate": "Evitar la intervención hasta que personal autorizado controle y verifique las fuentes de energía.",
        "admin": "Aplicar procedimiento de bloqueo y verificación de ausencia de tensión.",
    },
    {
        "id": "overloaded-outlet",
        "activity_id": "electricidad",
        "when": [{"question_id": "overloaded_outlet", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Eléctrico",
        "hazard": "Sobrecarga de tomas o extensiones",
        "effects": "Sobrecalentamiento, incendio o choque eléctrico.",
        "verify": "Carga conectada, capacidad del circuito y protecciones por personal calificado.",
        "eliminate": "Retirar conexiones en cadena o extensiones no requeridas.",
        "engineering": "Adecuar circuitos y protecciones a la carga por personal calificado.",
        "admin": "Inspeccionar instalaciones y evitar conexiones múltiples no autorizadas.",
    },
    {
        "id": "manual-load-handling",
        "activity_id": "manipulacion_cargas",
        "when": [{"question_id": "manual_handling", "values": ["Sí"]}],
        "category": "Biomecánico", "subcategory": "Manipulación manual de cargas",
        "hazard": "Esfuerzo por manipulación manual de cargas",
        "effects": "Dolor lumbar y lesiones musculoesqueléticas.",
        "verify": "Peso real, frecuencia, distancias, alturas de manipulación y ayudas disponibles.",
        "eliminate": "Eliminar la manipulación manual cuando el proceso lo permita.",
        "replace": "Fraccionar o reducir la carga cuando sea técnicamente viable.",
        "engineering": "Usar ayudas mecánicas y adecuar alturas de trabajo.",
        "admin": "Evaluar la tarea y organizar pausas y rotación cuando corresponda.",
    },
    {
        "id": "high-force-load",
        "activity_id": "manipulacion_cargas",
        "when": [{"question_id": "high_force", "values": ["Sí"]}],
        "category": "Biomecánico", "subcategory": "Esfuerzo",
        "hazard": "Esfuerzo físico elevado durante la tarea",
        "effects": "Fatiga y trastornos musculoesqueléticos.",
        "verify": "Fuerza requerida, duración, frecuencia y recuperación; evaluar la tarea en campo.",
        "engineering": "Rediseñar el puesto o incorporar ayudas mecánicas.",
        "admin": "Evaluar carga física, pausas y organización de la tarea.",
    },
    {
        "id": "forced-posture",
        "activity_id": "manipulacion_cargas",
        "when": [{"question_id": "forced_posture", "values": ["Sí"]}],
        "category": "Biomecánico", "subcategory": "Postura (prolongada, forzada, antigravitacional)",
        "hazard": "Postura forzada durante la tarea",
        "effects": "Dolor y trastornos musculoesqueléticos.",
        "verify": "Postura, duración, frecuencia, alcances y posibilidad de ajuste del puesto.",
        "engineering": "Ajustar puesto, herramientas y alturas de trabajo.",
        "admin": "Evaluar la tarea y alternar posturas cuando sea viable.",
    },
    {
        "id": "obstructed-route",
        "activity_id": "orden_aseo",
        "when": [{"question_id": "obstructed_route", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Locativo",
        "hazard": "Caída de personas al mismo nivel por obstrucción de la ruta",
        "effects": "Contusiones, esguinces o fracturas.",
        "verify": "Ubicación de obstáculos, ancho de circulación, iluminación y rutas alternativas.",
        "eliminate": "Retirar obstáculos y mantener despejadas las rutas.",
        "engineering": "Delimitar rutas y disponer almacenamiento que no invada la circulación.",
        "admin": "Aplicar programa de orden y aseo e inspecciones periódicas.",
    },
    {
        "id": "wet-floor",
        "activity_id": "orden_aseo",
        "when": [{"question_id": "wet_floor", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Locativo",
        "hazard": "Caída de personas al mismo nivel por piso mojado o resbaloso",
        "effects": "Contusiones, esguinces o fracturas.",
        "verify": "Origen de humedad, drenaje, señalización y condición antideslizante del piso.",
        "eliminate": "Controlar la fuente de humedad y retirar el líquido.",
        "engineering": "Mejorar drenaje y superficie antideslizante cuando aplique.",
        "admin": "Señalizar temporalmente y mantener el área.",
        "ppe": "Usar calzado apropiado según evaluación.",
    },
    {
        "id": "unstable-storage",
        "activity_id": "orden_aseo",
        "when": [{"question_id": "unstable_storage", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Locativo",
        "hazard": "Caída de objetos por almacenamiento inestable",
        "effects": "Golpes, atrapamiento o aplastamiento.",
        "verify": "Estabilidad, capacidad y estado de estantes y materiales almacenados.",
        "eliminate": "Retirar materiales inestables o innecesarios.",
        "engineering": "Asegurar estanterías y disponer contención cuando sea aplicable.",
        "admin": "Definir límites de carga y realizar inspecciones de almacenamiento.",
    },
    {
        "id": "unlabelled-chemical",
        "activity_id": "sustancias_quimicas",
        "when": [{"question_id": "unlabelled_container", "values": ["Sí"]}],
        "category": "Químico", "subcategory": "Líquidos (nieblas y rocíos)",
        "hazard": "Exposición a sustancia química sin identificación legible",
        "effects": "Irritación, intoxicación o quemaduras, según la sustancia y la vía de exposición.",
        "verify": "Identidad, ficha de datos de seguridad, peligros SGA, compatibilidad y controles requeridos.",
        "eliminate": "Retirar recipientes no identificados según procedimiento seguro.",
        "replace": "Evaluar una sustancia de menor peligrosidad si el proceso lo permite.",
        "engineering": "Usar contención y almacenamiento compatibles con el producto identificado.",
        "admin": "Identificar y rotular según SGA; mantener fichas de seguridad accesibles.",
        "ppe": "Seleccionar EPP solo después de identificar la sustancia y evaluar la tarea.",
    },
    {
        "id": "chemical-leak",
        "activity_id": "sustancias_quimicas",
        "when": [{"question_id": "chemical_leak", "values": ["Sí"]}],
        "category": "Químico", "subcategory": "Líquidos (nieblas y rocíos)",
        "hazard": "Exposición a sustancia química por fuga o derrame",
        "effects": "Irritación, intoxicación o quemaduras, según el producto y la exposición.",
        "verify": "Identificar producto, cantidad mediante medición apropiada, ficha de seguridad y procedimiento de respuesta.",
        "eliminate": "Detener la fuente solo si puede hacerse según el procedimiento y sin exponerse.",
        "engineering": "Usar contención secundaria y ventilación según la sustancia identificada.",
        "admin": "Aislar y gestionar la respuesta conforme al plan de emergencias y ficha de seguridad.",
        "ppe": "Definir EPP según la sustancia identificada y la evaluación competente.",
    },
    {
        "id": "chemical-handling",
        "activity_id": "sustancias_quimicas",
        "when": [{"question_id": "chemical_use", "values": ["Sí"]}],
        "category": "Químico", "subcategory": "Líquidos (nieblas y rocíos)",
        "hazard": "Contacto o inhalación durante manipulación de sustancias químicas",
        "effects": "Irritación, sensibilización u otros efectos según el producto.",
        "verify": "Identificar sustancia, vías de exposición, ficha de seguridad y controles requeridos.",
        "replace": "Evaluar sustitución por una sustancia menos peligrosa.",
        "engineering": "Usar sistemas cerrados o extracción localizada cuando aplique.",
        "admin": "Mantener inventario, fichas de seguridad y procedimientos de manipulación.",
        "ppe": "Seleccionar EPP según ficha de seguridad y evaluación de la tarea.",
    },
    {
        "id": "shared-traffic-route",
        "activity_id": "desplazamientos",
        "when": [{"question_id": "shared_traffic", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Accidentes de tránsito",
        "hazard": "Atropellamiento o colisión en ruta compartida",
        "effects": "Traumatismos graves o muerte.",
        "verify": "Separación de rutas, flujo, señalización, visibilidad y controles de velocidad definidos por la organización.",
        "eliminate": "Separar los flujos peatonales y vehiculares cuando sea posible.",
        "engineering": "Instalar barreras, cruces seguros y demarcación.",
        "admin": "Definir rutas, señalización y control de tránsito interno.",
        "ppe": "Usar prendas de alta visibilidad cuando la evaluación lo determine.",
    },
    {
        "id": "uneven-walking-route",
        "activity_id": "desplazamientos",
        "when": [{"question_id": "uneven_route", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Locativo",
        "hazard": "Caída de personas al mismo nivel durante el desplazamiento",
        "effects": "Contusiones, esguinces o fracturas.",
        "verify": "Ubicación y estado de desniveles, huecos, obstáculos e iluminación.",
        "eliminate": "Retirar obstáculos y reparar la condición cuando sea posible.",
        "engineering": "Nivelar, reparar o delimitar la ruta afectada.",
        "admin": "Señalizar temporalmente e inspeccionar las rutas.",
    },
    {
        "id": "poor-route-visibility",
        "activity_id": "desplazamientos",
        "when": [{"question_id": "poor_visibility", "values": ["Sí"]}],
        "category": "Condiciones de seguridad", "subcategory": "Locativo",
        "hazard": "Caída de personas al mismo nivel por visibilidad insuficiente",
        "effects": "Tropiezos, contusiones, esguinces o fracturas.",
        "verify": "Medir iluminación en la ruta y revisar obstáculos, contrastes y señalización.",
        "engineering": "Mejorar iluminación y demarcación según evaluación del área.",
        "admin": "Reportar puntos críticos e inspeccionar recorridos.",
    },
]


def evaluate_guide(activity_id, answers, task=""):
    """Evalúa respuestas explícitas del inspector; nunca interpreta imágenes ni estima exposición."""
    if not isinstance(task, str):
        raise ValueError("La tarea debe ser texto.")
    task = task.strip()[:2500]
    activity = next((item for item in GUIDE_ACTIVITIES if item["id"] == activity_id), None)
    if activity is None:
        raise ValueError("Selecciona una actividad válida.")
    if not isinstance(answers, dict):
        raise ValueError("Las respuestas de la guía no tienen un formato válido.")
    questions = {question["id"]: question for question in activity["questions"]}
    normalized = {}
    for key, value in answers.items():
        if key not in questions:
            raise ValueError("La guía recibió una pregunta desconocida.")
        if not isinstance(value, str) or len(value) > 250:
            raise ValueError("Revisa las respuestas de la guía.")
        question = questions[key]
        value = value.strip()
        if value and question.get("options") and value not in question["options"]:
            raise ValueError("Selecciona una respuesta disponible para cada observación.")
        if value and question.get("type") == "number":
            try:
                measured = float(value.replace(",", "."))
            except ValueError as exc:
                raise ValueError("Escribe una medida válida en metros.") from exc
            if not 0 <= measured <= 1000:
                raise ValueError("La medida debe estar entre 0 y 1000 metros.")
        normalized[key] = value

    # Las respuestas inciertas se conservan aparte para que el revisor las compruebe en terreno.
    pending = [
        {"question_id": key, "question": questions[key]["label"],
         "answer": value, "status": "Por verificar"}
        for key, value in normalized.items() if value == "No se puede verificar"
    ]
    # Agrupa reglas activadas que describen el mismo peligro para evitar tarjetas duplicadas.
    grouped = {}
    for rule in GUIDE_RULES:
        if rule["activity_id"] != activity_id:
            continue
        if not all(normalized.get(condition["question_id"]) in condition["values"]
                   for condition in rule["when"]):
            continue
        reasons = [
            f'{questions[condition["question_id"]]["label"]}: {normalized[condition["question_id"]]}'
            for condition in rule["when"]
        ]
        key = (rule["hazard"].casefold(), task.strip().casefold())
        if key not in grouped:
            row = {
                "activity": activity["name"],
                "task": task.strip() or activity["default_task"],
                "category": rule["category"],
                "subcategory": rule["subcategory"],
                "hazard": rule["hazard"],
                "evidence": "",
                "basis": "Respuestas del inspector (guía local)",
                "answers": "",
                "origin": "Sugerencia del catálogo local",
                "effects": rule["effects"],
                "verify": rule["verify"],
                "eliminate": rule.get("eliminate", ""),
                "replace": rule.get("replace", ""),
                "engineering": rule.get("engineering", ""),
                "admin": rule.get("admin", ""),
                "ppe": rule.get("ppe", ""),
                "status": "Pendiente de revisión",
                "rule_ids": [],
            }
            if activity_id == "escaleras_superficies_elevadas" and normalized.get("height_m"):
                row["height"] = normalized["height_m"]
            grouped[key] = row
        else:
            row = grouped[key]
            row["verify"] += " " + rule["verify"]
            for control in ("eliminate", "replace", "engineering", "admin", "ppe"):
                addition = rule.get(control, "")
                if addition and addition not in row[control]:
                    row[control] = " ".join(filter(None, (row[control], addition)))
        grouped[key]["evidence"] = " · ".join(filter(None, (grouped[key]["evidence"], *reasons)))
        grouped[key]["answers"] = " · ".join(filter(None, (grouped[key]["answers"], *reasons)))
        grouped[key]["rule_ids"].append(rule["id"])

    for row in grouped.values():
        if pending:
            outstanding = "; ".join(f'{item["question"]}: {item["answer"]}' for item in pending)
            row["verify"] = f'{row["verify"]} Por verificar: {outstanding}'
    return {
        "activity": activity["name"],
        "rows": list(grouped.values()),
        "pending_checks": pending,
        "message": "" if grouped else "No se generaron sugerencias con las respuestas registradas",
    }


def answer_local_chat(activity_id, answers, question, task=""):
    """Responde con la guía y el catálogo local, sin interpretar fotos ni llamar servicios externos."""
    if not isinstance(question, str) or not question.strip() or len(question) > 1000:
        raise ValueError("Escribe una pregunta de hasta 1000 caracteres.")
    evaluation = evaluate_guide(activity_id, answers, task)
    activity = next(item for item in GUIDE_ACTIVITIES if item["id"] == activity_id)
    normalized = "".join(
        char for char in unicodedata.normalize("NFKD", question.casefold())
        if not unicodedata.combining(char)
    )
    normalized = re.sub(r"[^a-z0-9 ]", " ", normalized)
    words = set(normalized.split())
    rows = evaluation["rows"]
    unanswered = [
        item["label"] for item in activity["questions"]
        if not (answers or {}).get(item["id"], "").strip()
    ]

    # Estas ayudas preparan escenarios posibles y preguntas faltantes para las respuestas del chat.
    def rule_scenarios():
        scenarios = []
        labels = {item["id"]: item["label"] for item in activity["questions"]}
        for rule in GUIDE_RULES:
            if rule["activity_id"] != activity_id:
                continue
            conditions = [
                f'{labels[condition["question_id"]].rstrip("?")}: {", ".join(condition["values"])}'
                for condition in rule["when"]
            ]
            scenarios.append(f'{rule["hazard"]} (si {"; ".join(conditions)})')
        return scenarios

    def open_observations():
        if not unanswered:
            return ""
        return " Observaciones por responder: " + "; ".join(unanswered[:5]) + "."

    # Clasifica la intención con palabras clave; la respuesta se basa solo en datos locales.
    if any(term in normalized for term in ("foto", "imagen", "analiza", "ves", "ver la imagen")):
        reply = (
            "El asistente local no puede ver ni interpretar fotos. Sí puede responder con las observaciones "
            "que registres y las reglas SST guardadas en la aplicación. Para analizar imágenes puedes usar "
            "Gemini si lo autorizas."
        )
    elif "ipvr" in normalized or words.intersection({"nd", "ne", "nc", "np", "nr"}) or \
            "nivel de riesgo" in normalized:
        reply = (
            "IPVR significa Identificación de Peligros, Evaluación y Valoración de Riesgos. El revisor autorizado "
            "confirma ND, NE y NC en campo; el sistema calcula NP = ND × NE y NR = NP × NC. El asistente local "
            "no asigna valores ni determina un nivel de riesgo."
        )
    elif any(term in normalized for term in ("control", "medida", "epp", "proteccion", "proteger")):
        if rows:
            parts = []
            for row in rows:
                controls = [
                    f"{label}: {row[key]}" for key, label in (
                        ("eliminate", "Eliminación"), ("replace", "Sustitución"),
                        ("engineering", "Ingeniería"), ("admin", "Administrativo"), ("ppe", "EPP")
                    ) if row.get(key)
                ]
                parts.append(f'{row["hazard"]}: {"; ".join(controls) or "Definir controles con el responsable SST."}')
            reply = "Controles posibles de las reglas activadas (deben revisarse en campo): " + " ".join(parts)
        else:
            reply = (
                "Aún no hay una regla activada para proponer controles específicos. Responde las observaciones "
                "de la actividad; las opciones se organizan desde eliminación, sustitución e ingeniería hasta "
                "controles administrativos y EPP. El EPP no reemplaza controles de mayor jerarquía."
            ) + open_observations()
    elif any(term in normalized for term in (
            "verificar", "revisar", "comprobar", "pendiente", "medir",
            "altura medida", "que altura", "cuanta altura")):
        pending = [
            f'{item["question"]}: {item["answer"]} (Por verificar)'
            for item in evaluation["pending_checks"]
        ]
        pending.extend(
            f'{row["hazard"]}: {row["verify"]}' for row in rows if row.get("verify")
        )
        reply = (
            "Verifica en campo las condiciones antes de cerrar la inspección. " +
            (" ".join(pending) if pending else "No hay verificaciones marcadas; revisa las preguntas de la actividad.")
        ) + open_observations()
        if "altura" in normalized and not (answers or {}).get("height_m"):
            reply += " Registra la altura solo si fue medida; no la estimes a partir de una foto."
    elif any(term in normalized for term in ("efecto", "lesion", "consecuencia", "daño")):
        if rows:
            reply = "Efectos posibles para revisar: " + " ".join(
                f'{row["hazard"]}: {row["effects"]}' for row in rows if row.get("effects")
            )
        else:
            reply = (
                "No hay un peligro sugerido por las respuestas actuales para asociarle efectos. "
                "Esto no significa que la actividad sea segura."
            ) + open_observations()
    elif any(term in normalized for term in ("peligro", "riesgo", "hallazgo", "amenaza")):
        if rows:
            reply = "Las respuestas activaron estas sugerencias, pendientes de revisión: " + " ".join(
                f'{row["hazard"]} ({row["evidence"]})' for row in rows
            )
        else:
            scenarios = rule_scenarios()
            reply = (
                "Con las respuestas actuales no se activó una regla; eso no demuestra que la actividad sea segura. "
            )
            if scenarios:
                reply += "La guía contempla, entre otros, estos escenarios: " + "; ".join(scenarios[:5]) + "."
            else:
                reply += "Para otra actividad, consulta el catálogo general y registra el peligro observado."
            reply += open_observations()
    elif any(term in normalized for term in ("categoria", "clasificacion", "tipo de peligro")):
        reply = "El catálogo usa las clasificaciones GTC 45: " + ", ".join(CATEGORY_NAMES) + "."
    else:
        reply = (
            f"Estoy en modo local para «{activity['name']}». Puedo consultar peligros sugeridos, efectos, "
            "controles y verificaciones usando las respuestas registradas. No interpreto fotos ni concluyo "
            "que el área sea segura."
        )
        if rows:
            reply += " Hallazgos sugeridos: " + "; ".join(row["hazard"] for row in rows) + "."
        reply += open_observations()

    return {"reply": reply, "rows": rows, "pending_checks": evaluation["pending_checks"]}


def public():
    """Datos del catálogo que consume la interfaz."""
    return {
        "categories": CATEGORIES,
        "templates": TEMPLATES,
        "guide": {"activities": GUIDE_ACTIVITIES},
        "basis": list(BASIS),
        "acceptability": ACCEPTABILITY,
        "intervention": INTERVENTION,
        "scales": SCALES,
    }
