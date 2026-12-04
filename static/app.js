"use strict";

/* ---------- Instalación PWA: guarda el evento del navegador y muestra la opción disponible ---------- */
let installPrompt = null;
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  installPrompt = event;
  const installButton = $("installApp");
  if (installButton) installButton.hidden = false;
});
window.addEventListener("appinstalled", () => {
  installPrompt = null;
  const installButton = $("installApp");
  if (installButton) installButton.hidden = true;
});
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/static/service-worker.js?v=16"));
}
const iosDevice = /iPad|iPhone|iPod/.test(navigator.userAgent);
const standaloneMode = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
if (iosDevice && !standaloneMode) {
  window.addEventListener("load", () => {
    const installButton = $("installApp");
    if (installButton) installButton.hidden = false;
  });
}

/* ---------- Estado de sesión, formularios, roles y etiquetas compartidas por las pantallas ---------- */
const $ = (id) => document.getElementById(id);
const view = $("view");
let csrf = document.querySelector('meta[name="csrf"]').content;
let config, cases = [], draft = null, page = "home", dirty = false;
let scanState = {
  step: 1, activity_id: "", context: {office: "", process: "", area: "", context: ""},
  answers: {}, photos: [], rows: [], pending_checks: [], evaluated_answers: null,
  vision_report: "", assistantChat: [], visionBusy: false,
  suggestionMessage: "", savedId: ""
};
const catalogState = {category: "", tab: "types"};
const pending = "Pendiente de revisión";
const validated = "Validado en campo";
const groups = {
  "Identificación y evidencia": ["activity","task","routine","category","subcategory","hazard","evidence","answers","origin","basis","effects","verify"],
  "Controles existentes y personas expuestas": ["source","medium","worker","exposed","worst","legal"],
  "Trabajo en alturas": ["height","access","aggravants","documents"],
  "Intervención propuesta": ["eliminate","replace","engineering","admin","ppe","owner","due","follow"],
  "Valoración de campo": ["nd","ne","nc","accept","status"],
};
const options = {
  routine:["Sí","No","Por confirmar"], nd:["2","6","10","Bajo"], ne:["1","2","3","4"],
  nc:["10","25","60","100"], status:[pending, validated],
};
const contextFields = {office:"Sede",process:"Proceso",area:"Área",context:"Descripción de la tarea y condiciones"};
const actionFields = {hazard:"Peligro",measure:"Medida",responsible:"Responsable",due:"Fecha objetivo",state:"Estado",evidence:"Referencia o descripción de la evidencia",recheck:"Reevaluación y próximos pasos",new_nd:"ND posterior",new_ne:"NE posterior",new_nc:"NC posterior"};
const controlLabels = {eliminate:"Eliminación",replace:"Sustitución",engineering:"Ingeniería",admin:"Administrativos",ppe:"EPP"};

// Trazos SVG reutilizables para categorías, cámara, ayuda y avisos.
const ICONS = {
  biologico:"M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1",
  fisico:"M2 12c2-6 4-6 6 0s4 6 6 0 4-6 6 0",
  quimico:"M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M8 15h8",
  psicosocial:"M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  biomecanico:"M12 4a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM12 8v6M12 14l-4 6M12 14l4 6M7 10h10",
  seguridad:"M12 3 2 20h20L12 3zM12 10v4M12 17v.5",
  naturales:"M3 20l6-11 4 6 3-4 5 9H3z",
  camera:"M4 8h3l1.5-2h7L17 8h3v11H4zM12 11.5a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  gallery:"M4 5h16v14H4zM5 16l4-4 3 3 2-2 5 5M9 9h.01",
  alert:"M12 3 2 20h20L12 3zM12 10v4M12 17v.5",
  info:"M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8v.01",
  sparkles:"M12 3l1.5 4.5L18 9l-4.5 1.5L12 15l-1.5-4.5L6 9l4.5-1.5L12 3zM19 14l.8 2.2L22 17l-2.2.8L19 20l-.8-2.2L16 17l2.2-.8L19 14zM5 14l.6 1.4L7 16l-1.4.6L5 18l-.6-1.4L3 16l1.4-.6L5 14z",
};
const SVG_NS = "http://www.w3.org/2000/svg";
function icon(name, className) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  if (className) svg.setAttribute("class", className);
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("d", ICONS[name] || "");
  svg.append(path);
  return svg;
}

const togglePassword = $("togglePassword");
if (togglePassword) {
  togglePassword.onclick = () => {
    const password = document.querySelector("#loginForm input[name=password]");
    const show = password.type === "password";
    password.type = show ? "text" : "password";
    togglePassword.setAttribute("aria-pressed", String(show));
    togglePassword.setAttribute("aria-label", show ? "Ocultar contraseña" : "Mostrar contraseña");
  };
}

/* ---------- Constructores de interfaz: crean elementos sin insertar texto HTML sin validar ---------- */
function node(tag, text, className) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (className) n.className = className;
  return n;
}
function container(className, ...children) {
  const n = node("div", null, className);
  n.append(...children);
  return n;
}
function button(text, run, primary = false) {
  const b = node("button", text, primary ? "primary" : "");
  b.type = "button";
  b.onclick = () => lock(b, run);
  return b;
}
function link(text, href) {
  const n = node("a", text, "action");
  n.href = href;
  return n;
}
function notify(text, kind) {
  const m = $("message");
  m.textContent = text;
  m.className = kind || "";
  if (text) m.scrollIntoView({block: "nearest", behavior: "smooth"});
}
async function api(path, data) {
  // Las solicitudes de escritura llevan JSON y el token CSRF; los errores HTTP se propagan a la vista.
  const init = data === undefined ? {} : {
    method:"POST", headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},
    body:JSON.stringify(data)
  };
  const response = await fetch(path, init);
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "La solicitud no se pudo completar.");
    error.status = response.status;
    throw error;
  }
  return result;
}
async function lock(control, run) {
  // Evita envíos repetidos y presenta los errores de una acción en el mensaje global.
  control.disabled = true;
  try { await run(); } catch (error) { notify(error.message, "error"); }
  finally { control.disabled = false; }
}
function field(label, initial, update, {choices, long, type, disabled, hint} = {}) {
  // Crea un control de formulario y comunica cada cambio al estado de la pantalla que lo usa.
  const wrap = node("label", label);
  const input = node(choices ? "select" : long ? "textarea" : "input");
  if (choices) {
    const list = initial && !choices.includes(initial) ? [...choices, initial] : choices;
    for (const value of ["", ...list]) input.add(new Option(value || "Seleccionar", value));
  }
  if (type) input.type = type;
  input.value = initial ?? "";
  input.disabled = Boolean(disabled);
  input.maxLength = 2500;
  input.addEventListener("input", () => update(input.value));
  wrap.append(input);
  if (hint) wrap.append(node("small", hint, "field-hint"));
  return wrap;
}
function values(obj, key, value) { obj[key] = value; dirty = true; }
function heading(title, actions = [], sub = "", kicker = "Módulo operativo") {
  const titleBlock = container("heading-title",
    node("span", kicker.toUpperCase(), "heading-kicker"),
    node("h1", title), ...(sub ? [node("p", sub, "heading-sub")] : []));
  return container("heading", titleBlock, container("heading-actions", ...[].concat(actions)));
}
function empty(title, text, ...actions) {
  return container("empty-state", icon("info"), node("strong", title), node("p", text),
    ...(actions.length ? [container("toolbar", ...actions)] : []));
}
function grid(cols, rows, emptyText = "Todavía no hay registros para mostrar.") {
  const table = node("table");
  const thead = node("thead");
  const tr = node("tr");
  tr.append(...cols.map(x => node("th",x)));
  thead.append(tr);
  const tbody = node("tbody");
  for (const row of rows) {
    const line = node("tr");
    for (const value of row) {
      const cell = node("td");
      cell.append(value instanceof Node ? value : document.createTextNode(value ?? ""));
      line.append(cell);
    }
    tbody.append(line);
  }
  if (!rows.length) {
    const tr = node("tr");
    const td = node("td", emptyText, "table-empty");
    td.colSpan = cols.length;
    tr.append(td); tbody.append(tr);
  }
  table.append(thead,tbody);
  return container("table-wrap",table);
}
function pill(value) { return node("span",value,"pill" + (value === validated ? "" : " pending")); }
function levelBadge(level, text) {
  return node("span", text || `Nivel ${level}`, "level-badge lvl-" + level);
}
function categoryInfo(name) { return config.catalog.categories.find(c => c.name === name); }
function categoryChip(name) {
  const info = categoryInfo(name);
  if (!info) return node("span", name || "Sin clasificar", "cat-chip cat-none");
  const chip = node("span", null, "cat-chip cat-" + info.slug);
  chip.append(icon(info.slug), document.createTextNode(info.name));
  return chip;
}
function canLeave() { return !dirty || confirm("¿Salir del formulario sin guardar los cambios?"); }
function resetGuide() {
  scanState = {
    step: 1, activity_id: "",
    context: {office: "", process: "", area: "", context: ""},
    answers: {}, photos: [], rows: [], pending_checks: [], evaluated_answers: null,
    vision_report: "", assistantChat: [], visionBusy: false,
    suggestionMessage: "", savedId: ""
  };
}

