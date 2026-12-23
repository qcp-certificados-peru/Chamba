"use strict";
const $ = (id) => document.getElementById(id);
let files = [];
let busy = false;
let ready = false;
let canPublish = false;
let usesDrive = false;
// An interrupted POST may have succeeded in Drive. Keep it out of any
// subsequent submission until the operator checks this specific file.
const driveChecks = new WeakMap();
let zipping = false;
const maxBatchSize = 50;
const codes = new Map();
const certificateTypes = new Map();
const pdfModes = new Map();
const layouts = new Map();
const formatFooters = new Map();
const batchLinks = new Map();
let batchPositions = new WeakMap();
let nextBatchPosition = 0;
let inspectionQueue = Promise.resolve();
// A batch keeps both direct PDFs and links to certificates already issued.
const batchPdfs = new Map();
let backgrounds = [];
let certificateCodePattern = "";
let maxCodeLength = 40;

function pdfKind(file) {
  const mode = pdfModes.get(file) || "auto";
  return mode === "auto" ? layouts.get(file)?.data?.kind : mode;
}

function needsBackground(file) {
  if (/\.pdf$/i.test(file.name)) return ["certificate", "background"].includes(pdfKind(file));
  return layouts.get(file)?.data?.needsBackground === true;
}

function publishesToDrive(file) {
  return usesDrive && (/\.xls[xm]$/i.test(file.name) || pdfKind(file) === "certificate");
}

function canPrepare(file) {
  if (!layouts.get(file)?.data) return false;
  if (driveChecks.get(file) === false && publishesToDrive(file)) return false;
  if (/\.pdf$/i.test(file.name)) {
    const kind = pdfKind(file);
    if (kind === "report") return true;
    if (kind !== "certificate" && kind !== "background") return false;
    if (kind === "certificate" && !canPublish) return false;
  } else if (!canPublish) return false;
  return !needsBackground(file) || backgrounds.some((option) =>
    option.available && option.value === certificateTypes.get(file));
}

function updateSubmitState() {
  const checking = files.filter(file => layouts.get(file)?.pending).length;
  const count = files.filter(canPrepare).length;
  const pending = files.length - count;
  $("submit").disabled = busy || zipping || !ready || checking > 0 || !count;
  const status = $("selection-status");
  if (checking) status.textContent = `Revisados ${files.length - checking} de ${files.length}`;
  else if (pending) status.textContent = `${count} ${count === 1 ? "listo" : "listos"} · ${pending} ${pending === 1 ? "pendiente" : "pendientes"}`;
  else status.textContent = "Todo listo";
  if (busy) return;
  let label = "Preparar lote";
  if (checking) label = "Revisando archivos…";
  else if (pending && count) label = `Preparar ${count} ${count === 1 ? "archivo listo" : "archivos listos"}`;
  else if (files.some(file => batchPositions.has(file))) label = "Preparar archivos pendientes";
  const arrow = document.createElement("span");
  arrow.textContent = "→";
  arrow.setAttribute("aria-hidden", "true");
  $("submit").replaceChildren(document.createTextNode(label), arrow);
}

function message(text) {
  $("load-error").textContent = text;
  $("load-error").hidden = !text;
}

