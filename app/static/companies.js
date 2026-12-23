(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const quality = byId("quality-workspace");
  const starlab = byId("starlab-workspace");
  if (!quality || !starlab) return;
  const buttons = { quality: byId("select-quality"), starlab: byId("select-starlab") };
  let selected = "quality";
  let files = [];
  let busy = false;
  let ready = false;
  let configurationLoaded = false;
  let positions = new WeakMap();
  let nextPosition = 0;
  const links = new Map();

  function locked() {
    return busy || files.length > 0 || byId("file-list").children.length > 0;
  }
  function updateLock() {
    const value = locked();
    for (const button of Object.values(buttons)) button.disabled = value;
    byId("company-lock").hidden = !value;
  }
  function message(text) {
    byId("starlab-error").textContent = text;
    byId("starlab-error").hidden = !text;
  }
  function render() {
    byId("starlab-file-list").replaceChildren();
    for (const [index, file] of files.entries()) {
      const row = document.createElement("div");
      row.className = "file-row";
      const name = document.createElement("span");
      name.className = "filename";
      name.textContent = file.name;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "remove";
      remove.textContent = "×";
      remove.setAttribute("aria-label", "Quitar " + file.name);
      remove.disabled = busy;
      remove.addEventListener("click", () => { files.splice(index, 1); render(); });
      const top = document.createElement("div");
      top.className = "file-top";
      top.append(name, remove);
      row.append(top);
      byId("starlab-file-list").append(row);
    }
    byId("starlab-selection-summary").hidden = files.length === 0;
    byId("starlab-file-count").textContent = files.length === 1 ? "1 archivo seleccionado" : files.length + " archivos seleccionados";
    byId("starlab-submit").disabled = busy || !ready || files.length === 0;
    byId("starlab-files").disabled = busy || !ready;
    byId("starlab-background").disabled = busy || !ready;
    byId("starlab-download-links").disabled = busy;
    byId("starlab-export").hidden = links.size === 0;
    updateLock();
  }
  async function loadConfiguration() {
    if (configurationLoaded) return;
    try {
      const response = await fetch("/api/starlab/config", { cache: "no-store" });
      if (!response.ok) throw new Error("No se pudo comprobar Starlab.");
      const config = await response.json();
      ready = config.ready === true;
      byId("starlab-non-accredited").disabled = !config.backgroundOptions?.some(
        option => option.value === "non-accredited" && option.available === true);
      configurationLoaded = true;
      byId("starlab-status").classList.toggle("is-ready", ready);
      byId("starlab-status").classList.toggle("is-unavailable", !ready);
      byId("starlab-status").textContent = ready
        ? (config.backend === "local" ? "Modo de prueba local de Starlab. Los archivos se mantienen separados de Quality."
          : "Destino configurado: carpeta de Starlab en Google Drive.")
        : "Starlab está en preparación: falta configurar su carpeta de emisión. Puedes continuar trabajando con Quality.";
    } catch (error) {
      byId("starlab-status").classList.add("is-unavailable");
      byId("starlab-status").textContent = error.message;
    }
    render();
  }
  async function choose(company) {
    if (company !== selected && locked()) return;
    selected = company;
    quality.hidden = company !== "quality";
    starlab.hidden = company !== "starlab";
    document.body.classList.toggle("company-starlab", company === "starlab");
    for (const [name, button] of Object.entries(buttons)) {
      button.setAttribute("aria-pressed", String(name === company));
      button.classList.toggle("is-selected", name === company);
    }
    byId("active-company-footer").textContent = company === "quality"
      ? "Quality Control Perú S.A.C." : "Starlab Perú S.A.C.";
    if (company === "starlab") await loadConfiguration();
  }
  buttons.quality.addEventListener("click", () => choose("quality"));
  buttons.starlab.addEventListener("click", () => choose("starlab"));
  new MutationObserver(updateLock).observe(byId("file-list"), { childList: true, subtree: true });
  for (const anchor of document.querySelectorAll('a[href="#preparar"], a[href="#guia"]')) {
    anchor.addEventListener("click", event => {
      if (selected !== "starlab") return;
      event.preventDefault();
      const target = anchor.getAttribute("href") === "#guia" ? "starlab-guia" : "starlab-preparar";
      byId(target).scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  function addFiles(incoming) {
    if (busy || !ready || selected !== "starlab") return;
    const errors = [];
    for (const file of incoming) {
      if (!/\.(pdf|xlsx|xlsm)$/i.test(file.name)) { errors.push("Selecciona un PDF o un Excel (.xlsx o .xlsm)."); continue; }
      if (file.size > 15 * 1024 * 1024) { errors.push(file.name + ": supera los 15 MB."); continue; }
      if (files.length >= 20) { errors.push("El lote de Starlab admite hasta 20 documentos."); break; }
      if (!files.some(old => old.name === file.name && old.size === file.size && old.lastModified === file.lastModified)) files.push(file);
    }
    message(errors.join(" "));
    render();
  }
  byId("starlab-files").addEventListener("change", event => {
    addFiles(event.target.files);
    event.target.value = "";
  });
  const dropzone = byId("starlab-dropzone");
  let dragDepth = 0;
  dropzone.addEventListener("dragenter", event => {
    event.preventDefault();
    if (busy || !ready) return;
    dragDepth++;
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragover", event => {
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = busy || !ready ? "none" : "copy";
  });
  dropzone.addEventListener("dragleave", event => {
    event.preventDefault();
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) dropzone.classList.remove("dragover");
  });
  dropzone.addEventListener("drop", event => {
    event.preventDefault();
    dragDepth = 0;
    dropzone.classList.remove("dragover");
    addFiles(event.dataTransfer?.files || []);
  });

  function resultCard(file, result, error) {
    const card = document.createElement("article");
    card.className = "result-card" + (error ? " failed" : "");
    const title = document.createElement("strong");
    title.textContent = "STARLAB · " + file.name;
    const detail = document.createElement("p");
    detail.textContent = error || (result.stampPages?.[0] > result.originalPages
      ? "QR en la hoja de verificación al final del PDF."
      : "PDF de Starlab listo para descargar.");
    card.append(title, detail);
    if (result) {
      const actions = document.createElement("div");
      actions.className = "actions";
      for (const [label, href] of [["Descargar PDF", result.downloadUrl], ["Abrir PDF emitido", result.driveUrl || result.verificationUrl]]) {
        const link = document.createElement("a");
        link.textContent = label;
        link.href = href;
        if (label !== "Descargar PDF") { link.target = "_blank"; link.rel = "noopener"; }
        actions.append(link);
      }
      card.append(actions);
    }
    byId("starlab-result-list").append(card);
  }

  byId("starlab-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (busy || !ready || !files.length) return;
    const retry = files.some(file => positions.has(file));
    if (!retry) {
      positions = new WeakMap();
      nextPosition = 0;
      links.clear();
      byId("starlab-result-list").replaceChildren();
    } else byId("starlab-result-list").querySelectorAll(".failed").forEach(card => card.remove());
    for (const file of files) if (!positions.has(file)) positions.set(file, nextPosition++);
    busy = true;
    message("");
    render();
    byId("starlab-results").hidden = false;
    const batch = [...files], failed = [];
    const background = byId("starlab-background").value;
    const progress = byId("starlab-progress");
    let completed = 0;
    try {
      for (const [index, file] of batch.entries()) {
        const form = new FormData();
        form.append(/\.pdf$/i.test(file.name) ? "pdf" : "excel", file);
        form.append("fondo", background);
        const started = Date.now();
        const updateProgress = () => {
          const seconds = Math.floor((Date.now() - started) / 1000);
          const elapsed = seconds > 0 ? ` · ${seconds} s` : "";
          const waiting = seconds >= 30 ? " · En proceso o esperando turno. Mantén esta pestaña abierta." : "";
          progress.textContent = `Preparando Starlab ${index + 1} de ${batch.length}: ${file.name}${elapsed}${waiting}`;
        };
        updateProgress();
        const timer = setInterval(updateProgress, 1000);
        try {
          const response = await fetch("/api/starlab/documents", { method: "POST", body: form });
          const result = await response.json();
          if (!response.ok) throw new Error(result.detail || "No se pudo emitir el PDF de Starlab.");
          resultCard(file, result);
          if (window.QCPLinksExcel?.isDriveLink(result.driveUrl)) {
            links.set(positions.get(file), { filename: result.filename, driveUrl: result.driveUrl });
          }
          completed++;
        } catch (error) {
          failed.push(file);
          resultCard(file, null, error.message);
        } finally {
          clearInterval(timer);
        }
      }
    } finally {
      files = failed;
      busy = false;
      progress.textContent = completed + " de " + batch.length + " documentos de Starlab preparados."
        + (failed.length ? " Puedes reintentar los pendientes." : "");
      render();
    }
  });
  byId("starlab-download-links").addEventListener("click", () => {
    if (busy || !links.size) return;
    try {
      const rows = [...links].sort(([a], [b]) => a - b).map(([, row]) => row);
      const url = URL.createObjectURL(window.QCPLinksExcel.create(rows));
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "Enlaces_Starlab.xlsx";
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch { message("No se pudo crear el Excel de enlaces de Starlab."); }
  });
  render();

  const greeting = byId("holiday-greeting");
  if (greeting) {
    const month = new Intl.DateTimeFormat("en-US", { timeZone: "America/Lima", month: "numeric" });
    const snow = byId("holiday-snow");
    const toggle = byId("snow-toggle");
    greeting.hidden = snow.hidden = month.format(Date.now()) !== "12";
    toggle.addEventListener("click", () => {
      snow.hidden = !snow.hidden;
      toggle.textContent = snow.hidden ? "Activar nieve" : "Pausar nieve";
    });
  }
})();