/* ---------- Cálculo GTC 45 en el navegador; debe coincidir con ipvr.score del servidor ---------- */
function risk(row) {
  if (row.nd === "Bajo") return {level:"IV", low:true};
  if (!["2","6","10"].includes(row.nd) || !["1","2","3","4"].includes(row.ne) ||
      !["10","25","60","100"].includes(row.nc)) return null;
  const np = Number(row.nd) * Number(row.ne), nr = np * Number(row.nc);
  const prob = np >= 24 ? "Muy alto" : np >= 10 ? "Alto" : np >= 6 ? "Medio" : "Bajo";
  const level = nr >= 600 ? "I" : nr >= 150 ? "II" : nr >= 40 ? "III" : "IV";
  return {np, nr, prob, level};
}

/* ---------- Navegación entre pantallas y renderizado de la vista activa ---------- */
function startDraft(rows = [], ctx = {}) {
  // Abre el formulario de inspección con los peligros indicados.
  draft = {rows: [...rows], ...Object.fromEntries(Object.entries(ctx).filter(([, v]) => v))};
  dirty = true; page = "edit";
  $("workspaceTitle").textContent = "Registro de inspección";
  render();
  notify(rows.length ? `${rows.length} ${rows.length === 1 ? "peligro agregado" : "peligros agregados"} a una nueva inspección. Revisa los datos y guarda.` : "", "ok");
  window.scrollTo({top: 0});
}
function switchPage(next, item) {
  // Protege cambios sin guardar, prepara el borrador y actualiza el título de la pantalla.
  if (!canLeave()) return;
  if (next === "scan") resetGuide();
  dirty = false; page = next;
  const workspaceTitles = {
    home:"Panel de control",
    scan:"Análisis de fotos e inspección",
    edit:item ? "Registro de inspección" : "Nueva inspección",
    findings:"Hallazgos por revisar",
    matrix:"Matriz de valoración IPVR",
    actions:"Seguimiento de intervención",
    catalog:"Catálogo de peligros GTC 45",
    users:"Administración de acceso"
  };
  if ($("workspaceTitle")) $("workspaceTitle").textContent=workspaceTitles[next] || "Centro operativo SST";
  if (next === "edit") {
    draft = item ? structuredClone(item.data) : {rows:[]};
    if (item) Object.assign(draft,{id:item.id,revision:item.revision});
  } else draft = null;
  notify("");
  render();
  window.scrollTo({top: 0});
}
async function refresh() { cases = await api("/api/cases"); }
function render() {
  // Marca la opción activa y reemplaza el contenido por la pantalla seleccionada.
  for (const b of document.querySelectorAll("[data-view]")) {
    if (b.dataset.view === page) b.setAttribute("aria-current","page");
    else b.removeAttribute("aria-current");
  }
  const screens = {home, scan, edit, findings:() => matrix(true), matrix, actions, catalog, users};
  view.replaceChildren(screens[page]());
}

/* ---------- Panel de control: indicadores, distribución de riesgos y últimas inspecciones ---------- */
function bars(items, total) {
  const holder = container("bars");
  for (const [label, count, cls] of items) {
    const row = container("bar-row");
    const track = container("bar-track");
    const fill = node("i", null, "bar-fill " + (cls || ""));
    fill.style.width = total ? Math.max(count ? 4 : 0, Math.round(count / total * 100)) + "%" : "0%";
    track.append(fill);
    row.append(node("span", label, "bar-label"), track, node("b", count, "bar-count"));
    holder.append(row);
  }
  return holder;
}
function home() {
  const rows = cases.flatMap(item => item.data.rows);
  const measures = cases.flatMap(item => item.data.actions || []);
  const today = new Date().toLocaleDateString("sv-SE");
  const open = measures.filter(m => m.state !== "Completada");
  const overdue = open.filter(m => m.due && m.due < today).length;
  const critical = rows.filter(r => ["I", "II"].includes(r.level)).length;
  const metrics = [
    ["Inspecciones", cases.length, "teal"],
    ["Peligros identificados", rows.length, "teal"],
    ["Por revisar", rows.filter(r => r.status === pending).length, "amber"],
    ["Riesgos nivel I y II", critical, "red"],
    ["Medidas abiertas", open.length, "orange"],
    ["Medidas vencidas", overdue, "red"],
  ];
  const steps = [
    ["1", "Registra evidencia", "Toma o sube hasta dos fotos; también puedes continuar sin foto.", "scan"],
    ["2", "Responde la guía", "Las preguntas corresponden a la actividad informada.", "scan"],
    ["3", "Valora el riesgo", "El revisor confirma ND, NE y NC en campo.", "matrix"],
    ["4", "Interviene y verifica", "Asigna medidas, responsable y fecha; registra la evidencia.", "actions"],
  ];
  const levelCounts = ["I", "II", "III", "IV"].map(l => [`Nivel ${l}`, rows.filter(r => r.level === l).length, "lvl-" + l]);
  const unrated = rows.filter(r => !r.level).length;
  const categoryCounts = config.catalog.categories.map(c => [c.name, rows.filter(r => r.category === c.name).length, "cat-" + c.slug]);
  const uncategorized = rows.filter(r => !categoryInfo(r.category)).length;
  if (uncategorized) categoryCounts.push(["Sin clasificar", uncategorized, "cat-none"]);

  const hero = container("hero surface",
    container("hero-copy",
      node("span", "EVALUACIÓN GUIADA EN CAMPO", "heading-kicker"),
      node("h2", "Analiza fotos y revisa posibles peligros"),
      node("p", "La IA puede completar un borrador a partir de tus fotos. Las sugerencias son preliminares y todo hallazgo queda pendiente de revisión SST."),
      container("toolbar", button("Crear inspección desde una foto", () => switchPage("scan"), true),
        button("Ver catálogo de peligros", () => switchPage("catalog")))),
    container("hero-steps", ...steps.map(([n, title, text, target]) => {
      const b = node("button", null, "step-card");
      b.type = "button";
      b.append(node("b", n), container("", node("strong", title), node("small", text)));
      b.onclick = () => switchPage(target);
      return b;
    })));

  return container("",
    heading("Panel de control", [button("Nueva inspección", () => switchPage("edit"), true)],
      "Resumen del estado de inspecciones, riesgos y medidas de intervención.", "Prevencionistas SST"),
    hero,
    container("grid metrics", ...metrics.map(([label, count, tone]) =>
      container("surface metric tone-" + tone, node("small", label), node("strong", count)))),
    container("grid two",
      container("surface", node("h2", "Peligros por nivel de riesgo"),
        node("p", "Valoración confirmada según GTC 45.", "subtle"), bars(levelCounts, rows.length),
        ...(unrated ? [node("p", `${unrated} sin valorar todavía.`, "subtle")] : [])),
      container("surface", node("h2", "Peligros por tipo"),
        node("p", "Clasificación de peligros GTC 45.", "subtle"), bars(categoryCounts, rows.length))),
    container("surface", container("heading compact", node("h2", "Inspecciones recientes"), link("Exportar Excel", "/exportar")),
      grid(["Sede","Área","Proceso","Peligros","Actualización",""], cases.slice(0, 12).map(item => [
        item.data.office || "—", item.data.area, item.data.process, item.data.rows.length,
        new Date(item.updated).toLocaleDateString("es-CO"),
        button("Abrir", () => switchPage("edit", item))
      ]), "Aún no hay inspecciones. Comienza con la guía o crea una inspección.")));
}