function renderFiles() {
  const scrollTop = $("file-list").scrollTop;
  $("file-list").replaceChildren();
  $("selection-summary").hidden = files.length === 0;
  $("file-count").textContent = `${files.length} ${files.length === 1 ? "archivo seleccionado" : "archivos seleccionados"}`;
  const pdfOnly = files.length > 0 && files.every((file) => /\.pdf$/i.test(file.name));
  $("signature-options").hidden = pdfOnly;
  $("signature-hint").hidden = pdfOnly;
  files.forEach((file, index) => {
    const isPdf = /\.pdf$/i.test(file.name);
    const row = document.createElement("div");
    row.className = "file-row";
    const top = document.createElement("div");
    top.className = "file-top";
    const name = document.createElement("span");
    name.className = "filename";
    name.textContent = file.name;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove";
    remove.textContent = "×";
    remove.disabled = busy;
    remove.setAttribute("aria-label", `Quitar ${file.name}`);
    remove.addEventListener("click", () => { codes.delete(file); pdfModes.delete(file); certificateTypes.delete(file); layouts.delete(file); formatFooters.delete(file); files.splice(index, 1); renderFiles(); });
    top.append(name, remove);
    row.append(top);
    if (driveChecks.has(file) && publishesToDrive(file)) {
      row.className += " needs-review";
      const hint = document.createElement("small");
      hint.className = "background-hint";
      hint.textContent = "Emisión sin confirmar. Si el PDF ya está en Drive, descárgalo allí y quita este archivo de la lista. Prepararlo otra vez generaría otro QR.";
      const label = document.createElement("label");
      label.className = "drive-check";
      const check = document.createElement("input");
      check.type = "checkbox";
      check.checked = driveChecks.get(file);
      check.disabled = busy;
      check.addEventListener("change", () => {
        driveChecks.set(file, check.checked);
        updateSubmitState();
      });
      label.append(check, document.createTextNode("Revisé Drive y confirmé que falta este PDF."));
      row.append(hint, label);
    }
    const layout = layouts.get(file);
    if (layout?.error) row.className += " needs-review";
    if (!isPdf || layout?.error) {
      const status = document.createElement("small");
      status.className = "background-hint";
      status.textContent = layout?.error || (layout?.data ?
        `${layout.data.selectionReason ? layout.data.selectionReason + " " : ""}Hoja: ${layout.data.sheetName}. ${layout.data.preserveFormat ? "Conservaremos el fondo, encabezado y pie existentes." : "Esta hoja no incluye fondo, encabezado ni pie. Elige el fondo oficial."}` :
        "Revisando la hoja y el formato del Excel…");
      row.append(status);
      if (layout?.error) {
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "remove";
        retry.textContent = "Revisar de nuevo";
        retry.disabled = busy;
        retry.addEventListener("click", () => { inspectFile(file); renderFiles(); });
        row.append(retry);
      }
    }
    if (isPdf && !layout?.error) {
      const kind = pdfKind(file);
      const autoLabel = {
        report: "Informe técnico · automático",
        certificate: "Certificado · automático",
        review: "Por revisar · elige el tipo",
      }[layout?.data?.kind] || "Revisando el contenido…";
      if (kind === "review") row.className += " needs-review";
      const mode = document.createElement("select");
      mode.id = `pdf-mode-${index}`;
      mode.setAttribute("aria-label", "Tipo de PDF de " + file.name);
      mode.className = "code-input pdf-mode-select";
      mode.disabled = busy || layout?.pending;
      for (const [value, text] of [
        ["auto", autoLabel],
        ["report", "Informe técnico · sin QR"],
        ["certificate", "Certificado · con QR"],
        ["background", "Solo fondo · otro membrete"],
      ]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = text;
        mode.append(option);
      }
      mode.value = pdfModes.get(file) || "auto";
      mode.addEventListener("change", () => { pdfModes.set(file, mode.value); renderFiles(); });
      row.append(mode);
      if (kind === "review") {
        const note = document.createElement("small");
        note.className = "background-hint";
        note.textContent = "No hay un título claro o hay señales contradictorias. El archivo quedará pendiente hasta que elijas el tipo.";
        row.append(note);
      }
    }
    if (needsBackground(file)) {
      const typeLabel = document.createElement("label");
      typeLabel.className = "code-label type-label";
      typeLabel.textContent = isPdf ? "Fondo del PDF · obligatorio" : "Fondo para las hojas sin formato · obligatorio";
      const select = document.createElement("select");
      select.id = `type-${index}`;
      select.className = "code-input type-select";
      select.disabled = busy;
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = "Selecciona el fondo";
      select.append(placeholder);
      for (const background of backgrounds) {
        const option = document.createElement("option");
        option.value = background.value;
        option.textContent = background.label + (background.available ? "" : " · no disponible");
        option.disabled = !background.available;
        select.append(option);
      }
      select.value = certificateTypes.get(file) || "";
      select.addEventListener("change", () => {
        certificateTypes.set(file, select.value);
        updateSubmitState();
      });
      typeLabel.htmlFor = select.id;
      row.append(typeLabel, select);
      const hint = document.createElement("small");
      hint.className = "background-hint";
      hint.textContent = isPdf ? (pdfKind(file) === "background"
        ? "Se incluye en el ZIP del lote, sin añadir QR ni guardarlo en Drive."
        : "Elige el fondo para emitir el certificado con su QR junto a «Escanee este QR».") :
        "Conservaremos los formatos existentes. Este fondo solo se añadirá a las hojas que no tengan uno.";
      row.append(hint);
    }
    if (isPdf) {
      $("file-list").append(row);
      return;
    }
    const label = document.createElement("label");
    label.className = "code-label";
    label.textContent = "Número del certificado (LP / QCP) · déjalo vacío para conservar el actual";
    const input = document.createElement("input");
    input.className = "code-input";
    input.id = `code-${index}`;
    input.type = "text";
    input.maxLength = maxCodeLength;
    input.pattern = certificateCodePattern;
    input.placeholder = "QCP-2026-0001 o LP-ALT0125-PC001";
    input.title = "QCP-0000-0000 o LP-ALT0125-PC001";
    input.value = codes.get(file) || "";
    input.disabled = busy;
    input.addEventListener("input", () => {
      input.value = input.value.toUpperCase();
      codes.set(file, input.value);
    });
    label.htmlFor = input.id;
    row.append(label, input);
    if (/\.xls[xm]$/i.test(file.name) && layouts.get(file)?.data) {
      const detected = layouts.get(file).data.formatFooter;
      const note = document.createElement("small");
      note.className = "background-hint";
      note.textContent = detected ? `Formato del certificado: ${detected.code} · Versión ${detected.version}. Numeración automática.` :
        "Falta el código F-GCA y la versión del formato del certificado. Puedes completarlos abajo; son distintos del número LP/QCP y del código del equipo.";
      row.append(note);
      if (!detected) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Pie del certificado · código F-GCA y versión del formato";
        details.append(summary);
        const values = formatFooters.get(file) || { code: "", version: "" };
        for (const [key, title, placeholder, limit] of [["code", "Código del formato del certificado", "F-GCA-10.04", 40], ["version", "Versión del formato", "Por ejemplo 00 o 01, según tu formato", 16]]) {
          const footerLabel = document.createElement("label");
          footerLabel.className = "code-label";
          footerLabel.textContent = title;
          const field = document.createElement("input");
          field.className = `code-input format-${key}`;
          field.id = `format-${key}-${index}`;
          field.value = values[key];
          field.placeholder = placeholder;
          field.maxLength = limit;
          field.disabled = busy;
          field.addEventListener("input", () => { values[key] = field.value; formatFooters.set(file, values); });
          footerLabel.htmlFor = field.id;
          details.append(footerLabel, field);
        }
        row.append(details);
      }
    }
    $("file-list").append(row);
  });
  $("file-list").scrollTop = scrollTop;
  updateSubmitState();
}

