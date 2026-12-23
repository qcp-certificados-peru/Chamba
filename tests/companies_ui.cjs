"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.listeners = new Map();
    this.textContent = "";
    this.files = [];
    this.hidden = false;
    this.disabled = false;
    this.className = "";
    const classes = new Set();
    this.classList = {
      add(name) { classes.add(name); },
      remove(name) { classes.delete(name); },
      contains(name) { return classes.has(name); },
      toggle(name, value) { if (value) classes.add(name); else classes.delete(name); },
    };
  }
  append(...nodes) {
    for (const node of nodes) { node.parent = this; this.children.push(node); }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  setAttribute(key, value) { this[key] = value; }
  getAttribute(key) { return this[key]; }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  async fire(name, extra = {}) { return this.listeners.get(name)?.({ target: this, preventDefault() {}, ...extra }); }
  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this);
  }
  querySelectorAll(selector) {
    return walk(this).filter(node => selector.startsWith(".")
      && node.className.split(" ").includes(selector.slice(1)));
  }
  scrollIntoView() { this.scrollCount = (this.scrollCount || 0) + 1; }
  click() {}
}
function walk(root) { return root.children.flatMap(child => [child, ...walk(child)]); }
const tick = () => new Promise(resolve => setImmediate(resolve));
const source = fs.readFileSync(path.join(__dirname, "../app/static/companies.js"), "utf8");