/* ---------- Preparación de fotos: valida formato y tamaño y genera JPEG reducido ---------- */
async function imageJPEG(file, crop = {}) {
  if (file.size > 10_000_000) throw new Error("Cada foto debe pesar menos de 10 MB.");
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
    throw new Error("Usa imágenes JPEG, PNG o WEBP.");
  }
  const bitmap = await createImageBitmap(file);
  try {
    if (bitmap.width * bitmap.height > 30_000_000) throw new Error("La foto supera 30 megapíxeles.");
    const x = bitmap.width * (crop.left || 0) / 100;
    const y = bitmap.height * (crop.top || 0) / 100;
    const width = bitmap.width - x - bitmap.width * (crop.right || 0) / 100;
    const height = bitmap.height - y - bitmap.height * (crop.bottom || 0) / 100;
    if (width < 1 || height < 1) throw new Error("Selecciona un recorte válido.");
    const factor = Math.min(1, 1600 / Math.max(width, height));
    const canvas = node("canvas");
    canvas.width = Math.max(1, Math.round(width * factor));
    canvas.height = Math.max(1, Math.round(height * factor));
    canvas.getContext("2d").drawImage(bitmap, x, y, width, height, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", .88);
  } finally { bitmap.close(); }
}

/* ---------- Asistente por pasos: evidencia, guía, hallazgos sugeridos y guardado ---------- */
function scan() {
  const state = scanState;
  const activities = config.catalog.guide.activities;
  const activity = activities.find(item => item.id === state.activity_id);
  const panel = container("guided-wizard");
  const stages = ["Actividad y fotos", "Análisis visual y guía", "Hallazgos sugeridos", "Guardar inspección"];
  const progress = container("guided-progress");
  stages.forEach((label, index) => {
    const item = container("guided-step" + (state.step === index + 1 ? " current" : state.step > index + 1 ? " complete" : ""));
    item.append(node("b", String(index + 1)), node("span", label));
    progress.append(item);
  });
  panel.append(progress);

  if (state.savedId) {
    const saved = cases.find(item => item.id === state.savedId);
    panel.append(container("surface callout success", icon("info"),
      node("p", "Inspección guardada. Los hallazgos quedaron «Pendiente de revisión» y las respuestas y fotos se asociaron al registro.")),
      container("toolbar", ...(saved ? [button("Abrir inspección", () => switchPage("edit", saved), true)] : []),
        link("Exportar Excel", "/exportar"), button("Volver al panel", () => switchPage("home"))));
    return container("", heading("Inspección guardada", [], "La revisión y la valoración del riesgo corresponden al revisor SST.", "Evaluación guiada"), panel);
  }

  function setAnswer(key, value) {
    state.answers[key] = value;
    state.evaluated_answers = null;
    dirty = true;
  }
  function clearVision() {
    state.vision_report = "";
    state.assistantChat = [];
    state.suggestionMessage = "";
    state.rows = state.rows.filter(row => !["Sugerencia visual IA local", "Sugerencia visual IA (Gemini)"].includes(row.origin));
  }
  function updateContext(key, value) {
    state.context[key] = value;
    dirty = true;
  }
  function activitySelect() {
    const select = node("select");
    select.add(new Option("Selecciona una actividad", ""));
    activities.forEach(item => select.add(new Option(item.name, item.id)));
    select.value = state.activity_id;
    select.onchange = () => {
      state.activity_id = select.value;
      state.answers = {};
      state.pending_checks = [];
      state.evaluated_answers = null;
      state.rows = state.rows.filter(row => !row.rule_ids?.length);
      state.assistantChat = [];
      dirty = true;
      render();
    };
    const wrap = node("label", "Actividad");
    wrap.append(select);
    return wrap;
  }
  function photosPanel() {
    const camera = node("input");
    camera.type = "file";
    camera.accept = "image/jpeg,image/png,image/webp";
    camera.setAttribute("capture", "environment");
    camera.className = "photo-file-input";
    camera.setAttribute("aria-label", "Tomar una foto con la cámara");
    const gallery = node("input");
    gallery.type = "file";
    gallery.accept = "image/jpeg,image/png,image/webp";
    gallery.multiple = true;
    gallery.className = "photo-file-input";
    gallery.setAttribute("aria-label", "Elegir fotos desde el dispositivo");
    const preview = container("photo-preview-grid");
    const status = node("p", state.photos.length ? `${state.photos.length} foto(s) lista(s) como evidencia.` :
      "Sin foto: puedes continuar y se dejará constancia de que falta evidencia.", "photo-status");
    let replace = false;
    async function add(files, replacing) {
      if (!files.length) return;
      if (!files.every(file => ["image/jpeg", "image/png", "image/webp"].includes(file.type))) {
        status.textContent = "Usa imágenes JPEG, PNG o WEBP.";
        status.className = "photo-status error";
        return;
      }
      if ((!replacing && files.length + state.photos.length > 2) || files.length > 2) {
        status.textContent = "Puedes adjuntar máximo dos fotos.";
        status.className = "photo-status error";
        return;
      }
      try {
        const prepared = await Promise.all(files.map(async file => ({name: file.name, data: await imageJPEG(file)})));
        clearVision();
        state.photos = replacing ? prepared : [...state.photos, ...prepared];
        dirty = true;
        status.textContent = `${state.photos.length} foto(s) lista(s) como evidencia.`;
        status.className = "photo-status ready";
        render();
      } catch (error) {
        status.textContent = error.message;
        status.className = "photo-status error";
      }
    }
    camera.onchange = () => { add([...camera.files], false); camera.value = ""; };
    gallery.onchange = () => { add([...gallery.files], replace); gallery.value = ""; replace = false; };
    const cameraButton = button("", () => camera.click(), true);
    cameraButton.classList.add("photo-choice", "photo-choice-camera");
    cameraButton.setAttribute("aria-label", "Tomar una foto con la cámara");
    cameraButton.append(container("photo-choice-icon", icon("camera")),
      container("photo-choice-copy",
        node("strong", "Tomar foto"),
        node("small", "Abrir la cámara del dispositivo")));
    const galleryButton = button("", () => { replace = false; gallery.click(); });
    galleryButton.classList.add("photo-choice", "photo-choice-gallery");
    galleryButton.setAttribute("aria-label", "Elegir fotos desde el dispositivo");
    galleryButton.append(container("photo-choice-icon", icon("gallery")),
      container("photo-choice-copy",
        node("strong", "Elegir desde galería"),
        node("small", "Hasta dos fotos · JPG, PNG o WEBP")));
    const replaceButton = button("Reemplazar fotos", () => { replace = true; gallery.click(); });
    replaceButton.hidden = !state.photos.length;
    state.photos.forEach((photo, index) => {
      const card = container("photo-preview-card");
      const image = node("img", null, "preview");
      image.alt = `Evidencia fotográfica ${index + 1}`;
      image.src = photo.data;
      card.append(image, node("small", photo.name),
        button("Retirar foto", () => {clearVision(); state.photos.splice(index, 1); dirty = true; render();}));
      preview.append(card);
    });
    return container("surface photo-panel",
      container("photo-panel-heading",
        container("photo-panel-title",
          node("h2", "Evidencia fotográfica"),
          node("p", config.gemini
            ? "Toma una foto o selecciona imágenes para preparar el borrador de inspección."
            : "Toma una foto o selecciona imágenes para preparar el borrador con Ollama.", "subtle")),
        node("span", "CAPTURA DE CAMPO", "photo-panel-badge")),
      config.gemini
        ? node("p", "Al autorizar el análisis, las fotos se envían a Google Gemini. También puedes continuar sin enviarlas.", "photo-consent-note")
        : node("p", "El análisis se realiza con Ollama en el mismo equipo que ejecuta el servidor.", "photo-consent-note"),
      container("photo-inputs", camera, gallery),
      container("photo-choices", cameraButton, galleryButton, replaceButton),
      status, preview);
  }
  function contextFields() {
    return container("grid",
      field("Sede", state.context.office, value => updateContext("office", value)),
      field("Proceso (opcional)", state.context.process, value => updateContext("process", value)),
      field("Área", state.context.area, value => updateContext("area", value)),
      field("Tarea específica (opcional)", state.context.context, value => updateContext("context", value), {long: true}));
  }
  function stepOne() {
    const analyze = button(state.vision_report ? "Revisar borrador" : "Analizar foto y llenar borrador", async () => {
      if (state.visionBusy) return;
      if (state.vision_report) {
        state.step = 3; dirty = true; render(); return;
      }
      if (!state.photos.length) throw new Error("Toma o carga una foto para analizar.");
      const consent = config.gemini && window.confirm("¿Autorizas enviar estas fotos a Google Gemini para analizar el borrador?");
      if (config.gemini && !consent) return;
      const photos = state.photos.map(photo => photo.data);
      state.visionBusy = true;
      notify(config.gemini ? "Analizando fotos con Gemini…" : "Analizando fotos con Ollama…", "ok");
      try {
        const result = await api("/api/analyze-image", {
          photos, consent, activity_id: state.activity_id, area: state.context.area, task: state.context.context
        });
        if (page !== "scan" || state !== scanState || state.step !== 1 ||
            photos.length !== state.photos.length ||
            photos.some((photo, index) => photo !== state.photos[index].data)) return;
        if (!state.activity_id) {
          const match = activities.find(item => item.name.toLowerCase() === result.activity.toLowerCase());
          state.activity_id = match?.id || "otra_actividad";
          if (!state.context.process.trim()) state.context.process = result.activity;
        }
        if (!state.context.context.trim()) state.context.context = result.task;
        state.rows.push(...result.rows.map(row => ({...row, include: true})));
        state.vision_report = result.summary;
        state.suggestionMessage = result.message;
        state.step = 3; dirty = true; render();
        notify("Borrador listo para revisar.", "ok");
      } finally {
        state.visionBusy = false;
        if (page === "scan" && state === scanState && state.step === 1) render();
      }
    }, true);
    analyze.disabled = state.visionBusy || !state.photos.length;
    const continueButton = button("Continuar con guía", () => {
      if (!state.context.area.trim()) throw new Error("Indica el área de la inspección.");
      if (!state.activity_id) throw new Error("Selecciona la actividad.");
      state.step = 2; dirty = true; render();
    }, true);
    panel.append(photosPanel(), container("toolbar", analyze),
      container("surface", node("h2", "Datos de la inspección"),
        node("p", "Puedes dar contexto antes de analizar la foto o completar los datos después.", "subtle"),
        activitySelect(), contextFields()), container("toolbar", continueButton));
  }
  function stepTwo() {
    const chatLog = container("photo-chat-log");
    if (!state.assistantChat.length) {
      chatLog.append(container("chat-bubble assistant",
        node("strong", "Asistente"),
        node("p", "Pregúntame sobre los peligros, controles o verificaciones. Responderé con el catálogo y las observaciones registradas.")));
    }
    state.assistantChat.forEach(message => {
      chatLog.append(container("chat-bubble " + (message.role === "user" ? "user" : "assistant"),
        node("strong", message.role === "user" ? "Tú" :
          "Asistente · Guía"),
        node("p", message.text)));
    });
    const chatInput = node("textarea");
    chatInput.placeholder = "Escribe tu pregunta…";
    chatInput.setAttribute("aria-label", "Mensaje al asistente");
    chatInput.maxLength = 2000;
    const sendMessage = button("Enviar", async () => {
      const text = chatInput.value.trim();
      if (!text) throw new Error("Escribe una pregunta para el asistente.");
      const result = await api("/api/local-chat", {
        activity_id: state.activity_id, task: state.context.context || activity.default_task,
        answers: state.answers, question: text
      });
      state.assistantChat.push({role: "user", text, engine: "local"},
        {role: "assistant", text: result.reply, engine: "local"});
      dirty = true;
      render();
    }, true);
    sendMessage.disabled = false;
    chatInput.addEventListener("keydown", event => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendMessage.click();
      }
    });
    const chatComposer = container("photo-chat-composer", chatInput, sendMessage);
    const assistant = container("surface unified-assistant",
      node("h2", "Asistente de inspección"),
      node("p", "La guía utiliza el catálogo y tus respuestas para ayudarte a completar la inspección.", "subtle"),
      chatLog, chatComposer);
    const questions = container("surface",
      node("h2", "Complementar con preguntas de la guía"),
      node("p", "Opcional: responde según lo que verificaste en campo. «No se puede verificar» queda como pendiente.", "subtle"));
    if (activity && !activity.questions.length) {
      questions.append(node("p", "Para esta actividad, usa el catálogo general para agregar un peligro y registra las observaciones manualmente.", "subtle"));
    }
    for (const question of activity?.questions || []) {
      const wrap = field(question.label, state.answers[question.id] || "", value => setAnswer(question.id, value), {
        choices: question.options, type: question.type
      });
      if (question.type === "number") {
        const input = wrap.querySelector("input");
        input.min = "0"; input.max = "1000"; input.step = "any";
        wrap.append(node("small", "Registra solo una medición conocida; no la estimes."));
      }
      questions.append(wrap);
    }
    const back = button("Volver", () => {state.step = 1; dirty = true; render();});
    const viewFindings = button("Ver reporte y hallazgos", () => {
      state.step = 3; dirty = true; render();
    });
    const proceed = button("Evaluar respuestas", async () => {
      if (state.evaluated_answers && JSON.stringify(state.answers) === state.evaluated_answers) {
        state.step = 3; render(); return;
      }
      const result = await api("/api/evaluate", {
        activity_id: state.activity_id, answers: state.answers,
        task: state.context.context || activity.default_task
      });
      const existing = new Map(state.rows.filter(row => row._key).map(row => [row._key, row]));
      const generated = result.rows.map((row, index) => {
        const key = row.rule_ids?.join(",") || `${row.hazard}|${row.task}|${index}`;
        const previous = existing.get(key);
        const preserved = previous ? Object.fromEntries(Object.entries(previous)
          .filter(([name]) => !["evidence", "answers", "verify", "_key"].includes(name))) : {};
        return {...row, ...preserved, _key: key, include: previous?.include ?? true};
      });
      generated.push(...state.rows.filter(row =>
        ["Agregado manualmente", "Catálogo general GTC 45", "Sugerencia visual IA local", "Sugerencia visual IA (Gemini)"].includes(row.origin)));
      state.rows = generated;
      state.pending_checks = result.pending_checks;
      state.suggestionMessage = result.message && !state.rows.length ? result.message : "";
      state.evaluated_answers = JSON.stringify(state.answers);
      state.step = 3;
      dirty = true;
      render();
    }, true);
    panel.append(assistant, questions, container("toolbar", back, viewFindings, proceed));
  }
  function findingCard(row, index) {
    const card = container("surface hazard-result cat-border-" + (categoryInfo(row.category)?.slug || "none"));
    const use = node("input"); use.type = "checkbox"; use.checked = row.include !== false;
    use.onchange = () => {row.include = use.checked; dirty = true;};
    const label = node("label", null, "use-toggle");
    label.append(use, document.createTextNode(" Incluir en inspección"));
    card.append(container("hazard-head", categoryChip(row.category), node("span", row.origin || "Sugerencia del catálogo local", "basis-badge"), label),
      node("p", row.evidence || "Registro manual; confirmar en campo.", "observation-evidence"));
    const editFields = [
      ["Peligro", "hazard", false], ["Clasificación", "category", false],
      ["Tipo específico", "subcategory", false], ["Tarea", "task", false],
      ["Efectos posibles", "effects", true], ["Pendiente de verificar", "verify", true],
      ...Object.entries(controlLabels).map(([key, title]) => [title, key, true]),
    ];
    const editor = container("grid");
    for (const [labelText, key, long] of editFields) {
      const choices = key === "category" ? config.catalog.categories.map(item => item.name) :
        key === "subcategory" ? (categoryInfo(row.category)?.subtypes || []) : undefined;
      editor.append(field(labelText, row[key] || "", value => {
        row[key] = value;
        dirty = true;
        if (key === "category") { row.subcategory = ""; render(); }
      }, {choices, long}));
    }
    const details = node("details");
    details.append(node("summary", "Editar fundamento y respuestas"),
      field("Fundamento de la sugerencia", row.evidence || "", value => {row.evidence = value; dirty = true;}, {long: true}),
      field("Respuestas registradas", row.answers || "", value => {row.answers = value; dirty = true;}, {long: true}));
    const remove = button("Descartar hallazgo", () => {state.rows.splice(index, 1); dirty = true; render();});
    card.append(editor, details, remove);
    return card;
  }
  function stepThree() {
    const area = container("surface");
    area.append(node("h2", "3. Hallazgos sugeridos"),
      node("p", "Revisa los campos propuestos por la IA o por la guía y confirma el contexto de la inspección.", "subtle"));
    if (state.vision_report) {
      area.append(container("callout info", icon("info"),
        node("p", state.vision_report), node("small", "Borrador generado por IA; requiere verificación humana.")));
      area.append(field("Resumen preliminar del informe", state.vision_report,
        value => {state.vision_report = value; dirty = true;}, {long: true}));
    }
    if (state.suggestionMessage) area.append(container("callout warn", icon("info"), node("p", state.suggestionMessage)));
    if (state.pending_checks.length) {
      area.append(container("callout warn", icon("info"), node("p", "Observaciones sin visibilidad: quedan «Por verificar»; no son evidencia de ausencia.")),
        grid(["Observación", "Respuesta", "Estado"], state.pending_checks.map(check =>
          [check.question, check.answer, check.status])));
    }
    area.append(activitySelect(), contextFields());
    const cards = container("guided-findings");
    state.rows.forEach((row, index) => cards.append(findingCard(row, index)));
    if (!state.rows.length) cards.append(empty("No hay sugerencias", "No se generaron sugerencias con evidencia suficiente. Esto no significa que la actividad sea segura; verifica en campo o agrega un hallazgo manual."));
    const manual = button("Agregar peligro manualmente", () => {
      state.rows.push({
        activity: activity.name, task: state.context.context || activity.default_task,
        category: "", subcategory: "", hazard: "", evidence: "", answers: "",
        origin: "Agregado manualmente", basis: "Por confirmar en campo",
        effects: "", verify: "", status: pending, include: true,
        _key: `manual-${Date.now()}-${state.rows.length}`
      });
      dirty = true; render();
    });
    const picker = templatePicker();
    picker.onchange = () => {
      const template = config.catalog.templates[Number(picker.value)];
      picker.value = "";
      if (!template) return;
      state.rows.push({...templateRow(template), activity: activity.name,
        task: state.context.context || activity.default_task, include: true,
        _key: `catalog-${Date.now()}-${state.rows.length}`});
      dirty = true; render();
    };
    const back = button("Volver a observaciones", () => {state.step = 2; dirty = true; render();});
    const next = button("Continuar a guardar", () => {
      if (!state.context.area.trim()) throw new Error("Indica el área de la inspección.");
      if (!state.activity_id) throw new Error("Selecciona la actividad.");
      if (!state.rows.some(row => row.include !== false)) throw new Error("Selecciona o agrega al menos un hallazgo.");
      if (state.rows.some(row => row.include !== false && (!row.hazard?.trim() || !row.category))) {
        throw new Error("Completa el peligro y la clasificación de cada hallazgo seleccionado.");
      }
      state.step = 4; dirty = true; render();
    }, true);
    panel.append(area, cards, container("surface guided-add",
      node("h3", "Agregar otro peligro"),
      node("p", "Puedes usar el catálogo general de las siete clasificaciones GTC 45 o registrar un hallazgo libre.", "subtle"),
      container("grid", picker, manual)),
      container("toolbar", back, next));
  }
  function stepFour() {
    const chosen = state.rows.filter(row => row.include !== false);
    const review = container("surface",
      node("h2", "4. Guardar inspección"),
      node("p", "Verifica los datos antes de guardar. Ninguna sugerencia asigna ND, NE, NC ni nivel de riesgo.", "subtle"),
      grid(["Campo", "Registro"], [
        ["Área", state.context.area], ["Actividad", activity?.name || ""],
        ["Tarea", state.context.context || activity?.default_task || ""],
        ["Evidencia fotográfica", state.photos.length ? `${state.photos.length} foto(s) adjunta(s)` : "Falta evidencia fotográfica"],
        ["Informe visual preliminar", state.vision_report || "No se generó análisis visual"],
        ["Hallazgos seleccionados", String(chosen.length)],
        ["Estado inicial", pending]
      ]));
    chosen.forEach(row => review.append(container("fact",
      node("strong", row.hazard), node("p", `${row.category} · ${row.evidence || "Registro manual"}`))));
    if (state.pending_checks.length) review.append(node("p",
      `Queda(n) ${state.pending_checks.length} observación(es) «Por verificar».`, "subtle"));
    const back = button("Volver a hallazgos", () => {state.step = 3; dirty = true; render();});
    const save = button("Guardar inspección", async () => {
      const rows = chosen.map(({_key, include, ...row}) => ({...row, status: pending}));
      const saved = await api("/api/save", {
        ...state.context, process: state.context.process || activity.name,
        guide_activity: state.activity_id, answers: state.answers,
        vision_report: state.vision_report,
        assistant_chat: state.assistantChat.map(message =>
          `${message.role === "user" ? "Inspector" :
            "Asistente (Guía)"}: ${message.text}`
        ).join("\n\n"),
        pending_checks: state.pending_checks, evidence_missing: !state.photos.length,
        photos: state.photos.map(photo => photo.data), rows
      });
      await refresh();
      state.savedId = saved.id;
      dirty = false;
      render();
      notify("Inspección guardada y pendiente de revisión.", "ok");
    }, true);
    panel.append(review, container("toolbar", back, save));
  }

  if (state.step === 1) stepOne();
  else if (state.step === 2) stepTwo();
  else if (state.step === 3) stepThree();
  else stepFour();
  const tracker = panel.querySelector(".guided-progress");
  const result = container("", heading("Crear inspección desde una foto", [button("Catálogo general", () => switchPage("catalog"))],
    "Carga una foto para preparar el borrador con IA o completa la inspección con la guía.", "Inspección guiada"),
    tracker, ...[...panel.children].filter(child => child !== tracker));
  const assistantShortcut = button("", () => {
    if (!state.activity_id || !state.context.area.trim()) {
      state.step = 1;
      render();
      notify("Selecciona la actividad e indica el área para recibir ayuda contextual.", "error");
      return;
    }
    state.step = 2;
    render();
    requestAnimationFrame(() => {
      const input = view.querySelector(".unified-assistant textarea");
      if (input) {
        input.focus();
        input.scrollIntoView({block: "center", behavior: "smooth"});
      }
    });
  });
  assistantShortcut.classList.add("assistant-fab");
  assistantShortcut.setAttribute("aria-label", "Abrir ayuda de inteligencia artificial");
  assistantShortcut.title = "Abrir ayuda de inteligencia artificial";
  assistantShortcut.append(icon("sparkles"), node("span", "IA"));
  result.append(assistantShortcut);
  return result;
}