function inspectFile(file) {
  layouts.set(file, { pending: true });
  inspectionQueue = inspectionQueue.then(async () => {
    if (!files.includes(file)) return;
    try {
      const form = new FormData();
      const type = /\.pdf$/i.test(file.name) ? "pdf" : "excel";
      form.append(type, file);
      const response = await fetch(`/api/${type}/inspect`, { method: "POST", body: form });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "No se pudo revisar el archivo.");
      if (files.includes(file)) layouts.set(file, { data: result });
    } catch (error) {
      if (files.includes(file)) layouts.set(file, { error: error instanceof TypeError ? "No se pudo conectar. Revisa tu conexión y vuelve a intentar." : error.message });
    }
    // Avoid replacing every control on each response in a long queue.
    if (files.some(item => layouts.get(item)?.pending)) updateSubmitState();
    else renderFiles();
  });
}

function addFiles(incoming) {
  if (busy || !ready) return;
  const errors = [];
  for (const file of incoming) {
    if (!/\.(xlsx|xlsm|pdf)$/i.test(file.name)) { errors.push(`${file.name}: selecciona un Excel .xlsx, .xlsm o un PDF.`); continue; }
    if (file.size > 15 * 1024 * 1024) { errors.push(`${file.name}: supera los 15 MB.`); continue; }
    if (files.length >= maxBatchSize) { errors.push(`El lote admite hasta ${maxBatchSize} archivos.`); break; }
    if (files.some((other) => other.name === file.name && other.size === file.size && other.lastModified === file.lastModified)) continue;
    files.push(file);
    inspectFile(file);
  }
  message(errors.join(" "));
  renderFiles();
}

$("document-files").addEventListener("change", (event) => { addFiles(event.target.files); event.target.value = ""; });
const dropzone = $("dropzone");
for (const eventName of ["dragenter", "dragover"]) {
  dropzone.addEventListener(eventName, (event) => { event.preventDefault(); if (!busy) dropzone.classList.add("dragover"); });
}
for (const eventName of ["dragleave", "drop"]) {
  dropzone.addEventListener(eventName, (event) => { event.preventDefault(); dropzone.classList.remove("dragover"); });
}
dropzone.addEventListener("drop", (event) => addFiles(event.dataTransfer.files));

