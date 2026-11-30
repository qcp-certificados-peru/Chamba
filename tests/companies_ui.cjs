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
    this.classList = { toggle() {} };
  }
  append(...nodes) {
    for (const node of nodes) { node.parent = this; this.children.push(node); }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  setAttribute(key, value) { this[key] = value; }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  async fire(name) { return this.listeners.get(name)?.({ target: this, preventDefault() {} }); }
  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this);
  }
  querySelectorAll(selector) {
    return walk(this).filter(node => selector.startsWith(".")
      && node.className.split(" ").includes(selector.slice(1)));
  }
  scrollIntoView() {}
  click() {}
}
function walk(root) { return root.children.flatMap(child => [child, ...walk(child)]); }
const tick = () => new Promise(resolve => setImmediate(resolve));
const source = fs.readFileSync(path.join(__dirname, "../app/static/companies.js"), "utf8");

async function scenario(ready) {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  const requests = [], exports = [];
  let notifyQuality, finishUpload;
  const context = {
    document: {
      getElementById: get, createElement: tag => new Element(tag),
      querySelectorAll: () => [], body: new Element("body"),
    },
    MutationObserver: class {
      constructor(callback) { notifyQuality = callback; }
      observe(target) { assert.equal(target, get("file-list")); }
    },
    window: { QCPLinksExcel: {
      isDriveLink: value => typeof value === "string" && value.startsWith("https://drive.google.com/file/d/"),
      create(rows) { exports.push(rows); return new Blob(["synthetic links"]); },
    } },
    FormData, Date, Map, WeakMap,
    setTimeout: callback => { callback(); return 1; },
    URL: { createObjectURL: () => "blob:synthetic", revokeObjectURL() {} },
    fetch: async (url, options) => {
      requests.push({ url, options });
      if (url === "/api/starlab/config") {
        return new Response(JSON.stringify({ ready, backend: "drive" }));
      }
      assert.equal(url, "/api/starlab/documents", "Starlab must never submit to Quality");
      assert.equal(options.method, "POST");
      assert.equal(options.body.get("fondo"), "preserve");
      assert.equal(options.body.get("pdf").name, "starlab-synthetic.pdf");
      await new Promise(resolve => { finishUpload = resolve; });
      return new Response(JSON.stringify({
        company: "starlab", filename: "starlab-synthetic.pdf",
        downloadUrl: "/api/starlab/documents/synthetic/download",
        driveUrl: "https://drive.google.com/file/d/SYNTHETIC_STARLAB/view",
        verificationUrl: "https://drive.google.com/file/d/SYNTHETIC_STARLAB/view",
      }), { status: 201 });
    },
  };
  get("quality-workspace").hidden = false;
  get("starlab-workspace").hidden = true;
  const qualityResult = new Element("article");
  qualityResult.textContent = "Previously issued Quality certificate";
  get("result-list").append(qualityResult);
  vm.runInNewContext(source, context, { filename: "companies.js" });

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
  assert.equal(get("starlab-files").disabled, !ready);
  assert.equal(get("starlab-submit").disabled, true);
  assert.equal(requests.length, 1);
  if (!ready) {
    await get("starlab-form").fire("submit");
    assert.equal(requests.length, 1, "Unconfigured Starlab cannot emit to the Quality folder");
    await get("select-quality").fire("click");
    assert.equal(get("quality-workspace").hidden, false);
    assert.equal(get("select-quality").disabled, false);
    assert.equal(get("result-list").children[0], qualityResult);
    return;
  }

  get("starlab-files").files = [new File(["not an Excel"], "pending.xlsx")];
  await get("starlab-files").fire("change");
  assert.match(get("starlab-error").textContent, /Excel/);
  assert.equal(get("starlab-submit").disabled, true);
  get("starlab-files").files = [new File(["%PDF-synthetic"], "starlab-synthetic.pdf")];
  await get("starlab-files").fire("change");
  assert.equal(get("starlab-submit").disabled, false);
  assert.equal(get("select-quality").disabled, true);
  await get("select-quality").fire("click");
  assert.equal(get("quality-workspace").hidden, true);
  const submission = get("starlab-form").fire("submit");
  for (let i = 0; i < 4; i++) await tick();
  assert.equal(get("select-quality").disabled, true, "Keep company fixed while emission runs");
  assert.equal(get("starlab-files").disabled, true);
  finishUpload();
  await submission;
  assert.equal(get("select-quality").disabled, false);
  assert.equal(get("starlab-file-list").children.length, 0);
  assert.equal(get("starlab-result-list").children.length, 1);
  assert.match(get("starlab-result-list").children[0].children[0].textContent, /^STARLAB/);
  assert.equal(get("result-list").children[0], qualityResult);
  assert.equal(get("starlab-export").hidden, false);
  await get("starlab-download-links").fire("click");
  assert.equal(exports.length, 1);
  assert.equal(exports[0].length, 1);
  assert.equal(exports[0][0].filename, "starlab-synthetic.pdf");
  assert.equal(exports[0][0].driveUrl, "https://drive.google.com/file/d/SYNTHETIC_STARLAB/view");
  await get("select-quality").fire("click");
  assert.equal(get("quality-workspace").hidden, false);
  assert.equal(get("starlab-workspace").hidden, true);
  assert.equal(get("result-list").children[0], qualityResult);
  assert.equal(requests.filter(request => request.url === "/api/starlab/config").length, 1);
}

(async () => {
  await scenario(true);
  await scenario(false);
  console.log("Company isolation: default Quality, queue locking, Starlab emission, export and setup failure passed");
})().catch(error => { console.error(error); process.exitCode = 1; });