/* ---------- Catálogo GTC 45: filtros, plantillas y escalas consultables ---------- */
function templateRow(t) {
  return {status: pending, ...t, origin: "Catálogo general GTC 45", basis: "Por confirmar en campo",
    evidence: "Peligro tomado del catálogo GTC 45. Confirmar su presencia y condiciones en campo."};
}
function templatePicker() {
  const select = node("select", null, "template-picker");
  select.setAttribute("aria-label", "Agregar peligro desde el catálogo");
  select.add(new Option("Agregar desde el catálogo…", ""));
  for (const cat of config.catalog.categories) {
    const group = document.createElement("optgroup");
    group.label = cat.name;
    config.catalog.templates.forEach((t, i) => {
      if (t.category === cat.name) group.append(new Option(t.hazard, String(i)));
    });
    if (group.children.length) select.append(group);
  }
  return select;
}
function catalog() {
  const {categories, templates, scales, intervention, acceptability} = config.catalog;
  const body = container("catalog-body");
  const tabs = container("segmented");
  function draw() {
    tabs.replaceChildren(...[["types", "Tipos de peligro"], ["scales", "Escalas de valoración"]].map(([key, label]) => {
      const b = node("button", label, catalogState.tab === key ? "on" : "");
      b.type = "button";
      b.onclick = () => {catalogState.tab = key; draw();};
      return b;
    }));
    body.replaceChildren(catalogState.tab === "types" ? typesPanel() : scalesPanel());
  }
  function typesPanel() {
    const selected = catalogState.category;
    const chips = container("filter-chips");
    for (const name of ["", ...categories.map(c => c.name)]) {
      const b = node("button", name || "Todos", "chip" + (selected === name ? " on" : ""));
      b.type = "button";
      b.onclick = () => {catalogState.category = name; draw();};
      chips.append(b);
    }
    const visible = categories.filter(c => !selected || c.name === selected);
    const cards = container("category-grid", ...visible.map(c => {
      const card = container("surface category-card cat-border-" + c.slug,
        container("category-head", icon(c.slug, "cat-icon cat-" + c.slug), node("h2", c.name)),
        node("p", c.summary),
        container("cue", node("small", "Pistas para observar en campo"), node("p", c.cues)),
        node("small", "Tipos específicos", "label"));
      const list = node("ul", null, "subtypes");
      for (const sub of c.subtypes) list.append(node("li", sub));
      card.append(list);
      return card;
    }));
    const list = templates.filter(t => !selected || t.category === selected);
    const table = grid(["Tipo","Peligro frecuente","Efectos posibles","Controles destacados",""], list.map(t => [
      container("", categoryChip(t.category), node("small", t.subcategory, "block")),
      t.hazard, t.effects,
      [t.eliminate, t.engineering, t.admin].filter(Boolean).slice(0, 2).join(" · "),
      button("Agregar", () => {startDraft([templateRow(t)]);}),
    ]));
    return container("", chips, cards, container("surface",
      container("heading compact", node("h2", "Peligros frecuentes"),
        node("p", "Plantillas de partida: confirma cada dato en campo.", "subtle")), table));
  }
  function scalesPanel() {
    const level = (l, range) => [levelBadge(l), range, acceptability[l], intervention[l]];
    const scale = (title, key, header) => container("surface",
      node("h2", title), grid([header, "Nivel", "Criterio"], scales[key].map(r => [r[0], r[1], r[2]])));
    return container("",
      container("surface", node("h2", "Cómo se calcula el riesgo (GTC 45)"),
        container("formula", node("b", "NP = ND × NE"), node("b", "NR = NP × NC")),
        node("p", "ND: nivel de deficiencia · NE: nivel de exposición · NC: nivel de consecuencias · NP: nivel de probabilidad · NR: nivel de riesgo. Con ND «Bajo» no se asigna valor numérico y el riesgo se clasifica en nivel IV.", "subtle")),
      container("grid three", scale("Nivel de deficiencia", "nd", "ND"), scale("Nivel de exposición", "ne", "NE"),
        scale("Nivel de consecuencias", "nc", "NC")),
      container("surface", node("h2", "Nivel de riesgo y aceptabilidad"),
        grid(["Nivel", "NR", "Aceptabilidad", "Intervención"], [level("I", "600 o más"), level("II", "150 a 599"), level("III", "40 a 149"), level("IV", "Menos de 40")])),
      node("p", "Fuente: GTC 45 (primera actualización), ICONTEC. La aceptabilidad final la define el criterio de la organización.", "subtle"));
  }
  draw();
  return container("", heading("Catálogo de peligros", [],
    "Clasificación GTC 45, orientación para la identificación en campo y escalas de valoración.", "Consulta"), tabs, body);
}