function orderedValues(map) {
  return [...map].sort(([a], [b]) => a - b).map(([, value]) => value);
}

function updateBatchExport() {
  const count = batchPdfs.size;
  const reports = [...batchPdfs.values()].filter(item => item.kind === "report").length;
  const onlyReports = reports === count;
  $("pdf-export").hidden = !count;
  $("download-all").hidden = onlyReports;
  $("download-all").disabled = busy || zipping || !count;
  $("download-reports").hidden = !reports;
  $("download-reports").disabled = busy || zipping || !reports;
  $("download-reports").textContent = onlyReports ? "Descargar todos los informes (ZIP)" : `Solo informes (${reports})`;
  $("report-export").hidden = !reports;
  $("report-export-summary").textContent = (count === 1 ? "1 PDF listo." : `${count} PDF listos en el orden del lote.`) +
    (batchLinks.size ? " Descargar el ZIP conserva los QR originales." : "");
  $("batch-export").hidden = batchLinks.size === 0;
  $("download-links").disabled = busy || batchLinks.size === 0;
  $("batch-export-summary").textContent = `${batchLinks.size} ${batchLinks.size === 1 ? "PDF con enlace de Drive" : "PDF con enlaces de Drive"}. Solo incluye documentos preparados correctamente.`;
}

function downloadBlob(blob, filename) {
  const download = document.createElement("a");
  const url = URL.createObjectURL(blob);
  download.href = url;
  download.download = filename;
  document.body.append(download);
  download.click();
  download.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

async function loadIssuedPdf(item) {
  // Use the same verified download as the card. Never re-issue a certificate
  // or fetch its public Drive viewer, which would give us HTML.
  const response = await fetch(item.downloadUrl, { mode: "same-origin", redirect: "error" });
  if (response.status !== 200 || !/^application\/pdf(?:;|$)/i.test(response.headers.get("content-type") || "")) {
    throw new Error("PDF no disponible");
  }
  const blob = await response.blob();
  if (await blob.slice(0, 5).text() !== "%PDF-") throw new Error("PDF no válido");
  return blob;
}

function confirmPartialZip(count, pending, uncertain, unavailable) {
  const dialog = $("zip-confirmation");
  const missing = $("zip-missing");
  missing.replaceChildren();
  for (const [names, reason] of [[pending, "Por preparar"], [uncertain, "Emisión sin confirmar"], [unavailable, "Error de descarga"]]) {
    for (const name of names) {
      const entry = document.createElement("li");
      entry.textContent = `${name} · ${reason}`;
      missing.append(entry);
    }
  }
  $("zip-summary").textContent = `Puedes descargar ${count} PDF. ` +
    (missing.children.length === 1 ? "Este archivo quedará fuera." : "Estos archivos quedarán fuera.");
  $("zip-guidance").textContent = [
    pending.length ? "Vuelve al lote para preparar los pendientes." : "",
    uncertain.length ? "Revisa en Drive las emisiones sin confirmar antes de repetirlas." : "",
    unavailable.length ? "Reintentar solo descarga los PDF que fallaron. Se conservan los QR originales." : "",
  ].join(" ").trim();
  $("retry-zip").hidden = !unavailable.length;
  $("confirm-zip").textContent = `Descargar ${count} PDF`;
  dialog.returnValue = "";
  return new Promise(resolve => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue), { once: true });
    dialog.showModal();
  });
}

