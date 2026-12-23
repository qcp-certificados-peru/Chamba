"use strict";
(() => {
  const encoder = new TextEncoder();
  const crcTable = Uint32Array.from({ length: 256 }, (_, value) => {
    for (let bit = 0; bit < 8; bit++) value = (value >>> 1) ^ (0xedb88320 & -(value & 1));
    return value;
  });

  function crc32(bytes) {
    let crc = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) crc = (crc >>> 8) ^ crcTable[(crc ^ bytes[i]) & 255];
    return (crc ^ 0xffffffff) >>> 0;
  }

  // Stored ZIP entries. XML is supplied as bytes, PDFs as the original blobs
  // with their CRCs, so building the ZIP doesn't copy the batch into JS memory.
  function create(parts, type = "application/zip") {
    const chunks = [], directory = [];
    let offset = 0, directorySize = 0;
    for (const [path, data, crc = crc32(data)] of parts) {
      const name = encoder.encode(path), size = data.size ?? data.length;
      const header = new Uint8Array(30 + name.length), local = new DataView(header.buffer);
      local.setUint32(0, 0x04034b50, true);
      local.setUint16(4, 20, true);
      local.setUint16(6, 0x0800, true); // UTF-8 names
      local.setUint16(12, 0x0021, true); // 1980-01-01
      local.setUint32(14, crc, true);
      local.setUint32(18, size, true);
      local.setUint32(22, size, true);
      local.setUint16(26, name.length, true);
      header.set(name, 30);
      chunks.push(header, data);
      const entry = new Uint8Array(46 + name.length), central = new DataView(entry.buffer);
      central.setUint32(0, 0x02014b50, true);
      central.setUint16(4, 20, true);
      entry.set(header.subarray(4, 30), 6);
      central.setUint32(42, offset, true);
      entry.set(name, 46);
      directory.push(entry);
      directorySize += entry.length;
      offset += header.length + size;
    }
    if (!parts.length || parts.length >= 65535 || offset + directorySize >= 0xffffffff) {
      throw new Error("Tamaño de ZIP no admitido.");
    }
    const end = new Uint8Array(22), view = new DataView(end.buffer);
    view.setUint32(0, 0x06054b50, true);
    view.setUint16(8, parts.length, true);
    view.setUint16(10, parts.length, true);
    view.setUint32(12, directorySize, true);
    view.setUint32(16, offset, true);
    return new Blob([...chunks, ...directory, end], { type });
  }

  function pdfName(filename, used) {
    const basename = filename.normalize("NFC").split(/[/\\]/).pop().replace(/\.pdf$/i, "");
    let stem = basename.replace(/[\x00-\x1f\x7f<>:"|?*]/g, "_").replace(/^[ .]+|[ .]+$/g, "") || "Documento";
    if (/^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(stem)) stem = "_" + stem;
    while (encoder.encode(stem).length > 230) stem = Array.from(stem).slice(0, -1).join("");
    let name = stem + ".pdf";
    for (let n = 2; used.has(name.toLowerCase()); n++) name = stem + " (" + n + ").pdf";
    used.add(name.toLowerCase());
    return name;
  }

  // Blobs are immutable. Reuse the checksum when a partial ZIP is completed
  // or downloaded again, and let the browser free it with the batch.
  const checksums = new WeakMap();
  async function pdfs(files) {
    const used = new Set(), parts = [];
    for (const { filename, blob } of files) {
      if (!checksums.has(blob)) checksums.set(blob, crc32(new Uint8Array(await blob.arrayBuffer())));
      parts.push([pdfName(filename, used), blob, checksums.get(blob)]);
    }
    return create(parts);
  }

  window.QCPZip = Object.freeze({ create, pdfs });
})();