/* ---------- Formulario de inspección y edición de cada peligro registrado ---------- */
function rowCard(row) {
  // Agrupa los campos por tema y solo habilita la valoración a los roles autorizados.
  const title = node("h2", row.hazard || "Nuevo peligro");
  const chipHolder = container("chip-holder", categoryChip(row.category));
  const riskHolder = container("risk-holder");
  const card = container("surface hazard-card", container("heading compact", container("hazard-title", chipHolder, title),
    container("hazard-badges", riskHolder, pill(row.status||pending))));
  const catalogInfo = () => categoryInfo(row.category);
  if (row.height_rule) card.append(node("p", row.height_rule, "subtle"));
  const refs = {};
  const readOnly = config.user.role === "Inspector";
  const calc = container("calc");
  function updateCalc() {
    const result = risk(row);
    riskHolder.replaceChildren();
    calc.replaceChildren();
    if (!result) {
      calc.append(node("p", "Selecciona ND, NE y NC para calcular el nivel de riesgo.", "subtle"));
      return;
    }
    const text = result.low ? "Nivel IV · ND bajo" : `NR ${result.nr} · Nivel ${result.level}`;
    riskHolder.append(levelBadge(result.level, text));
    const suggestion = config.catalog.acceptability[result.level];
    calc.append(container("calc-row",
      levelBadge(result.level, text),
      ...(result.low ? [] : [node("span", `NP ${result.np} (${result.prob})`, "calc-np")]),
      node("p", config.catalog.intervention[result.level])),
      container("calc-row", node("small", "Aceptabilidad sugerida: " + suggestion),
        ...(readOnly ? [] : [button("Usar sugerencia", () => {
          values(row, "accept", suggestion);
          if (refs.accept) {
            if (![...refs.accept.options].some(o => o.value === suggestion)) refs.accept.add(new Option(suggestion, suggestion));
            refs.accept.value = suggestion;
          }
        })])));
  }
  function fillSubtypes() {
    const select = refs.subcategory;
    if (!select) return;
    const list = catalogInfo() ? catalogInfo().subtypes : [];
    select.replaceChildren(new Option("Seleccionar", ""));
    for (const name of (row.subcategory && !list.includes(row.subcategory) ? [...list, row.subcategory] : list)) select.add(new Option(name, name));
    select.value = row.subcategory || "";
  }
  for (const [group,keys] of Object.entries(groups)) {
    const detail=node("details");
    detail.open=group==="Identificación y evidencia";
    const fields = keys.map(key => {
      let choices = options[key];
      if (key === "category") choices = config.catalog.categories.map(c => c.name);
      if (key === "subcategory") choices = catalogInfo()?.subtypes || [];
      if (key === "basis") choices = config.catalog.basis;
      if (key === "accept") choices = [...new Set(Object.values(config.catalog.acceptability))];
      const wrap = field(config.columns[key],row[key],val=>{
        values(row,key,val);
        if(key==="hazard") title.textContent=val||"Nuevo peligro";
        if(key==="category") { row.subcategory = ""; chipHolder.replaceChildren(categoryChip(val)); fillSubtypes(); }
        if(["nd","ne","nc"].includes(key)) updateCalc();
      },{choices,long:!choices && !["height","due","activity","task"].includes(key),type:key==="due"?"date":undefined,
        disabled:readOnly && group==="Valoración de campo"});
      refs[key] = wrap.querySelector("select,input,textarea");
      return wrap;
    });
    detail.append(node("summary",group),container("grid",...fields));
    if (group === "Valoración de campo") detail.append(calc);
    card.append(detail);
  }
  updateCalc();
  card.append(button("Quitar hallazgo",()=>{
    if(confirm("¿Quitar esta fila del formulario?")){draft.rows.splice(draft.rows.indexOf(row),1); dirty=true; card.remove();}
  }));
  return card;
}
function edit() {
  // Compone el formulario general, permite añadir plantillas y guarda el borrador actual.
  const holder=container("findings-editor",...draft.rows.map(rowCard));
  const redraw = () => holder.replaceChildren(...draft.rows.map(rowCard));
  const save=button("Guardar inspección",async()=>{
    const active=draft;
    const saved=await api("/api/save",active);
    await refresh();
    if(draft!==active || page!=="edit") return;
    dirty=false;
    switchPage("edit",cases.find(item=>item.id===saved.id));
    notify("Inspección guardada.", "ok");
  },true);
  const history=container("surface");
  if(draft.id) history.append(button("Ver historial de cambios",async()=>{
    const events=await api("/api/audit/"+draft.id);
    history.replaceChildren(node("h2","Historial de cambios"),
      grid(["Fecha","Usuario","Evento"],events.map(e=>[new Date(e.moment).toLocaleString(),e.actor,e.event])));
  }));
  const picker = templatePicker();
  picker.onchange = () => {
    const t = config.catalog.templates[Number(picker.value)];
    picker.value = "";
    if (!t) return;
    draft.rows.push(templateRow(t)); dirty = true; redraw();
    notify("Peligro agregado desde el catálogo. Revisa y completa los datos.", "ok");
  };
  const savedPhotos = (draft.photo_ids || []).map((id, index) =>
    link(`Ver evidencia fotográfica ${index + 1}`, "/evidencia/" + id));
  return container("editor",heading(draft.id?"Revisar inspección":"Nueva inspección",[save],
      "Registra los datos generales y peligros. Usa «Crear inspección desde una foto» para las preguntas por actividad.", "Inspección"),
    container("surface",node("h2","1. Datos de la inspección"),container("grid",...Object.entries(contextFields).map(([key,label])=>
      field(label,draft[key],val=>values(draft,key,val),{long:key==="context"})))),
    ...(savedPhotos.length ? [container("surface", node("h2", "Evidencia de la inspección"), ...savedPhotos)] : []),
    container("heading",container("heading-title", node("span","PELIGROS","heading-kicker"), node("h1","¿A qué está expuesto?")),
      container("heading-actions", picker, button("Agregar peligro",()=>{
        const row={status:pending}; draft.rows.push(row); dirty=true; holder.append(rowCard(row));
      }))),
    holder,
    ...(draft.id?[history]:[]));
}