async function downloadZip(onlyReports) {
  if (busy || zipping) return;
  const items = orderedValues(batchPdfs).filter(item => !onlyReports || item.kind === "report");
  if (!items.length) return;
  const status = $("zip-status");
  // Files picked for a new batch don't belong to the results still on screen.
  const pending = [], uncertain = [];
  const reportsSubset = onlyReports && items.length < batchPdfs.size;
  for (const file of files) {
    if (!batchPositions.has(file)) continue;
    if (reportsSubset && (!/\.pdf$/i.test(file.name) || ["certificate", "background"].includes(pdfKind(file)))) continue;
    (driveChecks.get(file) === false ? uncertain : pending).push(file.name);
  }
  zipping = true;
  updateBatchExport();
  updateSubmitState();
  try {
    // One GET at a time. Retain each success so retrying the ZIP only reads
    // missing PDFs, even if Drive is temporarily unavailable during a batch.
    let available, partial;
    while (true) {
      const toFetch = items.filter(item => !item.blob);
      const unavailable = [];
      for (const [index, item] of toFetch.entries()) {
        status.textContent = `Recuperando PDF ${index + 1} de ${toFetch.length} · ${item.filename}`;
        try {
          item.blob = await loadIssuedPdf(item);
        } catch {
          unavailable.push(item.filename);
        }
      }
      available = items.filter(item => item.blob);
      if (!available.length) {
        status.textContent = `Falló la descarga de ${unavailable.join(", ")}. Pulsa el botón del ZIP para reintentar. Se conservan los QR originales.`;
        return;
      }
      partial = pending.length + uncertain.length + unavailable.length > 0;
      if (!partial) break;
      status.textContent = "Revisa los archivos pendientes antes de descargar.";
      const choice = await confirmPartialZip(available.length, pending, uncertain, unavailable);
      if (choice === "download") break;
      if (choice === "retry" && unavailable.length) continue;
      status.textContent = "Descarga cancelada. Tus resultados siguen disponibles.";
      return;
    }
    status.textContent = "Creando el ZIP…";
    const zip = await window.QCPZip.pdfs(available);
    const name = onlyReports ? "Informes_tecnicos_Quality" : "Documentos_Quality";
    downloadBlob(zip, name + (partial ? "_parcial.zip" : ".zip"));
    status.textContent = `ZIP${partial ? " parcial" : ""} preparado con ${available.length} PDF.`;
  } catch {
    status.textContent = "No se pudo crear el ZIP. Vuelve a intentarlo o descarga los PDF individualmente.";
  } finally {
    zipping = false;
    updateBatchExport();
    updateSubmitState();
  }
}

$("download-all").addEventListener("click", () => downloadZip(false));
$("download-reports").addEventListener("click", () => downloadZip(true));

$("download-links").addEventListener("click", () => {
  if (busy || !batchLinks.size) return;
  try {
    downloadBlob(window.QCPLinksExcel.create(orderedValues(batchLinks)), "Enlaces_certificados.xlsx");
  } catch {
    message("No se pudo generar el Excel de enlaces. Vuelve a pulsar Descargar Excel de enlaces.");
  }
});