async function scenario(ready, { dropped = false, excel = false, retryUpload = false, december = false } = {}) {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  const requests = [], exports = [];
  const filename = excel ? "starlab-synthetic.xlsm" : "starlab-synthetic.pdf";
  const published = "starlab-synthetic.pdf";
  const background = excel ? "non-accredited" : "preserve";
  const prepareLink = new Element("a"), guideLink = new Element("a");
  prepareLink.setAttribute("href", "#preparar");
  guideLink.setAttribute("href", "#guia");
  let notifyQuality, finishUpload, timer;
  // Same UTC date, either side of midnight in Lima at the end of December.
  let now = Date.parse(december ? "2027-01-01T04:59:00Z" : "2027-01-01T05:01:00Z");
  const context = {
    document: {
      getElementById: get, createElement: tag => new Element(tag),
      querySelectorAll: () => [prepareLink, guideLink], body: new Element("body"),
    },
    MutationObserver: class {
      constructor(callback) { notifyQuality = callback; }
      observe(target) { assert.equal(target, get("file-list")); }
    },
    window: { QCPLinksExcel: {
      isDriveLink: value => typeof value === "string" && value.startsWith("https://drive.google.com/file/d/"),
      create(rows) { exports.push(rows); return new Blob(["synthetic links"]); },
    } },
    FormData, Date: { now: () => now }, Map, WeakMap,
    setInterval: (callback, delay) => {
      assert.equal(delay, 1000);
      assert.equal(timer, undefined, "There must be only one active timer");
      timer = callback;
      return callback;
    },
    clearInterval: interval => {
      assert.equal(interval, timer);
      timer = undefined;
    },
    setTimeout: callback => { callback(); return 1; },
    URL: { createObjectURL: () => "blob:synthetic", revokeObjectURL() {} },
    fetch: async (url, options) => {
      requests.push({ url, options });
      if (url === "/api/starlab/config") {
        return new Response(JSON.stringify({
          ready, backend: "drive", backgroundOptions: [{ value: "non-accredited", available: ready }],
        }));
      }
      assert.equal(url, "/api/starlab/documents", "Starlab must never submit to Quality");
      assert.equal(options.method, "POST");
      assert.equal(options.body.get("fondo"), background);
      assert.equal(options.body.get(excel ? "excel" : "pdf").name, filename);
      assert.equal(options.body.get(excel ? "pdf" : "excel"), null);
      const uploadFailed = await new Promise(resolve => { finishUpload = resolve; });
      if (uploadFailed) return new Response(JSON.stringify({ detail: "Error de prueba" }), { status: 422 });
      return new Response(JSON.stringify({
        company: "starlab", filename: published,
        downloadUrl: "/api/starlab/documents/synthetic/download",
        driveUrl: "https://drive.google.com/file/d/SYNTHETIC_STARLAB/view",
        verificationUrl: "https://drive.google.com/file/d/SYNTHETIC_STARLAB/view",
      }), { status: 201 });
    },
  };
  get("quality-workspace").hidden = false;
  get("starlab-workspace").hidden = true;
  get("starlab-background").value = background;
  const qualityResult = new Element("article");
  qualityResult.textContent = "Previously issued Quality certificate";
  get("result-list").append(qualityResult);
  vm.runInNewContext(source, context, { filename: "companies.js" });
  assert.equal(get("holiday-greeting").hidden, !december);
  assert.equal(get("holiday-snow").hidden, !december);
  if (december) {
    await get("snow-toggle").fire("click");
    assert.equal(get("holiday-snow").hidden, true);
    assert.equal(get("snow-toggle").textContent, "Activar nieve");
    await get("snow-toggle").fire("click");
    assert.equal(get("holiday-snow").hidden, false);
    assert.equal(get("snow-toggle").textContent, "Pausar nieve");
  }

  let qualityNavigationPrevented = false;
  await prepareLink.fire("click", { preventDefault() { qualityNavigationPrevented = true; } });
  assert.equal(qualityNavigationPrevented, false, "Quality navigation must retain its original target");
  assert.equal(requests.length, 0, "Default Quality must make no Starlab network request");
  assert.equal(get("quality-workspace").hidden, false);
  const pendingQualityFile = new Element();
  get("file-list").append(pendingQualityFile);
  notifyQuality();
  assert.equal(get("select-starlab").disabled, true);
  await get("select-starlab").fire("click");
  assert.equal(requests.length, 0, "A queued Quality batch cannot be switched to Starlab");
  pendingQualityFile.remove();
  notifyQuality();
  await get("select-starlab").fire("click");
  for (let i = 0; i < 4; i++) await tick();
  assert.equal(get("quality-workspace").hidden, true);
  assert.equal(get("starlab-workspace").hidden, false);
  assert.equal(get("active-company-footer").textContent, "Starlab Perú S.A.C.");
  await prepareLink.fire("click");
  await guideLink.fire("click");
  assert.equal(get("starlab-preparar").scrollCount, 1, "Preparation must scroll past the new hero to Starlab's form");
  assert.equal(get("starlab-guia").scrollCount, 1, "Guide navigation must open Starlab's own instructions");
  assert.equal(get("starlab-files").disabled, !ready);
  assert.equal(get("starlab-non-accredited").disabled, !ready);
  assert.equal(get("starlab-submit").disabled, true);
  assert.equal(requests.length, 1);
  if (!ready) {
    await get("starlab-dropzone").fire("drop", { dataTransfer: {
      files: [new File(["%PDF-synthetic"], "starlab-synthetic.pdf")],
    } });
    assert.equal(get("starlab-file-list").children.length, 0);
    assert.equal(get("starlab-status").classList.contains("is-unavailable"), true);
    await get("starlab-form").fire("submit");
    assert.equal(requests.length, 1, "Unconfigured Starlab cannot emit to the Quality folder");
    await get("select-quality").fire("click");
    assert.equal(get("quality-workspace").hidden, false);
    assert.equal(get("select-quality").disabled, false);
    assert.equal(get("result-list").children[0], qualityResult);
    return;
  }

  get("starlab-files").files = [new File(["not an Excel"], "pending.xls")];
  await get("starlab-files").fire("change");
  assert.match(get("starlab-error").textContent, /Excel/);
  assert.equal(get("starlab-submit").disabled, true);
  const file = new File(["synthetic upload"], filename);
  if (dropped) {
    const zone = get("starlab-dropzone");
    await zone.fire("dragenter");
    await zone.fire("dragenter");
    await zone.fire("dragleave");
    assert.equal(zone.classList.contains("dragover"), true, "Nested children must not flicker");
    await zone.fire("dragleave");
    assert.equal(zone.classList.contains("dragover"), false);
    await zone.fire("dragenter");
    await zone.fire("drop", { dataTransfer: { files: [file] } });
    assert.equal(zone.classList.contains("dragover"), false);
    await zone.fire("drop", { dataTransfer: { files: [file] } });
    assert.equal(get("starlab-file-list").children.length, 1, "Dropping twice must not duplicate the upload");
  } else {
    get("starlab-files").files = [file];
    await get("starlab-files").fire("change");
  }
  assert.equal(get("starlab-selection-summary").hidden, false);
  assert.equal(get("starlab-file-count").textContent, "1 archivo seleccionado");
  assert.equal(get("starlab-submit").disabled, false);
  assert.equal(get("select-quality").disabled, true);
  await get("select-quality").fire("click");
  assert.equal(get("quality-workspace").hidden, true);
  let submission = get("starlab-form").fire("submit");
  for (let i = 0; i < 4; i++) await tick();
  assert.equal(get("select-quality").disabled, true, "Keep company fixed while emission runs");
  assert.equal(get("starlab-files").disabled, true);
  assert.equal(get("starlab-background").disabled, true);
  await get("starlab-dropzone").fire("drop", { dataTransfer: {
    files: [new File(["%PDF-synthetic"], "must-not-enter-while-busy.pdf")],
  } });
  assert.equal(get("starlab-file-list").children.length, 1);
  const progress = get("starlab-progress");
  const initialProgress = `Preparando Starlab 1 de 1: ${filename}`;
  assert.equal(progress.textContent, initialProgress);
  now += 3000;
  timer();
  assert.equal(progress.textContent, initialProgress + " · 3 s");
  now += 27000;
  timer();
  assert.match(progress.textContent, /30 s · En proceso o esperando turno/);
  if (retryUpload) {
    finishUpload(true);
    await submission;
    assert.equal(timer, undefined, "An error must stop the timer");
    assert.match(progress.textContent, /Puedes reintentar/);
    submission = get("starlab-form").fire("submit");
    assert.equal(progress.textContent, initialProgress, "The timer starts over on retry");
    now += 1000;
    timer();
    assert.equal(progress.textContent, initialProgress + " · 1 s");
  }
  finishUpload();
  await submission;
  assert.equal(timer, undefined, "A successful upload must stop the timer");
  assert.equal(progress.textContent, "1 de 1 documentos de Starlab preparados.");
  assert.equal(get("select-quality").disabled, false);
  assert.equal(get("starlab-file-list").children.length, 0);
  assert.equal(get("starlab-selection-summary").hidden, true);
  assert.equal(get("starlab-result-list").children.length, 1);
  assert.match(get("starlab-result-list").children[0].children[0].textContent, /^STARLAB/);
  assert.equal(get("result-list").children[0], qualityResult);
  assert.equal(get("starlab-export").hidden, false);
  await get("starlab-download-links").fire("click");
  assert.equal(exports.length, 1);
  assert.equal(exports[0].length, 1);
  assert.equal(exports[0][0].filename, published);
  assert.equal(exports[0][0].driveUrl, "https://drive.google.com/file/d/SYNTHETIC_STARLAB/view");
  await get("select-quality").fire("click");
  assert.equal(get("quality-workspace").hidden, false);
  assert.equal(get("starlab-workspace").hidden, true);
  assert.equal(get("result-list").children[0], qualityResult);
  assert.equal(requests.filter(request => request.url === "/api/starlab/config").length, 1);
}

(async () => {
  await scenario(true, { december: true });
  await scenario(true, { dropped: true });
  await scenario(true, { excel: true, retryUpload: true });
  await scenario(false);
  console.log("Company isolation: selection and drag-and-drop upload, nested drag events, duplicate protection, busy guard, export and setup failure passed");
})().catch(error => { console.error(error); process.exitCode = 1; });