/* ---------- Matriz IPVR y lista de hallazgos pendientes con filtros ---------- */
function matrix(onlyPending) {
  const results=container("surface");
  let area="", status=onlyPending ? pending : "", category="";
  const download=link("Exportar Excel","/exportar");
  const redraw=()=>{
    download.href="/exportar?" + new URLSearchParams({area,status});
    results.replaceChildren(grid(["Área","Tipo de peligro","Peligro","Tarea","Nivel","Estado",""],cases.flatMap(item=>
      item.data.area.toLowerCase().includes(area.toLowerCase()) ? item.data.rows.filter(r=>(!status||r.status===status)&&(!category||r.category===category))
        .map(r=>[item.data.area,categoryChip(r.category),r.hazard,r.task,r.level?levelBadge(r.level):node("span","Pendiente","subtle"),pill(r.status),button("Abrir",()=>switchPage("edit",item))]) : []),
      onlyPending ? "No hay hallazgos por revisar." : "Aún no hay peligros registrados."));
  };
  redraw();
  return container("",heading(onlyPending?"Hallazgos por revisar":"Matriz IPVR",[download],
      onlyPending?"Peligros propuestos o registrados que aún requieren validación de un revisor SST.":"Identificación de peligros y valoración de riesgos conforme a la GTC 45.",
      onlyPending?"Revisión":"Valoración"),
    container("surface grid",field("Buscar por área",area,val=>{area=val;redraw();}),
      field("Tipo de peligro",category,val=>{category=val;redraw();},{choices:config.catalog.categories.map(c=>c.name)}),
      field("Estado",status,val=>{status=val;redraw();},{choices:[pending,validated],disabled:onlyPending})),results);
}

