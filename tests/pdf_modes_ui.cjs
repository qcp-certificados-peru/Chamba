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
    this.value = "";
    this.files = [];
    this.hidden = false;
    this.disabled = false;
    this.className = "";
    this.classList = { add() {}, remove() {} };
  }
  append(...nodes) {
    for (const node of nodes) {
      node.parent = this;
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  setAttribute(key, value) { this[key] = value; }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  async fire(name) {
    return this.listeners.get(name)?.({ target: this, preventDefault() {} });
  }
  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this);
    this.parent = null;
  }
  querySelectorAll(selector) {
    return walk(this).filter(node => selector.startsWith(".")
      && node.className.split(" ").includes(selector.slice(1)));
  }
  click() {}
}
function walk(root) {
  return root.children.flatMap(child => [child, ...walk(child)]);
}
const tick = () => new Promise(resolve => setImmediate(resolve));
const source = fs.readFileSync(path.join(__dirname, "../app/static/app.js"), "utf8");

async function portal({ retry = false, automatic = false, downloadErrors = [], issueErrors = [] } = {}) {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  const requests = [];
  const blobs = new Map();
  const archives = [];
  const downloaded = [];
  const issued = new Map();
  const confirmations = [];
  const decisions = [];
  const dialog = get("zip-confirmation");
  dialog.showModal = () => {
    confirmations.push(get("zip-missing").children.map(node => node.textContent));
    dialog.returnValue = decisions.shift() || "cancel";
    dialog.fire("close");
  };
  let reportAttempts = 0;
  const context = {
    document: {
      getElementById: get,
      createElement(tag) {
        const node = new Element(tag);
        if (tag === "a") node.click = () => archives.push(blobs.get(node.href));
        return node;
      },
      createElementNS: (_, tag) => new Element(tag),
      createTextNode: text => Object.assign(new Element("#text"), { textContent: text }),
      body: new Element("body"),
    },
    window: { QCPLinksExcel: {
      isDriveLink: value => typeof value === "string" && value.startsWith("https://drive.google.com/file/d/"),
    } },
    FormData, Date, Map, WeakMap, console, Blob, TextEncoder,
    setInterval: () => 1, clearInterval() {}, setTimeout: fn => fn(), clearTimeout,
    URL: {
      createObjectURL(blob) { const url = "blob:test-" + blobs.size; blobs.set(url, blob); return url; },
      revokeObjectURL(url) { blobs.delete(url); },
    },
    fetch: async (url, options) => {
      if (url === "/api/config") return new Response(JSON.stringify({
        uploadsEnabled: true,
        localMode: false, storageBackend: "drive",
        certificateCodePattern: "QCP-[0-9]{4}-[0-9]{4}",
        maxCodeLength: 40,
        certificateBackgrounds: [
          { value: "acreditado", label: "Acreditado", available: true },
          { value: "no_acreditado", label: "No acreditado", available: true },
        ],
      }), { headers: { "Content-Type": "application/json" } });
      if (issued.has(url)) {
        const pdf = issued.get(url);
        downloaded.push(pdf);
        assert.equal(options.body, undefined);
        const failure = downloadErrors.shift();
        if (failure) return failure;
        return new Response(pdf, { headers: { "Content-Type": "application/pdf" } });
      }
      const form = options.body;
      const filename = form.get("pdf").name;
      const detected = !automatic || filename === "review.pdf" ? "review" :
        filename.startsWith("certificate") ? "certificate" : "report";
      if (url === "/api/pdf/inspect") return Response.json({ kind: detected });
      assert.equal(url, "/api/certificates");
      const requested = form.get("modoPdf");
      const mode = requested === "auto" ? detected : requested;
      requests.push({ mode: requested, background: form.get("tipoCertificado"), filename });
      if (mode === "background" || mode === "report") {
        reportAttempts++;
        if (retry && reportAttempts === 1) {
          return new Response(JSON.stringify({ detail: "Reintentar descarga" }),
            { status: 503, headers: { "Content-Type": "application/json" } });
        }
        const response = new Response("%PDF-1.7\n" + filename,
          { headers: { "Content-Type": "application/pdf", "X-Processing-Mode": "background-only",
            "X-Pdf-Kind": mode, "X-Background-Pages": "2" } });
        response.json = () => { throw new Error("A report download must not be parsed as JSON"); };
        return response;
      }
      assert.equal(mode, "certificate");
      const issueError = issueErrors.shift();
      if (issueError instanceof Error) throw issueError;
      if (issueError) return issueError;
      const downloadUrl = "/api/certificates/" + issued.size + "/download?key=test";
      issued.set(downloadUrl, "%PDF-1.7\n" + form.get("tipoCertificado") + " " + filename);
      return new Response(JSON.stringify({
        id: "synthetic-certificate", filename, sourceType: "pdf",
        finalCode: "QCP-2026-0001", warnings: [], formatPreserved: true,
        downloadUrl,
        driveUrl: "https://drive.google.com/file/d/SIN_VALIDEZ/view",
        qrMode: "drive-direct",
      }), { status: 201, headers: { "Content-Type": "application/json" } });
    },
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../app/static/zip.js"), "utf8"), context);
  vm.runInNewContext(source, context, { filename: "app.js" });
  for (let i = 0; i < 4; i++) await tick();
  return { get, blobs, requests, archives, downloaded, confirmations, decisions };
}

async function scenario(retry) {
  const { get, blobs, requests } = await portal({ retry });
  const report = new File(["%PDF-"], "informe-sin-titulo-exacto.pdf", { type: "application/pdf" });
  const certificate = new File(["%PDF-"], "certificate.pdf", { type: "application/pdf" });
  get("document-files").files = retry ? [report] : [report, certificate];
  await get("document-files").fire("change");
  await tick();
  assert.equal(get("submit").disabled, true);
  const modeElements = () => walk(get("file-list")).filter(node => node.className.includes("pdf-mode-select"));
  const backgroundElements = () => walk(get("file-list")).filter(node => node.className.includes("type-select"));
  assert.equal(modeElements().length, retry ? 1 : 2);
  modeElements()[0].value = "background";
  await modeElements()[0].fire("change");
  if (!retry) {
    modeElements()[1].value = "certificate";
    await modeElements()[1].fire("change");
  }
  for (let i = 0; i < backgroundElements().length; i++) {
    const element = backgroundElements()[i];
    element.value = i ? "acreditado" : "no_acreditado";
    await element.fire("change");
  }
  assert.equal(get("submit").disabled, false);
  await get("certificate-form").fire("submit");
  if (retry) {
    assert.equal(modeElements()[0].value, "background");
    assert.equal(backgroundElements()[0].value, "no_acreditado");
    await get("certificate-form").fire("submit");
  }
  assert.equal(requests[0].mode, "background");
  assert.equal(requests[0].background, "no_acreditado");
  const links = walk(get("result-list")).filter(node => node.tagName === "A");
  const reportLink = links.find(link => link.href?.startsWith("blob:"));
  assert.ok(reportLink, "A direct PDF download must be rendered");
  assert.equal(reportLink.download, report.name);
  assert.ok((await blobs.get(reportLink.href).text()).startsWith("%PDF-"));
  const driveLinks = links.filter(link => link.href?.startsWith("https://drive.google.com/"));
  assert.equal(driveLinks.length, retry ? 0 : 1);
  assert.equal(get("batch-export").hidden, retry);
  assert.equal(get("report-export").hidden, true);
  if (retry) assert.deepEqual(requests.map(row => row.mode), ["background", "background"]);
  else assert.deepEqual(requests.map(row => row.mode), ["background", "certificate"]);
}

async function mixedBatch(directory) {
  const { get, requests, archives, decisions, confirmations } = await portal({ automatic: true, retry: true });
  const names = Array.from({ length: 22 }, (_, i) => "Perú " + i + ".pdf");
  names.push("PERÚ 1.pdf", "../anexo.pdf", "certificate.pdf", "review.pdf");
  get("document-files").files = names.map(name => new File(["%PDF-"], name));
  await get("document-files").fire("change");
  await tick();
  const list = get("file-list");
  assert.equal(list.children.length, names.length);
  assert.equal(list.querySelectorAll(".needs-review").length, 1);
  assert.equal(list.querySelectorAll(".type-select").length, 1);
  const [background] = list.querySelectorAll(".type-select");
  background.value = "acreditado";
  await background.fire("change");
  assert.equal(get("submit").disabled, false);
  await get("certificate-form").fire("submit");
  assert.deepEqual(requests.map(r => r.filename), names.slice(0, -1));
  assert.ok(requests.slice(0, -1).every(r => r.mode === "auto" && r.background === null));
  assert.equal(requests.at(-1).background, "acreditado");
  assert.match(get("progress").textContent, /Perú 0\.pdf.*review\.pdf/);
  assert.equal(list.children.length, 2);
  assert.equal(get("report-export").hidden, false);
  assert.equal(get("batch-export").hidden, false);
  const save = async name => {
    assert.equal(get("download-reports").disabled, false);
    await get("download-reports").fire("click");
    const blob = archives.pop();
    assert.equal(blob.type, "application/zip");
    fs.writeFileSync(path.join(directory, name), Buffer.from(await blob.arrayBuffer()));
  };
  await get("download-reports").fire("click");
  assert.equal(archives.length, 0);
  assert.deepEqual(confirmations[0], ["Perú 0.pdf · Por preparar", "review.pdf · Por preparar"]);
  decisions.push("download");
  await save("partial.zip");
  const review = list.querySelectorAll(".pdf-mode-select")[1];
  review.value = "report";
  await review.fire("change");
  await get("certificate-form").fire("submit");
  assert.deepEqual(requests.slice(25).map(r => r.filename), [names[0], "review.pdf"]);
  assert.equal(list.children.length, 0);
  await save("complete.zip");
  await get("download-all").fire("click");
  fs.writeFileSync(path.join(directory, "all.zip"), Buffer.from(await archives.pop().arrayBuffer()));
  get("document-files").files = [new File(["%PDF-"], "next.pdf")];
  await get("document-files").fire("change");
  await tick();
  await get("certificate-form").fire("submit");
  assert.equal(get("batch-export").hidden, true);
  assert.equal(get("download-all").hidden, true);
  await save("new.zip");
  assert.equal(confirmations.length, 2);
}

async function certificatesOnly(directory, type) {
  const { get, requests, archives, downloaded, confirmations } = await portal({ automatic: true });
  const names = Array.from({ length: 50 }, (_, i) => "certificate-" + i + ".pdf");
  get("document-files").files = names.map(name => new File(["%PDF-"], name));
  await get("document-files").fire("change");
  await tick();
  for (const picker of get("file-list").querySelectorAll(".type-select")) {
    picker.value = type;
    await picker.fire("change");
  }
  await get("certificate-form").fire("submit");
  assert.equal(get("download-all").hidden, false);
  assert.equal(get("report-export").hidden, true);
  assert.equal(downloaded.length, 0, "Preparing a batch should not prefetch any PDF");
  await get("download-all").fire("click");
  assert.equal(requests.length, names.length);
  assert.equal(downloaded.length, names.length);
  assert.equal(archives.length, 1);
  assert.equal(confirmations.length, 0);
  fs.writeFileSync(path.join(directory, type + ".zip"), Buffer.from(await archives[0].arrayBuffer()));
  await get("download-all").fire("click");
  assert.equal(archives.length, 2);
  assert.equal(requests.length, names.length);
  assert.equal(downloaded.length, names.length);
  assert.deepEqual(await archives[1].arrayBuffer(), await archives[0].arrayBuffer());
}

async function unconfirmedIssue() {
  const { get, requests, archives, downloaded, confirmations } = await portal({
    automatic: true, issueErrors: [null, new TypeError("connection lost"),
      Response.json({ detail: "Corregir el documento" }, { status: 422 })],
  });
  const names = ["certificate-1.pdf", "certificate-2.pdf", "certificate-3.pdf"];
  get("document-files").files = names.map(name => new File(["%PDF-"], name));
  await get("document-files").fire("change");
  await tick();
  const list = get("file-list");
  for (const picker of list.querySelectorAll(".type-select")) {
    picker.value = "acreditado";
    await picker.fire("change");
  }
  const prepare = () => get("certificate-form").fire("submit");
  await prepare();
  assert.equal(downloaded.length, 0);
  assert.equal(list.querySelectorAll(".drive-check").length, 1);
  await get("download-all").fire("click");
  assert.deepEqual(confirmations[0], ["certificate-3.pdf · Por preparar", "certificate-2.pdf · Emisión sin confirmar"]);
  assert.equal(get("retry-zip").hidden, true);
  assert.equal(archives.length, 0);
  await prepare();
  assert.deepEqual(requests.map(r => r.filename), [...names, names[2]]);
  assert.equal(get("submit").disabled, true);
  await prepare();
  assert.equal(requests.length, 4);
  const check = list.querySelectorAll(".drive-check")[0].children[0];
  check.checked = true;
  await check.fire("change");
  assert.equal(get("submit").disabled, false);
  await prepare();
  assert.deepEqual(requests.map(r => r.filename), [...names, names[2], names[1]]);
  await get("download-all").fire("click");
  assert.equal(downloaded.length, 3);
  assert.equal(archives.length, 1);
  assert.equal(confirmations.length, 1);
}

async function retryOnlyMissing() {
  const { get, requests, archives, downloaded, confirmations, decisions } = await portal({
    automatic: true, downloadErrors: [null, new Response("missing", { status: 503 })],
  });
  const names = ["certificate-1.pdf", "certificate-2.pdf", "certificate-3.pdf"];
  get("document-files").files = names.map(name => new File(["%PDF-"], name));
  await get("document-files").fire("change");
  await tick();
  for (const picker of get("file-list").querySelectorAll(".type-select")) {
    picker.value = "no_acreditado";
    await picker.fire("change");
  }
  await get("certificate-form").fire("submit");
  decisions.push("retry");
  await get("download-all").fire("click");
  assert.deepEqual(confirmations, [["certificate-2.pdf · Error de descarga"]]);
  assert.equal(archives.length, 1);
  assert.equal(requests.length, names.length);
  assert.deepEqual(downloaded.map(value => value.split(" ").pop()), [...names, names[1]]);
}

async function accreditedBatch(directory) {
  const { get, requests, archives, downloaded, confirmations, decisions } = await portal({ downloadErrors: [
    null, new Response("No disponible", { status: 503 }),
    new Response("<html>error</html>", { headers: { "Content-Type": "text/html" } }),
    new Response("", { headers: { "Content-Type": "application/pdf" } }),
  ] });
  const names = ["Medidor.pdf", "MEDIDOR.pdf", "Anexo.pdf"];
  get("document-files").files = names.map(name => new File(["%PDF-"], name));
  await get("document-files").fire("change");
  await tick();
  const list = get("file-list");
  for (const [i, mode] of ["certificate", "certificate", "background"].entries()) {
    const picker = list.querySelectorAll(".pdf-mode-select")[i];
    picker.value = mode;
    await picker.fire("change");
    const background = list.querySelectorAll(".type-select")[i];
    background.value = i === 1 ? "no_acreditado" : "acreditado";
    await background.fire("change");
  }
  await get("certificate-form").fire("submit");
  assert.equal(get("pdf-export").hidden, false);
  assert.equal(get("download-all").hidden, false);
  assert.equal(get("report-export").hidden, true);
  assert.equal(downloaded.length, 0);
  for (let i = 0; i < 2; i++) {
    await get("download-all").fire("click");
    assert.equal(archives.length, 0, "Do not silently skip a failed download");
    assert.deepEqual(confirmations[i], ["MEDIDOR.pdf · Error de descarga"]);
    assert.match(get("zip-status").textContent, /cancelada/);
    assert.equal(get("download-all").disabled, false);
  }
  decisions.push("download");
  await get("download-all").fire("click");
  assert.equal(archives.length, 1);
  assert.match(get("zip-status").textContent, /ZIP parcial preparado con 2 PDF/);
  fs.writeFileSync(path.join(directory, "accepted-partial.zip"), Buffer.from(await archives.pop().arrayBuffer()));
  await Promise.all([get("download-all").fire("click"), get("download-all").fire("click")]);
  assert.equal(archives.length, 1);
  assert.equal(downloaded.length, 5);
  assert.equal(downloaded.filter(name => name.endsWith(" Medidor.pdf")).length, 1);
  assert.equal(requests.length, 3, "Downloading must never issue a certificate again");
  fs.writeFileSync(path.join(directory, "certificates.zip"), Buffer.from(await archives.pop().arrayBuffer()));
}

(async () => {
  await scenario(false);
  await scenario(true);
  await unconfirmedIssue();
  await retryOnlyMissing();
  if (process.argv[2]) {
    await mixedBatch(process.argv[2]);
    await accreditedBatch(process.argv[2]);
    await certificatesOnly(process.argv[2], "acreditado");
    await certificatesOnly(process.argv[2], "no_acreditado");
  }
  console.log("PDF modes: mixed batch, direct download, Drive isolation and retry passed");
})().catch(error => { console.error(error); process.exitCode = 1; });