function addResult(file, result, error) {
  const direct = result?.processingMode === "background-only";
  const card = document.createElement("article");
  card.className = `result-card${error ? " failed" : ""}`;
  const label = document.createElement("div");
  label.className = `result-label${error ? " failed" : ""}`;
  if (error) label.textContent = "NO SE PUDO PROCESAR";
  else if (direct) label.textContent = result.kind === "report" ? "INFORME PREPARADO" : "PDF PREPARADO";
  else label.textContent = "CERTIFICADO PREPARADO";
  const title = document.createElement("strong");
  title.textContent = file.name;
  card.append(label, title);
  if (error) {
    const detail = document.createElement("p");
    detail.textContent = error;
    card.append(detail);
  } else {
    const detail = document.createElement("p");
    detail.textContent = direct ? "Descarga directa · sin QR nuevo ni guardado en Drive" : result.sourceType === "pdf" && result.backgroundVerified ? `${result.finalCode || "PDF"} · QR y fondo` :
      `${result.finalCode || "Sin código único detectado"} · ${result.signatureIncluded ? "Con imagen de firma" : "Sin firma añadida"}`;
    card.append(detail);
    if (result.kind === "report") {
      const notice = document.createElement("p");
      notice.className = "background-confirmation";
      notice.textContent = `INFORME TÉCNICO · Fondo verificado en ${result.pages} ${result.pages === 1 ? "página" : "páginas"}`;
      card.append(notice);
    } else if (result.formatPreserved) {
      const preserved = document.createElement("p");
      preserved.className = "background-confirmation";
      preserved.textContent = result.sourceType === "pdf" ? "Contenido y páginas del PDF conservados" : "Formato del Excel conservado · sin añadir otro fondo";
      card.append(preserved);
    }
    if (result.backgroundVerified) {
      const background = document.createElement("p");
      background.className = "background-confirmation";
      const label = backgrounds.find((option) => option.value === result.certificateType)?.label || "Fondo oficial";
      const count = result.backgroundPages.length;
      background.textContent = `${label} · Fondo verificado en ${count} ${count === 1 ? "página" : "páginas"}`;
      card.append(background);
    }
    if (result.formatFooterVerified) {
      const footer = document.createElement("p");
      footer.className = "background-confirmation footer-confirmation";
      footer.textContent = "Pie verificado · código del formato, versión y numeración de todas las páginas";
      card.append(footer);
    }
    for (const warning of result.warnings) {
      const text = document.createElement("p");
      text.className = "warning";
      text.textContent = warning;
      card.append(text);
    }
    const actions = document.createElement("div");
    actions.className = "actions";
    const download = document.createElement("a");
    download.href = result.downloadUrl;
    if (direct) download.download = result.filename;
    download.textContent = "Descargar PDF ↓";
    if (direct) {
      actions.append(download);
      card.append(actions);
      $("result-list").append(card);
      return;
    }
    const verify = document.createElement("a");
    // Relative URL keeps local development usable if localhost and 127.0.0.1 differ.
    verify.href = result.driveUrl || `/certificados/${result.id}`;
    verify.target = "_blank";
    verify.rel = "noopener";
    verify.textContent = result.driveUrl ? "Abrir en Drive" : "Ver consulta";
    const externalIcon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    externalIcon.setAttribute("viewBox", "0 0 24 24");
    externalIcon.setAttribute("width", "13");
    externalIcon.setAttribute("height", "13");
    externalIcon.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M7 17 17 7M7 7h10v10");
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", "currentColor");
    path.setAttribute("stroke-width", "1.8");
    externalIcon.append(path);
    verify.append(externalIcon);
    actions.append(download, verify);
    if (result.qrMode === "portable-v1") {
      const qrLink = document.createElement("a");
      qrLink.href = result.verificationUrl;
      qrLink.target = "_blank";
      qrLink.rel = "noopener";
      qrLink.textContent = "Probar QR";
      actions.append(qrLink);
    }
    card.append(actions);
    if (result.qrMode === "portable-v1") $("portable-file-help").hidden = false;
    else if (result.driveUrl) $("drive-file-help").hidden = false;
  }
  $("result-list").append(card);
}