/* ---------- Plan de intervención: asignación, actualización y seguimiento de medidas ---------- */
function actions() {
  const rows=cases.flatMap(item=>(item.data.actions||[]).map(action=>({item,action})));
  const editor=container("surface");
  const open=(item, action={state:"Pendiente"})=>{
    const form={...action,hazard:action.hazard||item.data.rows[0]?.hazard||"",id:item.id,action_id:action.id};
    const upload = node("input"); upload.type = "file"; upload.accept = "image/jpeg,image/png,image/webp";
    upload.onchange = () => {dirty = true;};
    const file = node("label","Adjuntar foto de implementación"); file.append(upload);
    editor.replaceChildren(node("h2",action.id?"Editar medida":"Nueva medida"),
      node("p",item.data.area,"subtle"),
      container("grid",...Object.entries(actionFields).map(([key,label])=>
        field(label,form[key],val=>{form[key]=val;dirty=true;},{
          choices:key==="state"?["Pendiente","En ejecución","Completada"]:key==="hazard"?[...new Set(item.data.rows.map(row=>row.hazard))]:options[key.slice(4)],
          type:key==="due"?"date":undefined,long:["measure","evidence","recheck"].includes(key)}))),
      file, ...(action.attachment_id ? [link("Ver foto guardada","/evidencia/" + action.attachment_id)] : []),
      button("Guardar medida",async()=>{
        const attachment = upload.files[0] ? await imageJPEG(upload.files[0]) : undefined;
        await api("/api/action",{...form,attachment}); await refresh(); dirty=false; render(); notify("Medida guardada.", "ok");
      },true));
  };
  const canEdit=config.user.role!=="Inspector";
  editor.hidden=!canEdit;
  if (canEdit) {
    const selector=node("select");
    selector.add(new Option("Seleccionar inspección",""));
    for(const item of cases) selector.add(new Option(`${item.data.area} · ${item.data.process}`,item.id));
    selector.onchange=()=>{if(selector.value && canLeave()) {dirty=false;open(cases.find(item=>item.id===selector.value));}};
    editor.append(node("h2","Asignar medida a una inspección"),selector);
  }
  const today=new Date().toLocaleDateString("sv-SE");
  const state = (action) => {
    const late = action.state!=="Completada" && action.due && action.due<today;
    return node("span", late ? "Vencida" : action.state, "pill state-" + (late ? "late" : action.state === "Completada" ? "done" : "open"));
  };
  return container("",heading("Plan de intervención",[],
      "Medidas de control asignadas, responsables, fechas y reevaluación del riesgo.", "Seguimiento"),editor,container("surface",
    grid(["Área","Peligro","Medida","Responsable","Fecha","Estado","Riesgo inicial","Riesgo posterior",""],rows.map(({item,action})=>[
      item.data.area,action.hazard,action.measure,action.responsible,action.due,
      state(action),action.initial_risk||"—",action.new_risk||"Pendiente",
      canEdit?button("Editar",()=>{if(canLeave())open(item,action);}):""
    ]), "Aún no hay medidas. Un revisor SST puede asignarlas desde una inspección.")));
}
function users() {
  // La API confirma el rol de administrador; la interfaz solo recoge los datos del nuevo usuario.
  const form={};
  return container("",heading("Usuarios",[],"Crea cuentas para inspectores, revisores SST y administradores.", "Administración"),
    container("surface",node("h2","Crear cuenta"),
    container("grid",field("Usuario","",val=>form.username=val),
      field("Contraseña temporal (mínimo 12 caracteres)","",val=>form.password=val,{type:"password"}),
      field("Rol","",val=>form.role=val,{choices:config.roles})),
    button("Crear usuario",async()=>{await api("/api/users",form);render();notify("Usuario creado.", "ok");},true)));
}

