const dmReactSource = (() => {
  const internal = /(?:^|\/)(?:node_modules|\.vite|@vite(?:js)?|@react-refresh|react-dom|(?:react[_-])?jsx[-_]dev[-_]runtime|(?:react[_-])?jsx[-_]runtime|webpack(?:-internal)?|_next|\.next)(?:[\/._-]|$)/i;

  function sourcePath(value) {
    try {
      const windows = /^[A-Za-z]:[\\/]/.test(value);
      const url = windows ? new URL("file:///" + value.replace(/\\/g, "/")) : new URL(value, new URL("/", location.href));
      if (!["http:", "https:", "file:"].includes(url.protocol)) return null;
      const pathname = decodeURIComponent(url.pathname);
      if (internal.test(pathname)) return null;
      if (/^https?:\/\//i.test(value) && url.origin !== location.origin) return null;
      if (url.protocol === "file:" && !windows && !/^(?:file:|\/)/.test(value)) {
        return pathname.replace(/^\/+/, "");
      }
      if (url.protocol === "file:") return pathname.replace(/^\/(?=[A-Za-z]:\/)/, "");
      return pathname.replace(/^\/+/, "");
    } catch { return null; }
  }

  function fiberSource(fiber) {
    const source = fiber._debugSource;
    const file = typeof source?.fileName === "string" && sourcePath(source.fileName);
    if (file && Number.isInteger(source.lineNumber) && source.lineNumber > 0) {
      return {file, line: source.lineNumber, column: source.columnNumber || null, approximate: false};
    }
    const stack = fiber._debugStack?.stack ?? fiber._debugStack;
    if (typeof stack !== "string") return null;
    for (const frame of stack.split("\n")) {
      const match = frame.match(/(?:^\s*at (?:.*? \()?|@)((?:https?:\/\/|file:\/\/|\/)[^\n]*):(\d+):(\d+)\)?\s*$/);
      if (!match) continue;
      const file = sourcePath(match[1]);
      if (!file) continue;
      const url = new URL(match[1], location.href);
      url.hash = "";
      return {file, line: Number(match[2]), column: Number(match[3]), approximate: true, url: url.href};
    }
    return null;
  }

  function collect(node) {
    const result = {chain: [], definition: null, call_site: null, debug: "none"};
    try {
      const key = Object.getOwnPropertyNames(node).find(k => k.startsWith("__reactFiber$"));
      let fiber = key && node[key];
      if (!fiber) return result;
      result.debug = "unavailable";
      const seen = new Set();
      while (fiber && !seen.has(fiber) && seen.size < 40) {
        seen.add(fiber);
        const type = fiber.type;
        if (typeof type === "string" && !result.chain.length) {
          result.definition ||= fiberSource(fiber);
        } else if (typeof type === "function" || (type && typeof type === "object")) {
          const name = type.displayName || type.name || type.render?.displayName || type.render?.name;
          if (!result.chain.length) result.call_site = fiberSource(fiber);
          result.chain.push(typeof name === "string" && name ? name : "(이름 없음)");
        }
        fiber = fiber.return;
      }
      if (result.definition || result.call_site) result.debug = "available";
    } catch {}
    return result;
  }

  const digits = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  function segmentValues(segment) {
    const values = [];
    let value = 0, shift = 0;
    for (const ch of segment) {
      const digit = digits.indexOf(ch);
      if (digit < 0 || shift > 30) throw new Error("Invalid source map");
      value += (digit & 31) * 2 ** shift;
      if (digit & 32) {
        shift += 5;
      } else {
        values.push(value % 2 ? -Math.floor(value / 2) : value / 2);
        value = shift = 0;
      }
    }
    if (shift || ![1, 4, 5].includes(values.length)) throw new Error("Invalid source map");
    return values;
  }

  function originalPosition(map, url, line, column) {
    if (map.version !== 3 || typeof map.mappings !== "string") return null;
    const lines = map.mappings.split(";", line);
    let source = 0, row = 0, col = 0, position = null;
    for (let index = 0; index < lines.length; index++) {
      const target = index === line - 1;
      let generatedColumn = 0;
      for (const segment of lines[index].split(",")) {
        if (!segment) continue;
        const [offset, sourceDelta, rowDelta, colDelta] = segmentValues(segment);
        generatedColumn += offset;
        if (target && generatedColumn > column - 1) break;
        if (sourceDelta === undefined) {
          if (target) position = null;
          continue;
        }
        source += sourceDelta;
        row += rowDelta;
        col += colDelta;
        if (target) position = {source, row, col};
      }
    }
    if (!position || typeof map.sources?.[position.source] !== "string") return null;
    const root = map.sourceRoot ? new URL(map.sourceRoot.replace(/\/?$/, "/"), url) : url;
    const file = sourcePath(new URL(map.sources[position.source], root).href);
    return file && position.row >= 0 && position.col >= 0
      ? {file, line: position.row + 1, column: position.col + 1, approximate: false} : null;
  }

  async function readMap(url) {
    const response = await fetch(url, {mode: "same-origin", redirect: "error", cache: "force-cache",
      signal: AbortSignal.timeout(3500)});
    if (!response.ok) return null;
    const code = await response.text();
    const matches = [...code.matchAll(/(?:\/\/[#@]|\/\*[#@])\s*sourceMappingURL=(data:[^\s*]+)[ \t]*(?:\*\/)?(?=\r?$)/gm)];
    const data = matches.at(-1)?.[1];
    if (!data) return null;
    const comma = data.indexOf(",");
    if (comma < 0) return null;
    const payload = data.slice(comma + 1);
    return JSON.parse(data.slice(0, comma).endsWith(";base64")
      ? new TextDecoder().decode(Uint8Array.from(atob(decodeURIComponent(payload)), ch => ch.charCodeAt(0)))
      : decodeURIComponent(payload));
  }

  async function resolve(hints) {
    const maps = new Map();
    async function resolveLocation(locationHint) {
      if (!locationHint) return null;
      const {url, ...approximate} = locationHint;
      try {
        if (url && /^https?:\/\//.test(url) && new URL(url).origin === location.origin) {
          if (!maps.has(url)) maps.set(url, readMap(url));
          const map = await maps.get(url);
          if (map) return originalPosition(map, url, approximate.line, approximate.column) || approximate;
        }
      } catch {}
      return approximate;
    }

    const [definition, call_site] = await Promise.all([
      resolveLocation(hints.definition), resolveLocation(hints.call_site)
    ]);
    return {...hints, definition, call_site};
  }

  return {collect, resolve};
})();