$("certificate-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || zipping || !ready || files.some(file => layouts.get(file)?.pending)) return;
  const batch = files.filter(canPrepare);
  if (!batch.length) return;
  const signature = batch.some((file) => /\.xls[xm]$/i.test(file.name)) ? $("signature").files[0] : undefined;
  if (batch.some((file) => { const footer = formatFooters.get(file); return footer && Boolean(footer.code.trim()) !== Boolean(footer.version.trim()); })) {
    return message("Completa el código y la versión del formato, o deja ambos vacíos para conservar lo disponible en el Excel.");
  }
  if (signature && (signature.size > 2 * 1024 * 1024 || !/\.(png|jpe?g)$/i.test(signature.name))) {
    return message("La firma debe ser PNG o JPG de hasta 2 MB.");
  }
  message("");
  busy = true;
  renderFiles();
  $("document-files").disabled = true;
  $("signature").disabled = true;
  $("submit").textContent = "Preparando…";
  const continuingBatch = files.some((file) => batchPositions.has(file));
  if (continuingBatch) {
    $("result-list").querySelectorAll(".failed").forEach((card) => card.remove());
  } else {
    batchLinks.clear();
    for (const item of batchPdfs.values()) {
      if (item.processingMode === "background-only") URL.revokeObjectURL(item.downloadUrl);
    }
    batchPdfs.clear();
    batchPositions = new WeakMap();
    nextBatchPosition = 0;
    $("result-list").replaceChildren();
    $("drive-file-help").hidden = true;
    $("portable-file-help").hidden = true;
  }
  for (const file of files) {
    if (!batchPositions.has(file)) batchPositions.set(file, nextBatchPosition++);
  }
  $("zip-status").textContent = "";
  updateBatchExport();
  $("results").hidden = false;
  const completed = new Set();
  try {
    for (const [index, file] of batch.entries()) {
      const started = Date.now();
      const updateProgress = () => {
        const seconds = Math.floor((Date.now() - started) / 1000);
        $("progress").textContent = `Preparando ${index + 1} de ${batch.length}: ${file.name}${seconds ? ` · ${seconds} s` : ""}${seconds >= 30 ? " · En proceso o esperando turno; mantén esta pestaña abierta." : ""}`;
      };
      updateProgress();
      const timer = setInterval(updateProgress, 1000);
      const form = new FormData();
      const isExcel = /\.xls[xm]$/i.test(file.name);
      const uploadToken = layouts.get(file)?.data?.uploadToken;
      if (uploadToken) form.append("excelToken", uploadToken);
      else form.append(isExcel ? "excel" : "pdf", file);
      if (isExcel) form.append("codigoCorrecto", (codes.get(file) || "").trim());
      else form.append("modoPdf", pdfModes.get(file) || "auto");
      if (needsBackground(file)) form.append("tipoCertificado", certificateTypes.get(file));
      const footer = formatFooters.get(file);
      if (footer?.code.trim() && footer?.version.trim()) {
        form.append("codigoFormato", footer.code.trim());
        form.append("versionFormato", footer.version.trim());
      }
      if (signature && isExcel) form.append("firma", signature);
      let response, result;
      try {
        response = await fetch("/api/certificates", { method: "POST", body: form });
        if (response.status === 410 && uploadToken) {
          // Eviction, expiry or a deployment can remove the private temporary copy.
          // This response occurs before publication, so resending cannot duplicate it.
          form.delete("excelToken");
          form.append("excel", file);
          response = undefined;
          response = await fetch("/api/certificates", { method: "POST", body: form });
        }
        if (response.ok && response.headers.get("X-Processing-Mode") === "background-only") {
          const blob = await response.blob();
          result = { sourceType: "pdf", processingMode: "background-only", filename: file.name,
            kind: response.headers.get("X-Pdf-Kind"), pages: Number(response.headers.get("X-Background-Pages")),
            downloadUrl: URL.createObjectURL(blob), blob, formatPreserved: true, warnings: [] };
        } else {
          result = await response.json();
        }
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "La carga no es válida.");
        addResult(file, result, null);
        batchPdfs.set(batchPositions.get(file), result);
        if (result.filename && window.QCPLinksExcel?.isDriveLink(result.driveUrl)) {
          batchLinks.set(batchPositions.get(file), { filename: result.filename, driveUrl: result.driveUrl });
        }
        codes.delete(file);
        pdfModes.delete(file);
        certificateTypes.delete(file);
        layouts.delete(file);
        formatFooters.delete(file);
        completed.add(file);
      } catch (error) {
        const unknown = !response || response.ok || response.status === 408 ||
          (response.status >= 500 && (!result?.storageError || result.storageError.code === "DRIVE_NETWORK"));
        if (publishesToDrive(file) && unknown) {
          driveChecks.set(file, false);
          addResult(file, null, "Emisión sin confirmar. Revisa Drive antes de volver a preparar este archivo para evitar otro QR." +
            (result?.detail ? " " + result.detail : ""));
        } else {
          addResult(file, null, error instanceof TypeError ? "No se pudo conectar con el portal. Revisa tu conexión e inténtalo de nuevo." : error.message);
        }
      } finally {
        clearInterval(timer);
      }
    }
  } finally {
    files = files.filter(file => !completed.has(file));
    busy = false;
    if (!files.length) batchPositions = new WeakMap();
    updateBatchExport();
    $("document-files").disabled = false;
    $("signature").disabled = !canPublish;
    $("progress").textContent = `${completed.size} de ${batch.length} documentos preparados.` +
      (files.length ? " Pendientes de revisión o reintento · " + files.map(file => file.name).join(", ") : " Ya puedes descargarlos.");
    renderFiles();
  }
});

async function initialize() {
  try {
    const response = await fetch("/api/config");
    if (!response.ok) throw new Error("El portal no está disponible.");
    const config = await response.json();
    backgrounds = Array.isArray(config.certificateBackgrounds) ? config.certificateBackgrounds : [];
    certificateCodePattern = config.certificateCodePattern;
    maxCodeLength = config.maxCodeLength;
    $("local-notice").hidden = !config.localMode;
    ready = true;
    canPublish = config.uploadsEnabled === true;
    usesDrive = config.storageBackend === "drive";
    $("setup-notice").hidden = canPublish;
    if (!canPublish) {
      $("setup-notice").textContent = "Puedes preparar informes y PDF de solo fondo. La emisión de certificados espera la conexión con Drive.";
    }
    $("document-files").disabled = false;
    $("signature").disabled = !canPublish;
    renderFiles();
  } catch {
    message("No se pudo iniciar el portal. Recarga la página para volver a intentarlo.");
  }
}
initialize();