/* ---------- Arranque y autenticación: carga configuración, sesión y datos iniciales ---------- */
async function boot() {
  config=await api("/api/config");
  $("login").hidden=Boolean(config.user);
  $("shell").hidden=!config.user;
  if(config.user) {
    $("identity").textContent=`${config.user.name} · ${config.user.role}`;
    if ($("workspaceDate")) {
      $("workspaceDate").textContent=new Date().toLocaleDateString("es-CO",{weekday:"short",day:"2-digit",month:"short",year:"numeric"});
    }
    $("userNav").hidden=config.user.role!=="Administrador";
    await refresh(); render();
  }
}
$("loginForm").onsubmit=async(event)=>{
  event.preventDefault();
  const form=event.currentTarget;
  const submit=form.querySelector("button[type=submit]");
  submit.disabled=true;
  try {
    const data=Object.fromEntries(new FormData(form));
    csrf=(await api("/api/login",data)).csrf;
    form.reset(); await boot();
  } catch(error) { $("loginMessage").textContent=error.message; }
  finally { submit.disabled=false; }
};
const mobileMenuToggle = $("mobileMenuToggle");
const mobileNavScrim = $("mobileNavScrim");
function setMobileMenu(open, returnFocus = false) {
  // Sincroniza el panel lateral, el fondo, el foco y los atributos accesibles del botón móvil.
  const isOpen = open && window.matchMedia("(max-width: 900px)").matches;
  $("shell").classList.toggle("mobile-menu-open", isOpen);
  mobileMenuToggle.setAttribute("aria-expanded", String(isOpen));
  mobileMenuToggle.setAttribute("aria-label", isOpen ? "Cerrar menú de navegación" : "Abrir menú de navegación");
  $("mobileMenuLabel").textContent = isOpen ? "Cerrar" : "Menú";
  mobileNavScrim.hidden = !isOpen;
  document.body.classList.toggle("mobile-nav-open", isOpen);
  if (isOpen) {
    const firstItem = $("navigation").querySelector("button[data-view]:not([hidden])");
    if (firstItem) firstItem.focus();
  } else if (returnFocus) mobileMenuToggle.focus();
}
if (mobileMenuToggle && mobileNavScrim) {
  mobileMenuToggle.onclick = () => setMobileMenu(!$("shell").classList.contains("mobile-menu-open"));
  mobileNavScrim.onclick = () => setMobileMenu(false, true);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && $("shell").classList.contains("mobile-menu-open")) {
      setMobileMenu(false, true);
    }
  });
  window.addEventListener("resize", () => {
    if (!window.matchMedia("(max-width: 900px)").matches && $("shell").classList.contains("mobile-menu-open")) {
      setMobileMenu(false);
    }
  });
}
$("navigation").onclick=(event)=>{
  const target=event.target.closest("[data-view]");
  if(target) {
    if(mobileMenuToggle && $("shell").classList.contains("mobile-menu-open")) setMobileMenu(false, true);
    switchPage(target.dataset.view);
  }
};
$("logout").onclick=async()=>{
  if(canLeave()) {try {await api("/api/logout",{});location.reload();} catch(error){notify(error.message, "error");}}
};
$("installApp").onclick=async()=>{
  if (!installPrompt) {
    if (/iPad|iPhone|iPod/.test(navigator.userAgent)) {
      notify("En Safari: pulsa Compartir y luego Agregar a pantalla de inicio.");
    }
    return;
  }
  installPrompt.prompt();
  await installPrompt.userChoice;
  installPrompt = null;
  $("installApp").hidden = true;
};
boot().catch(error=>{ $("login").hidden=false; $("loginMessage").textContent=error.message; });
