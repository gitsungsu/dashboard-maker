// Runs inside the editor shadow root. Foreign pages contribute text, never markup.
function createIdeas({config, editor, el, button, api, partById, safeText, paint, apply, memo, select, studio, onShowEvidence}) {
  const draft = config.mode === "draft";
  const rail = el("aside", undefined, "ideas");
  rail.setAttribute("aria-label", "추천 시안");
  const launcher = button("추천 시안", show, "ideas-open");
  const dialog = el("dialog", undefined, "studio");
  dialog.setAttribute("aria-label", "시안 믹스");
  editor.append(rail, launcher, dialog);
  let items, columns, plans, active, picks, revision = 0, observer;

  let scan = 0, timer;
  const profiles = new WeakMap();
  const known = item => Boolean(item.profile?.suggestions.length);

  function extract(node, title) {
    const table = node.matches("table,[role=table]") ? node : node.querySelector("table,[role=table]");
    if (table) {
      const headers = [], rows = [];
      for (const row of table.querySelectorAll("tr,[role=row]")) {
        if (!row.getClientRects().length) continue;
        const cells = [...row.querySelectorAll("th,td,[role=columnheader],[role=cell],[role=rowheader]")]
          .filter(cell => cell.getClientRects().length && getComputedStyle(cell).visibility === "visible");
        if (!cells.length) continue;
        const texts = cells.slice(0, 12).map(cell => safeText(cell).slice(0, 60));
        if (row.closest("thead") || cells.every(cell => cell.matches("th,[role=columnheader]"))) {
          headers.push(...texts);
        } else {
          if (rows.length === 100) return {title, headers, rows, partial: true};
          rows.push(texts);
        }
      }
      return {title, headers, rows};
    }
    const metric = node.querySelector("output,[data-field=value],.value,.metric-value,[role=meter],[role=progressbar]");
    const text = safeText(node);
    const heading = node.querySelector("h1,h2,h3,h4,.label,.title,.metric-label,dt");
    const label = heading && safeText(heading);
    return {title, metric: metric ? safeText(metric) :
      (label && text.startsWith(label) ? text.slice(label.length) : text).trim()};
  }

  async function analyze(nodes) {
    const readings = nodes.map(item => ({...extract(item.node, item.title), id: item.id}));
    const results = await api("inventory", {items: readings});
    nodes.forEach((item, i) => { item.profile = results[i]; });
  }

  async function forNode(node) {
    if (draft) return config.inventory[node.dataset.partId];
    const item = {node, title: profiles.get(node)?.title || ""};
    await analyze([item]);
    return item.profile;
  }

  function collect() {
    columns = draft ? config.layout?.columns : 4;
    if (draft) {
      return (config.layout?.slots || []).map(slot => {
        const node = partById(slot.id);
        const title = node?.querySelector("[data-field=title]")?.textContent.trim();
        return {...slot, node, profile: config.inventory[slot.id], title: title || node?.dataset.name || slot.id};
      });
    }
    const cards = "article,section,figure,table,[role=region],[role=table],.card,[class*=card i],[data-testid]";
    const containers = [...document.querySelectorAll("h1,h2,h3,h4")].map(h => h.parentElement)
      .filter(node => node.matches("div,li") && !node.closest(cards));
    const visible = node => node.getClientRects().length && getComputedStyle(node).visibility === "visible";
    if ([...document.querySelectorAll("form input[type=password]")].some(visible)) return [];
    let nodes = [...document.querySelectorAll(cards)].filter(visible);
    // Prefer distinct cards over their enclosing dashboard and internal controls.
    const leaves = nodes.filter(node => !node.querySelector(cards));
    if (leaves.length) nodes = leaves;
    nodes.push(...new Set(containers.filter(node => !node.querySelector(cards) && visible(node))));
    if (!nodes.length) nodes = [...document.querySelectorAll("main,canvas,svg,[role=img]")].filter(visible);
    return nodes.slice(0, 36).map((node, i) => {
      const parent = node.parentElement?.closest("section,article,.card");
      const heading = node.querySelector("caption,h1,h2,h3,h4,.label,.title,.metric-label,dt") ||
        (node.matches("table,[role=table]") && parent?.querySelector("h1,h2,h3,h4"));
      const title = (heading && safeText(heading)) || node.getAttribute("aria-label") ||
        (node.matches("table,[role=table]") ? "표 " : "영역 ") + (i + 1);
      return {node, id: node.id || node.dataset.testid || String(i + 1),
        title, group: 0, width: node.matches("table,figure") ? 4 : 2};
    });
  }

  const roles = [
    ["지표 요약", ["target", "single", "categories", "records"]],
    ["현장 대응", ["alerts", "events", "records", "target"]],
    ["추세 분석", ["time", "points", "matrix", "segments", "categories", "sample", "table"]]
  ];
  const names = {target: "목표 비교", single: "현재값 요약", categories: "항목 비교", records: "기록 확인",
    alerts: "알림 확인", events: "시간 구간", time: "추세 분석", points: "관계 분석",
    matrix: "구간 비교", segments: "구성 비교", sample: "관측값 분석", table: "상세 내역"};

  // "2026-02 → 2026-03", "2026-02–2026-03" or just the later moment.
  function samePeriod(period, from, to) {
    const ends = String(period).split(/[–—→~]/).map(s => s.trim()).filter(Boolean);
    return ends.length === 1 ? ends[0] === to : ends.length === 2 && ends[0] === from && ends[1] === to;
  }

  // The latest change of this very part. A part without a time series can only rely on its own change question.
  function latestChange(profile, id) {
    const {change, previous_label: from, latest_label: to} = profile.stats || {};
    if (typeof change === "number") return {change, from, to};
    for (const q of config.questions?.questions || []) {
      const fact = q.kind === "change" && q.part && q.part === id && q.facts?.find(f => f.label === "전체 증감");
      if (!fact || plainUnit(fact.unit) !== plainUnit(profile.unit)) continue;
      const [, start, end] = /^(.+?) → (\S+)/.exec(q.question) || [];
      return {change: fact.value, from: start, to: end};
    }
    return null;
  }

  // Equal up to floating noise at the size of the numbers compared, however small the unit makes them.
  const near = (a, b, size) => Math.abs(a - b) <= 1e-9 * Math.abs(size);

  // Blank values, and source rows a calculation left out. Zero is true only when there are neither.
  function missingCounts(profile) {
    const counts = [profile.missing, profile.excluded].filter(n => n > 0);
    return counts.length ? counts : [0];
  }

  function evaluateEvidence(ev, profile, id) {
    if (!ev || !ev.op || !profile) return {valid: true, text: ""};
    const stats = profile.stats || {};
    if (ev.unit && profile.unit && plainUnit(ev.unit) !== plainUnit(profile.unit)) {
      return {valid: false, text: "단위 변경(" + ev.unit + " → " + profile.unit + ")"};
    }
    if (ev.period && profile.axis && ev.op !== "delta") {
      const axisText = profile.axis.join("–");
      if (!axisText.includes(String(ev.period)) && String(ev.period) !== profile.axis[0] + "–" + profile.axis[1]) {
        const joined = profile.axis.join(" → ");
        if (!joined.includes(String(ev.period))) return {valid: false, text: "기간 변경"};
      }
    }
    switch (ev.op) {
      case "max":
        if (stats.max === undefined) return {valid: false, text: "최댓값 없음"};
        if (ev.label && stats.max_label && String(ev.label) !== String(stats.max_label)) {
          return {valid: false, text: "최고 항목 변경(" + ev.label + " → " + stats.max_label + ")"};
        }
        if (ev.value !== undefined && typeof ev.value === "number" && Math.abs(stats.max - ev.value) > 1e-6) {
          return {valid: false, text: "최댓값 변경"};
        }
        return {valid: true, text: (stats.max_label ? stats.max_label + " " : "") + "최고 " + stats.max + (profile.unit || "")};
      case "min":
        if (stats.min === undefined) return {valid: false, text: "최솟값 없음"};
        if (ev.label && stats.min_label && String(ev.label) !== String(stats.min_label)) {
          return {valid: false, text: "최저 항목 변경"};
        }
        if (ev.value !== undefined && typeof ev.value === "number" && Math.abs(stats.min - ev.value) > 1e-6) {
          return {valid: false, text: "최솟값 변경"};
        }
        return {valid: true, text: (stats.min_label ? stats.min_label + " " : "") + "최저 " + stats.min + (profile.unit || "")};
      case "latest": {
        const latestVal = stats.latest ?? stats.value;
        if (latestVal === undefined) return {valid: false, text: "최신 값 없음"};
        if (ev.value !== undefined && typeof ev.value === "number" && Math.abs(latestVal - ev.value) > 1e-6) {
          return {valid: false, text: "최신 값 변경"};
        }
        return {valid: true, text: "최신 " + latestVal + (profile.unit || "")};
      }
      case "delta": {
        const latest = latestChange(profile, id);
        if (!latest) return {valid: false, text: "비교할 두 시점 없음"};
        if (ev.period && !samePeriod(ev.period, latest.from, latest.to)) return {valid: false, text: "비교 기간 변경"};
        if (typeof ev.value === "number" && Math.abs(latest.change - ev.value) > 1e-9 * Math.max(Math.abs(latest.change), Math.abs(ev.value))) {
          return {valid: false, text: "증감 값 변경"};
        }
        return {valid: true, text: latest.from + " → " + latest.to + " " + (latest.change > 0 ? "+" : "") + formatFactValue(latest.change, profile.unit)};
      }
      case "count": {
        const cnt = stats.valid_count ?? profile.count;
        if (ev.value !== undefined && typeof ev.value === "number" && Math.abs(cnt - ev.value) > 1e-6) {
          return {valid: false, text: "관측 수 변경"};
        }
        return {valid: true, text: "관측 " + cnt + "개"};
      }
      case "missing": {
        const counts = missingCounts(profile);
        if (typeof ev.value === "number" && !counts.includes(ev.value)) return {valid: false, text: "결측 수 변경"};
        return {valid: true, text: "결측 " + (typeof ev.value === "number" ? ev.value : counts[0]) + "개"};
      }
      case "target_gap": {
        if (profile.target === undefined || profile.target === null) return {valid: false, text: "목표값 없음"};
        if (ev.target !== undefined && typeof ev.target === "number" && !near(profile.target, ev.target, profile.target)) {
          return {valid: false, text: "목표값 변경"};
        }
        if (ev.value !== undefined && typeof ev.value === "number") {
          const curVal = stats.latest ?? stats.value;
          if (typeof curVal !== "number" || !near(curVal - profile.target, ev.value, Math.max(Math.abs(curVal), Math.abs(profile.target)))) {
            return {valid: false, text: "목표 차이 변경"};
          }
        }
        return {valid: true, text: "목표 " + profile.target + (profile.unit || "")};
      }
      case "range": {
        if (stats.min === undefined || stats.max === undefined) return {valid: false, text: "범위 없음"};
        if (ev.value !== undefined && typeof ev.value === "number" && Math.abs((stats.max - stats.min) - ev.value) > 1e-6) {
          return {valid: false, text: "범위 값 변경"};
        }
        return {valid: true, text: stats.min + "~" + stats.max + (profile.unit || "")};
      }
      default:
        return {valid: true, text: ""};
    }
  }

  // Every record must still hold; each may name the part it was read from.
  function evaluateAll(raw, candidate) {
    const texts = [];
    for (const ev of raw ? [].concat(raw) : []) {
      const item = ev.id ? items.find(entry => entry.id === ev.id || entry.title === ev.id) : candidate;
      if (!item?.profile) return {valid: false, text: "근거 부품을 찾을 수 없음"};
      if (ev.requires?.includes("orderedTime") && item.profile.type !== "time") {
        return {valid: false, text: "시간 순서를 확인할 수 없음"};
      }
      const result = evaluateEvidence(ev, item.profile, item.id);
      if (!result.valid) return result;
      if (result.text) texts.push((item === candidate ? "" : item.title + " ") + result.text);
    }
    return {valid: true, text: texts.join(" · ")};
  }

  function makeQuestion(item) {
    const p = item.profile;
    const t = item.title;
    if (!p || !known(item)) return t + " 배치를 바꿀까요?";
    if (p.type === "target") return t + "이 목표에 얼마나 가까워졌나요?";
    if (p.type === "single") return t + " 현재 수준은 얼마인가요?";
    if (p.type === "time") return t + "이 가장 크거나 달라진 시점은 언제인가요?";
    if (p.type === "alerts") return t + "에서 먼저 확인할 항목은 무엇인가요?";
    if (p.type === "categories") return t + "에서 어떤 항목이 두드러지나요?";
    if (p.type === "events") return t + "의 상태가 바뀐 구간은 어디인가요?";
    if (p.type === "points") return t + "의 두 값은 함께 움직이나요?";
    if (p.type === "matrix") return t + "에서 집중된 구간은 어디인가요?";
    if (p.type === "segments") return t + "의 구성 비중은 어떻게 다른가요?";
    if (p.type === "table") return t + "의 원본 순서와 값을 확인할까요?";
    return t + "의 핵심 수치를 먼저 볼까요?";
  }

  function makeEvidence(item) {
    const p = item.profile;
    if (!p || !known(item)) return "값을 읽을 수 없어 배치만 예시로 표시합니다.";
    const st = p.stats || {};
    const parts = [p.summary];
    if (p.type === "time" && st.max_label) {
      parts.push("최고 " + st.max_label + " (" + st.max + (p.unit || "") + ")");
    } else if (p.type === "categories" && st.top_labels?.length) {
      parts.push("상위 " + st.top_labels.slice(0, 2).join(", "));
    } else if (st.excursion_count !== undefined) {
      parts.push("규격 이탈 " + st.excursion_count + "건");
    }
    return parts.join(" · ");
  }

  function makeLimit(item) {
    const p = item.profile;
    if (!p || !known(item)) return "저장된 값이 확인되지 않아 수치 해석을 보류합니다.";
    const notes = [];
    if (p.missing > 0) {
      const mLabels = p.stats?.missing_labels?.filter(Boolean).slice(0, 2);
      notes.push("결측 " + p.missing + "개" + (mLabels?.length ? "(" + mLabels.join(", ") + ")" : "") + "는 추정하지 않습니다.");
    }
    if (p.excluded > 0) notes.push("계산에서 결측 " + p.excluded + "개를 뺐습니다.");
    if (p.type === "time" && p.axis) {
      notes.push(p.axis[0] + "~" + p.axis[1] + " 바깥 기간은 알 수 없습니다.");
    } else if (p.type === "points") {
      notes.push("함께 움직여도 원인 관계는 단정할 수 없습니다.");
    } else if (p.type === "single" && (p.target === undefined || p.target === null)) {
      notes.push("목표값이 없어 양호 여부를 단정할 수 없습니다.");
    } else if (p.type === "time_issue" || p.time_issue) {
      notes.push("시점 순서·형식을 먼저 확인해야 추세를 읽을 수 있습니다.");
    }
    if (!notes.length) notes.push("표시된 집계 범위 안의 사실만 반영했습니다.");
    return notes.join(" ");
  }

  function planKey(order) {
    return order.map(entry => entry.id + ":" + entry.width).join("|");
  }

  function formatFactValue(val, unit = "") {
    if (typeof val !== "number" || !Number.isFinite(val)) return String(val ?? "");
    const abs = Math.abs(val);
    const numStr = abs >= 1e15 || (abs > 0 && abs < 0.001)
      ? val.toExponential(2)
      : val.toLocaleString("en-US", {maximumFractionDigits: 4});
    return numStr + (unit || "");
  }

  // Hangul by its final consonant; digits and Latin letters by their Korean names (삼, 엠).
  function objectMark(word) {
    const last = String(word).slice(-1).toLowerCase();
    const code = last.charCodeAt(0) - 0xAC00;
    return (code >= 0 && code < 11172 ? code % 28 : "013678lmnr".includes(last)) ? "을" : "를";
  }

  // Values come only from the parts a suggestion names and the computed questions about them.
  // Names and units stay draft-wide: they say what a word is, not which number is right.
  function buildVerificationPool(idea, codeQ) {
    const nums = [];
    const labels = new Set();
    const units = new Set();
    // about: the words that must stand next to the number, for values that are not the measured amount itself.
    // role: "target" or "gap". A sentence that names one of them accepts only that number.
    const addNum = (n, unit, about, role) => {
      if (typeof n === "number" && Number.isFinite(n)) nums.push({n, unit: String(unit || "").trim(), about, role});
    };
    const addLabel = s => {
      if (s !== null && s !== undefined && String(s).trim()) labels.add(String(s).trim());
    };
    const factsMap = new Map();
    const refs = [idea?.first, idea?.next, ...[].concat(idea?.evidence || []).map(ev => ev.id)].filter(Boolean);
    const scope = new Set((items || []).filter(item => refs.includes(item.id) || refs.includes(item.title)));
    const ids = new Set([...scope].map(item => item.id));
    const questions = config.questions?.questions || [];
    // The card's own question comes first, so its value wins a shared {label}.
    const own = new Set([codeQ, ...questions.filter(q => ids.has(q.part))].filter(Boolean));
    for (const q of questions) {
      for (const f of (q.facts || [])) {
        if (f.unit) units.add(String(f.unit).trim());
        addLabel(f.label);
      }
    }
    for (const q of own) {
      const qFacts = q.facts || [];
      const overallIdx = q.kind === "change" ? qFacts.findIndex(f => f.label === "전체 증감") : -1;
      qFacts.forEach((f, idx) => {
        if (typeof f.value === "number") {
          let about = {결측: ABOUT.missing, "규격 이탈": ABOUT.outside}[f.label];
          const role = q.kind === "target" ? {목표: "target", 차이: "gap"}[f.label] : undefined;
          let value = f.value;
          if (role === "gap") {
            // The question shows the size of the gap; its side comes from the two values.
            const of = label => qFacts.find(other => other.label === label)?.value;
            about = ABOUT.target;
            value = Math.abs(value) * (of("현재 값") < of("목표") ? -1 : 1);
          } else if (!about && q.kind === "change" && (f.label === "전체 증감" || (overallIdx >= 0 && idx < overallIdx))) {
            about = ABOUT.change;
          }
          addNum(value, f.unit, about, role);
          if (f.label && !factsMap.has(f.label)) {
            factsMap.set(f.label, formatFactValue(f.value, f.unit || ""));
          }
        }
      });
    }
    for (const item of (items || [])) {
      const p = item.profile;
      if (!p) continue;
      if (p.unit) units.add(String(p.unit).trim());
      for (const a of (p.axis || [])) addLabel(a);
      addLabel(item.title);
      addLabel(p.asof);
      if (!scope.has(item)) continue;
      if (p.target !== null && p.target !== undefined) addNum(p.target, p.unit, undefined, "target");
      if (p.limits) {
        addNum(p.limits.lower, p.unit);
        addNum(p.limits.upper, p.unit);
      }
      const st = p.stats || {}, gapUnit = p.unit === "%" ? "%p" : p.unit;
      if (p.shape !== "single" && !["single", "target"].includes(p.type)) addNum(p.count, "", ABOUT.count);
      missingCounts(p).forEach(n => addNum(n, "", ABOUT.missing));
      addNum(st.valid_count, "", ABOUT.count);
      addNum(st.excursion_count, "", ABOUT.outside);
      addNum(st.change, gapUnit, ABOUT.change);
      if (typeof st.max === "number" && typeof st.min === "number") addNum(st.max - st.min, gapUnit, ABOUT.range);
      const current = st.latest ?? st.value;
      if (typeof current === "number" && typeof p.target === "number") addNum(current - p.target, gapUnit, ABOUT.target, "gap");
      for (const [stKey, stVal] of Object.entries(st)) {
        if (typeof stVal === "number") { if (stKey !== "change" && stKey !== "target" && !stKey.endsWith("_count")) addNum(stVal, p.unit); }
        else if (Array.isArray(stVal)) stVal.forEach(x => { if (typeof x === "number") addNum(x, p.unit); else addLabel(x); });
        else if (typeof stVal === "string") addLabel(stVal);
      }
    }
    // Live dm-data JSON table cells & limits
    try {
      const rawData = document.getElementById("dm-data")?.textContent;
      if (rawData) {
        const parsed = JSON.parse(rawData);
        for (const tbl of Object.values(parsed.tables || {})) {
          addLabel(tbl.asof);
          for (const col of (tbl.columns || [])) {
            if (col.unit) units.add(String(col.unit).trim());
          }
          // "3개 시장" counts the different values of the column named 시장.
          (tbl.columns || []).forEach((col, at) => {
            if (col.type === "number" || tbl.columns.some(other => other.type === "number" && other.name === col.name)) return;
            const different = new Set((tbl.rows || []).map(row => row[at]).filter(cell => cell !== null));
            addNum(different.size, "", escapeRe(col.name));
          });
          for (const row of (tbl.rows || [])) {
            row.forEach(cell => { if (typeof cell !== "number") addLabel(cell); });
          }
        }
      }
    } catch {}
    // Also read data-values JSON directly from draft parts (handles single/series/matrix values).
    if (draft) {
      for (const node of document.querySelectorAll("[data-values]")) {
        const mine = [...scope].some(item => item.node === node);
        try {
          const v = JSON.parse(node.getAttribute("data-values") || "{}");
          if (v.unit) units.add(String(v.unit).trim());
          for (const pt of [...(v.series || []), ...(v.rows || [])]) addLabel(pt?.label);
          if (!mine) continue;
          if (typeof v.value === "number") addNum(v.value, v.unit);
          if (typeof v.target === "number") addNum(v.target, v.unit, undefined, "target");
          addNum(v.excluded, "", ABOUT.missing);
          if (v.limits) { addNum(v.limits.lower, v.unit); addNum(v.limits.upper, v.unit); }
          for (const pt of (v.series || [])) { if (pt && typeof pt.value === "number") addNum(pt.value, v.unit, undefined, /목표/.test(pt.label) ? "target" : undefined); }
          for (const rw of (v.rows || [])) { if (rw && typeof rw.value === "number") addNum(rw.value, v.unit, undefined, /목표/.test(rw.label) ? "target" : undefined); }
          for (const row of (v.matrix || [])) { if (Array.isArray(row)) row.forEach(n => addNum(n, v.unit)); }
          if (v.x_unit) units.add(String(v.x_unit).trim());
          for (const pt of (v.points || [])) { addNum(pt?.x, v.x_unit); addNum(pt?.y, v.unit); }
          for (const ev of (v.events || [])) {
            addNum(ev?.start, v.unit);
            addNum(ev?.end, v.unit);
            if (typeof ev?.start === "number" && typeof ev?.end === "number") addNum(ev.end - ev.start, v.unit);
          }
          for (const rw of (v.rows || [])) Object.entries(rw?.segments || {}).forEach(([label, n]) => addNum(n, v.unit, undefined, /목표/.test(label) ? "target" : undefined));
        } catch {}
      }
    }
    return {nums, labels, units, factsMap};
  }

  function applyTemplates(text, factsMap) {
    if (!text) return "";
    return String(text).replace(/\{([^}]+)\}/g, (match, key) => {
      const k = key.trim();
      return factsMap.has(k) ? factsMap.get(k) : match;
    });
  }

  const SCALE = {
    백: 1e2, 천: 1e3, 만: 1e4, 십만: 1e5, 백만: 1e6, 천만: 1e7,
    억: 1e8, 십억: 1e9, 백억: 1e10, 천억: 1e11, 조: 1e12, 십조: 1e13, 백조: 1e14, 천조: 1e15,
  };
  const SCALE_KEYS = Object.keys(SCALE).sort((a, b) => b.length - a.length);
  const SCALE_CAPTURE = SCALE_KEYS.join("|");
  const COUNTERS = new Set(["건", "회", "개", "명", "대", "점"]);
  // Latin, Greek and symbol units are read whole: ms is never m.
  const HANGUL_UNITS = "원 달러 유로 엔 위안 파운드 분 초 시간 일 주 개월 건 회 대 명 개 점 배 장 통 병 잔 권 호 곳 톤".split(" ");
  const SYMBOL_UNIT = "[\\p{Script=Latin}\\p{Script=Greek}\\p{Sc}µ%‰°℃℉′″\u3380-\u33DF][\\p{Script=Latin}\\p{Script=Greek}µ%°℃℉\\d²³⁻¹]*";
  const escapeRe = text => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const plainUnit = unit => String(unit || "").normalize("NFKC").replace(/\s/g, "").replace(/^([fpnμmdkMGT]?)l$/, "$1L");
  // Split a Korean scale prefix only when a real base unit follows (so standalone "조" stays a shift unit).
  function splitScaleUnit(rawUnit) {
    const p = plainUnit(rawUnit);
    for (const prefix of SCALE_KEYS) {
      if (p.startsWith(prefix) && p.length > prefix.length) {
        return [SCALE[prefix], p.slice(prefix.length)];
      }
    }
    return [1, p];
  }

  // Units of the draft such as 층 or dB(A) join the general list. Longest first, so 개월 is not read as 개.
  function numberPattern(units) {
    const longest = list => [...new Set(list)].sort((a, b) => b.length - a.length).map(escapeRe);
    const own = [...units].filter(Boolean), hangul = unit => /^[가-힣]/.test(unit);
    const words = longest([...HANGUL_UNITS, ...own.filter(hangul)]);
    const symbols = longest(own.filter(unit => !hangul(unit))).map(unit => unit + "(?![\\p{Script=Latin}\\p{Script=Greek}µ\\d²³⁻¹])");
    const single = "(?:" + [...symbols, SYMBOL_UNIT, ...words].join("|") + ")";
    return new RegExp("([+-]?(?:\\d{1,3}(?:,\\d{3})+|\\d+)(?:\\.\\d+)?(?:[eE][+-]?\\d+)?)\\s*(" + SCALE_CAPTURE + ")?\\s*("
      + single + "(?:\\s*[/·]\\s*" + single + ")*)?", "gu");
  }

  const STRUCT_PHRASE_RE = /상위\s*\d+\s*개|하위\s*\d+\s*개|\d+\s*열|\d+\s*행|\d+\s*칸|\d+\s*번(?:째)?|\d+\s*단계|\d+\s*가지|\d+\s*시안/g;
  const TIME_TOKEN_RE = /\d{4}[-./]\d{1,2}(?:[-./]\d{1,2})?|\d{1,2}:\d{2}(?::\d{2})?|\d{4}\s*년(?:\s*\d{1,2}\s*월)?(?:\s*\d{1,2}\s*일)?|\d{1,2}\s*월(?:\s*\d{1,2}\s*일)?|\d\s*분기/g;

  // Counts, spreads and changes are true only of what they describe: 결측 1개 does not confirm 불량 1개.
  // One-syllable terms (폭, 늘, 줄) require Korean word boundaries or verb inflections to avoid 선폭/오늘/한 줄 false positives.
  const ABOUT = {
    count: "관측|시점|항목|유효|알림|기록|구간|자료|데이터|측정",
    missing: "결측|빈\\s*칸|빈\\s*값|비었|비어|누락|제외|빠진|빠졌|빠져",
    outside: "이탈|벗어|초과|규격\\s*외|범위\\s*외",
    change: "직전|증감|증가|감소|변화|상승|하락|올랐|올라|내렸|내려|커졌|커져|작아졌|작아져|차이|(?<![가-힣])(?:늘었|늘어|늘며|늘고|줄었|줄어|줄며|줄고)",
    range: "범위|변동|격차|차이|흔들|오르내|최고[와과·\\s]*최저\\s*사이|(?<![가-힣])폭",
    target: "차이|부족|초과|미달|못\\s*미[치쳐친침]|모자라",
  };
  const FILLER = "(?:\\s|값|수|치|폭|된|난|한|있는|은|는|이|가|도|만|의|에|에서|으로|로|총|모두|약|정도|만큼|보다|까지|대비|와|과|건수|행|칸|측정|시점|자료|:)*";

  function saidAbout(about, before, after) {
    return new RegExp("(?:" + about + ")" + FILLER + "$").test(before) || new RegExp("^" + FILLER + "(?:" + about + ")").test(after);
  }

  // Which side of the target a gap is said to be on.
  const OVER = "높(?![이인일임여였])|커|크(?!기)|초과|넘|웃돌|상회|많";
  const UNDER = "낮(?![추춘출춤춰췄])|작(?!업)|미달|부족|못\\s*미[치쳐친침]|모자라|밑돌|하회|적(?!용)";
  const MORE = "(?:\\s|만큼|정도|이나|나|더|가량|씩)*";
  const GOAL = "목표(?:\\s|값|치)*";
  const re = (source, flags) => new RegExp(source, flags);
  // "목표보다", "목표 85%보다", "목표를" (1.2nm 넘다): the number that follows is measured from the target.
  const FROM_TARGET = re(GOAL + "(?:은|는|인)?\\s*(?:[+-]?\\d[\\d.,]*\\s*[^\\s\\d]{0,8}?\\s*)?(?:대비|보다|에서|까지|와|과|에|를|을)(?:는|도)?\\s*(?:약|총)?\\s*$");
  const GAP_IS = re(GOAL + "[^.?!]*차이\\s*(?:은|는|이|가|:)?\\s*(?:약|총)?\\s*$");
  const TARGET_IS = re(GOAL + "(?:은|는|이|가|인|도|:|=)?\\s*(?:약)?\\s*$");
  const IS_TARGET = /^\s*(?:인|의|이라는|라는)?\s*목표/;
  const CURRENT_IS = /(?:현재|지금)\s*(?:값|수치|치)?\s*(?:은|는|이|가|:)?\s*(?:약)?\s*$/;
  // "1.2nm만큼 목표를 초과", "1.2nm가 목표와의 차이", "1.2nm는 목표 대비 초과분"
  const gapAfter = nouns => re("^\\s*(?:(?:만큼|정도)\\s*목표|(?:은|는|이|가)\\s*" + GOAL + "(?:와의|과의|와|과|대비|보다)?\\s*(?:" + nouns + "))");
  const GAP_AFTER = gapAfter("차이|초과분|부족분|미달분");
  // "81.25%는 목표 미달" may state the current value or the gap, never the target.
  const GAP_OR_CURRENT = gapAfter("초과|부족|미달");

  // What the sentence says the number is: "target", "current", "gap", "either" of target and gap (목표 1.2nm 초과),
  // "measured" (current or gap), or nothing in particular.
  function claimedRole(before, after) {
    const side = re("^" + MORE + "(?:" + OVER + "|" + UNDER + ")").test(after);
    if (TARGET_IS.test(before)) return side ? "either" : "target";
    if (IS_TARGET.test(after)) return "target";
    if (GAP_IS.test(before) || GAP_AFTER.test(after) || FROM_TARGET.test(before) && side) return "gap";
    if (GAP_OR_CURRENT.test(after) || CURRENT_IS.test(before) && side) return "measured";
    return CURRENT_IS.test(before) ? "current" : "";
  }

  function gapSaid(gap, before, after) {
    if (!saidAbout(ABOUT.target, before, after) && !FROM_TARGET.test(before) && !GAP_AFTER.test(after) && !GAP_OR_CURRENT.test(after)) return false;
    const said = words => re("^" + MORE + "(?:" + GOAL + "(?:를|을|보다|대비|에)?\\s*)?(?:" + words + ")").test(after) || re("(?:" + words + ")" + FILLER + "$").test(before);
    return !(gap > 0 && said(UNDER)) && !(gap < 0 && said(OVER));
  }

  // A number is accepted at the precision it is written with, and only with the unit and explicit sign of the stored value.
  function numberMatchesPool(text, scale, unit, nums, before = "", after = "") {
    const clean = text.replace(/,/g, "");
    const explicitSign = clean.startsWith("+") || clean.startsWith("-");
    const rawScaleFactor = SCALE[scale] || 1;
    const [unitPrefixFactor, baseUnit] = unit ? splitScaleUnit(unit) : [1, ""];
    const factor = rawScaleFactor * unitPrefixFactor;
    const [mantissa, exponent = "0"] = clean.toLowerCase().split("e");
    const decimals = (mantissa.split(".")[1] || "").length;
    const target = Number(clean) * factor;
    const half = factor * Math.pow(10, Number(exponent) - decimals) / 2;
    const slack = half + Math.min(1e-9, half * 1e-6);
    const sameUnit = (storedU, wantU) => !wantU || plainUnit(storedU) === plainUnit(wantU) || (!storedU && COUNTERS.has(wantU));
    const claim = claimedRole(before, after);
    return nums.some(({n: stored, unit: storedUnit, about, role}) => {
      if (claim === "either" ? !role : claim === "current" ? role : claim === "measured" ? role === "target" : claim && role !== claim) return false;
      if (role === "gap" ? !gapSaid(stored, before, after) : about && !saidAbout(about, before, after)) return false;
      // Handle standalone scale-homonym units like shift "조" (e.g. "3조") without expanding them to 1e12.
      if (!unit && scale && plainUnit(storedUnit) === scale) {
        const directTarget = Number(clean);
        const directHalf = Math.pow(10, Number(exponent) - decimals) / 2;
        const directSlack = directHalf + Math.min(1e-9, directHalf * 1e-6);
        const dist = explicitSign ? Math.abs(stored - directTarget)
          : Math.min(Math.abs(stored - directTarget), Math.abs(Math.abs(stored) - directTarget));
        return dist <= directSlack;
      }
      // A unit such as 천개 or 백만원 carries its own scale: 1.4천개 is 1,400개, 1.5백만원 is 1,500,000원.
      const [storedFactor, u] = splitScaleUnit(storedUnit);
      const n = stored * storedFactor;
      if (!sameUnit(u, baseUnit)) return false;
      const dist = explicitSign ? Math.abs(n - target) : Math.min(Math.abs(n - target), Math.abs(Math.abs(n) - target));
      return dist <= slack;
    });
  }

  // "3월", "2026년" and "2026년 3월" name the same moment as the label "2026-03".
  function readTime(text) {
    let m = /^(\d{4})[-./](\d{1,2})(?:[-./](\d{1,2}))?/.exec(text) || /^(\d{4})\s*년(?:\s*(\d{1,2})\s*월)?(?:\s*(\d{1,2})\s*일)?/.exec(text);
    if (m) return {y: +m[1], mo: +(m[2] || 0), d: +(m[3] || 0)};
    m = /^(\d{1,2})\s*월(?:\s*(\d{1,2})\s*일)?/.exec(text);
    return m ? {y: 0, mo: +m[1], d: +(m[2] || 0)} : null;
  }

  function timeKnown(token, labels) {
    const want = readTime(token);
    for (const label of labels) {
      const pieces = label.match(TIME_TOKEN_RE) || [];
      if (pieces.some(p => p.replace(/\s/g, "") === token.replace(/\s/g, ""))) return true;
      if (want && pieces.map(readTime).some(have => have && ["y", "mo", "d"].every(k => !want[k] || want[k] === have[k]))) return true;
    }
    return false;
  }

  function verifyIdeaText(idea, pool) {
    const substituted = {
      name: applyTemplates(idea.name, pool.factsMap),
      question: applyTemplates(idea.question || "", pool.factsMap),
      why: applyTemplates(idea.why, pool.factsMap),
      limit: applyTemplates(idea.limit || "", pool.factsMap),
    };
    const texts = [substituted.name, substituted.question, substituted.why, substituted.limit].filter(Boolean);
    const numberRe = numberPattern(pool.units);
    for (const raw of texts) {
      // Reject unresolved {label} placeholders that do not exist in current computed facts.
      const unresolved = /\{([^}]+)\}/.exec(raw);
      if (unresolved) {
        const token = unresolved[0];
        return {valid: false, token, notice: "추천 문구의 " + token + "을 확인할 수 없어 뺐어요", text: substituted};
      }
      let cleaned = raw;
      const refuse = token => ({valid: false, token, text: substituted,
        notice: "추천 문구의 " + token + objectMark(token) + " 확인할 수 없어 뺐어요"});
      // Names such as W03 or BIN 04 are not values. Remove them, then check moments, then numbers.
      for (const lbl of [...pool.labels].sort((a, b) => b.length - a.length)) {
        if (/\d/.test(lbl) && !/^[\d.,\s]+$/.test(lbl)) cleaned = cleaned.split(lbl).join(" ");
      }
      for (const token of cleaned.match(TIME_TOKEN_RE) || []) {
        if (!timeKnown(token.trim(), pool.labels)) return refuse(token.trim());
      }
      cleaned = cleaned.replace(TIME_TOKEN_RE, " ").replace(STRUCT_PHRASE_RE, " ");
      for (const m of cleaned.matchAll(numberRe)) {
        const end = m.index + m[0].length;
        if (!numberMatchesPool(m[1], m[2], m[3], pool.nums, cleaned.slice(0, m.index), cleaned.slice(end))) return refuse(m[0].trim());
      }
    }
    return {valid: true, token: null, notice: "", text: substituted};
  }

  function proposals() {
    const used = new Set();
    const measured = items.filter(known);
    const usedNames = new Set();
    const seenPlans = new Set();
    const origKey = planKey(items);
    const codeQuestions = config.questions?.questions || [];
    return roles.map(([role, types], index) => {
      const idea = config.ideas?.[index];
      const codeQ = codeQuestions[index] || null;
      const shownBy = codeQ?.part && items.find(item => item.id === codeQ.part && known(item));
      const matches = idea && items.filter(item => item.id === idea.first || item.title === idea.first);
      const candidate = matches?.length === 1 ? matches[0] : null;
      const evCheck = idea?.evidence && candidate ? evaluateAll(idea.evidence, candidate) : {valid: true, text: ""};
      const textCheck = idea ? verifyIdeaText(idea, buildVerificationPool(idea, codeQ)) : {valid: true, notice: "", text: {}};
      const typeMatch = candidate && idea && (idea.type ? idea.type === candidate.profile?.type : types.includes(candidate.profile?.type));
      const curated = Boolean(candidate && idea.name && idea.why && known(candidate) && typeMatch && evCheck.valid && textCheck.valid);
      const staleReason = candidate && idea && !curated && known(candidate)
        ? (textCheck.notice || evCheck.text || "데이터 유형 변경")
        : "";
      const score = item => {
        if (!known(item)) return -1;
        const {type, count, missing} = item.profile;
        const rank = types.indexOf(type);
        return (rank < 0 ? 0 : 100 - rank * 10) + Math.min(9, count - missing) / 10;
      };
      const ranked = [...measured].sort((a, b) => score(b) - score(a));
      const first = curated ? candidate : shownBy || ranked.find(item => !used.has(item)) || ranked[0] ||
        candidate || items[index % items.length];
      used.add(first);
      const data = first.profile;
      const next = curated && idea.next && items.find(item => known(item) && item.group === first.group &&
        (item.id === idea.next || item.title === idea.next));
      const order = items.map((item, i) => ({...item, i})).sort((a, b) =>
        a.group - b.group || Number(b.node === first.node) - Number(a.node === first.node) ||
        Number(b.node === next?.node) - Number(a.node === next?.node) ||
        score(b) - score(a) || a.i - b.i);
      const focus = order.find(item => item.node === first.node);
      const wide = ["time", "table", "points", "matrix", "events", "segments"].includes(data?.type);
      const preferred = wide ? columns : Math.ceil(columns / (data?.type === "single" ? 4 : 2));
      focus.width = curated && idea.width >= 1 && idea.width <= columns ? idea.width :
        Math.min(columns, Math.max(focus.width, preferred, measured.length < 3 ?
          [1, Math.ceil(columns * .67), columns][index] : 1));
      // Deduplicate identical arrangements across proposals
      if (seenPlans.has(planKey(order))) {
        const altWidth = focus.width < columns ? focus.width + 1 : Math.max(1, focus.width - 1);
        if (altWidth !== focus.width && !seenPlans.has(planKey(order.map(x => x === focus ? {...x, width: altWidth} : x)))) {
          focus.width = altWidth;
        }
      }
      seenPlans.add(planKey(order));
      const isCurrent = planKey(order) === origKey;
      let name = curated ? textCheck.text.name : !known(first) ? "배치 예시 " + (index + 1) :
        types[0] === data.type && index !== 2 ? role : names[data.type];
      if (usedNames.has(name)) name = first.title.slice(0, 14) + " 중심 " + (index + 1);
      usedNames.add(name);
      const sourceKind = curated ? "agent" : known(first) ? "auto" : "example";
      const sourceBadge = sourceKind === "agent" ? "에이전트" : sourceKind === "auto" ? "자동" : "배치 예시";
      const question = curated && textCheck.text.question
        ? textCheck.text.question
        : codeQ?.question || makeQuestion(first);
      // When the agent asks its own question, name the computed question this answer belongs to.
      const answer = !codeQ ? "" : curated && textCheck.text.question
        ? "표에서 계산 · " + codeQ.question + " " + codeQ.answer : codeQ.answer;
      const evidenceRef = codeQ?.evidence || null;
      const evidenceText = makeEvidence(first) + (evCheck.text && evCheck.valid ? " · " + evCheck.text : "");
      const limitText = curated && textCheck.text.limit
        ? textCheck.text.limit
        : codeQ?.limit || makeLimit(first);
      const why = known(first) ? data.summary + " · " + data.suggestions[0].name +
        (curated ? " — " + textCheck.text.why : "") : "값을 읽을 수 없어 배치만 예시로 표시합니다.";
      let suggestedSwap = null;
      if (draft && known(first)) {
        const wanted = curated && idea.suggestedPart ? idea.suggestedPart : data.suggestions[0];
        if (wanted && wanted.kind && data.current && wanted.kind !== data.current) {
          const isValidCompat = data.suggestions.some(s => s.kind === wanted.kind);
          if (isValidCompat || (curated && idea.suggestedPart)) {
            const targetName = data.suggestions.find(s => s.kind === wanted.kind)?.name || wanted.kind;
            suggestedSwap = {
              id: first.id,
              fromKind: data.current,
              fromName: first.node?.dataset?.name?.split(" · ")[0] || data.current,
              toKind: wanted.kind,
              toName: targetName,
              variant: wanted.variant || null,
              userChoice: first.node?.dataset?.userChoice === "true",
              slot: first.node?.dataset?.slot || "",
              width: focus.width,
            };
          }
        }
      }
      return {
        name, why, order, focus, curated, isCurrent, sourceKind, sourceBadge,
        question, answer, evidenceRef, evidenceText, limitText, staleReason,
        rejectNotice: !textCheck.valid ? textCheck.notice : "",
        suggestedSwap,
        dropped: idea?.dropped || [],
      };
    });
  }

  function overview() {
    const block = el("details", undefined, "inventory");
    const measured = items.filter(known);
    const count = measured.length + "/" + items.length + "개 영역";
    const sample = measured.length && measured.every(item => item.profile.sample);
    // Deduplicate missing observations across parts sharing the same underlying series fingerprint
    const missingByFp = new Map();
    let sharedDupParts = 0;
    let uniqueMissing = 0;
    for (const item of items) {
      const m = item.profile?.missing || 0;
      if (!m) continue;
      const fp = item.profile?.series_fingerprint;
      if (fp) {
        if (missingByFp.has(fp)) {
          sharedDupParts += 1;
        } else {
          missingByFp.set(fp, m);
          uniqueMissing += m;
        }
      } else {
        uniqueMissing += m;
      }
    }
    const missingSuffix = uniqueMissing
      ? " · 고유 결측 " + uniqueMissing + "건" + (sharedDupParts ? " (공유 자료 중복 제외)" : "")
      : "";
    block.append(el("summary", (sample ? "예시 데이터" : "데이터 확인") + " · " + count + missingSuffix));
    block.append(el("p", draft ? "저장된 값과 단위를 기준으로 추천합니다." :
      "보이는 표와 숫자만 분석합니다. 최대 36개 영역, 표마다 첫 100행입니다."));
    for (const item of items) {
      const data = item.profile;
      const row = button("", () => {
        item.node.scrollIntoView({block: "center"});
        return select(item.node);
      }, "reading");
      row.append(el("strong", item.title), el("span", data?.summary || "값 확인 필요"));
      if (data?.columns?.length) row.append(el("small", data.columns.join(" · ")));
      if (data?.axis) row.append(el("small", data.axis.join(" → ")));
      if (data?.asof) row.append(el("small", [data.source, data.asof].filter(Boolean).join(" · ")));
      if (known(item)) row.append(el("b", data.suggestions.map(s => s.name).join(" / ")));
      block.append(row);
    }
    return block;
  }

  function pinNumber(item) {
    return picks.filter(pick => pick.group === item.group).findIndex(pick => pick.node === item.node) + 1;
  }

  function grid(order, mini, focus = active?.focus) {
    const board = el("div", undefined, mini ? "map mini" : "map");
    board.style.setProperty("--cols", columns);
    for (const item of order) {
      const pinned = pinNumber(item);
      const cell = el("div", item.title, "tile");
      cell.style.gridColumn = "span " + item.width;
      if (item === focus || pinned) cell.classList.add("focus");
      if (pinned) cell.prepend(el("b", pinned + " · "));
      if (!mini) cell.append(el("small", item.width + " / " + columns + "열"));
      board.append(cell);
    }
    return board;
  }

  function hide() {
    observer?.disconnect();
    clearTimeout(timer);
    ++scan;
    rail.hidden = true;
    if (dialog.open) dialog.close();
    paint();
  }

  async function show() {
    observer?.disconnect();
    clearTimeout(timer);
    const seq = ++scan;
    rail.hidden = false;
    launcher.hidden = true;
    picks = [];
    items = collect();
    const heading = el("div", undefined, "idea-heading");
    heading.append(el("strong", "추천 시안"), button("접어두기", hide));
    rail.replaceChildren(heading);
    studio?.renderQuickBar(rail);
    if (!draft) {
      observer = new MutationObserver(() => {
        if (!dialog.open && !rail.querySelector("details[open]")) {
          clearTimeout(timer);
          timer = setTimeout(show, 500);
        }
      });
      observer.observe(document.body, {childList: true, characterData: true, subtree: true});
    }
    if (!items.length || items.some(item => !item.node)) {
      rail.append(el("p", "배치할 부품을 찾지 못했어요. 화면이 뜬 뒤 다시 확인해 주세요."), button("다시 찾기", show));
      return;
    }
    if (!draft) {
      try {
        await analyze(items);
        if (seq !== scan) return;
        for (const item of items) profiles.set(item.node, item.profile);
      } catch {
        if (seq !== scan) return;
        rail.append(el("p", "데이터를 읽지 못했어요."), button("다시 찾기", show));
        return;
      }
    }
    rail.append(overview());
    plans = proposals();
    heading.firstChild.textContent = plans.every(plan => plan.curated) ? "에이전트 추천 시안" : items.some(known) ? "데이터 기반 시안" : "배치 예시";
    const list = el("div", undefined, "idea-list");
    for (const plan of plans) {
      const wrap = el("article", undefined, "idea-card");
      const card = button("", () => open(plan), "idea");
      const lead = el("strong", plan.name);
      lead.prepend(el("small", String(plans.indexOf(plan) + 1).padStart(2, "0")));
      const badges = el("span", undefined, "idea-badges");
      badges.append(el("em", plan.sourceBadge, "idea-badge is-" + plan.sourceKind));
      if (plan.isCurrent) badges.append(el("em", "현재 배치", "idea-badge idea-current"));
      if (plan.staleReason) badges.append(el("em", "재검토됨", "idea-badge idea-stale"));
      const map = grid(plan.order.filter(item => item.group === plan.focus.group).slice(0, 8), true, plan.focus);
      map.setAttribute("aria-hidden", "true");
      const qLine = el("span", plan.question, "idea-q");
      card.append(lead, badges, map, qLine);
      if (plan.answer) card.append(el("span", plan.answer, "idea-answer"));
      const descLine = el("span", plan.focus.title + " · " + plan.why);
      const limitLine = el("small", "알 수 없는 것: " + plan.limitText, "idea-limit");
      card.append(descLine, limitLine);
      if (plan.rejectNotice) card.append(el("small", plan.rejectNotice, "idea-notice"));
      if (plan.dropped.length) card.append(el("small", "추천 파일에서 제외함: " + plan.dropped.join(", "), "idea-limit"));
      card.title = plan.why;
      wrap.append(card);
      if (plan.evidenceRef?.table && Array.isArray(plan.evidenceRef?.rows) && plan.evidenceRef.rows.length && onShowEvidence) {
        const evBtn = el("button", "근거 보기", "idea-evidence-btn");
        evBtn.type = "button";
        evBtn.addEventListener("click", e => {
          e.stopPropagation();
          onShowEvidence(plan.evidenceRef, evBtn);
        });
        wrap.append(evBtn);
      }
      list.append(wrap);
    }
    rail.append(list);
    for (const u of (config.questions?.unanswerable || [])) {
      rail.append(el("p", u.question + " — " + u.reason, "idea-unanswerable"));
    }
    rail.append(el("p", "시안을 열고 원하는 부품을 고정해 섞어 보세요."));
  }

  function open(plan) {
    if (items.some(item => !item.node.isConnected)) {
      show();
      return;
    }
    clearTimeout(timer);
    active = plan;
    picks = [];
    const widthOverrides = new Map();
    let previewViewport = studio?.getViewport?.() || "full";
    let previewScheme = studio?.getScheme?.() || "auto";
    let splitCompare = false;
    let includeSwap = false;
    let hypothesis = null;
    let hypPartId = null;
    let hypPartCache = null;
    const top = el("div", undefined, "studio-top");
    const title = el("strong", "시안 믹스");
    const tabs = el("div", undefined, "idea-tabs");
    let compareId = plan.focus.id;
    const original = button(draft ? "원본" : "기존 순서", () => { active = null; includeSwap = false; draw(compareId); });
    tabs.append(original);
    for (const option of plans) tabs.append(button(option.name, () => { active = option; includeSwap = false; draw(); }));
    top.append(title, tabs, button("닫기", () => dialog.close()));
    const body = el("div", undefined, "studio-body");
    const preview = el("div", undefined, "canvas");
    const canvasBar = el("div", undefined, "canvas-bar");
    const viewGroup = el("div", undefined, "canvas-group");
    const deskBtn = button("데스크톱", () => { previewViewport = "full"; splitCompare = false; studio?.setViewport?.("full"); draw(compareId); });
    const tabBtn = button("태블릿 768px", () => { previewViewport = "768"; splitCompare = false; studio?.setViewport?.("768"); draw(compareId); });
    const mobBtn = button("휴대폰 390px", () => { previewViewport = "390"; splitCompare = false; studio?.setViewport?.("390"); draw(compareId); });
    viewGroup.append(deskBtn, tabBtn, mobBtn);
    if (draft) {
      const splitBtn = button("나란히 비교", () => { splitCompare = !splitCompare; draw(compareId); });
      splitBtn.dataset.split = "true";
      viewGroup.append(splitBtn);
    }
    const schemeGroup = el("div", undefined, "canvas-group");
    const schemeButtons = [
      ["auto", "자동"],
      ["light", "밝게"],
      ["dark", "어둡게"],
    ].map(([mode, label]) => {
      const btn = button(label, () => { previewScheme = mode; studio?.setScheme?.(mode); draw(compareId); });
      btn.dataset.scheme = mode;
      return btn;
    });
    const syncLabel = el("small", "", "canvas-sync");
    schemeGroup.append(...schemeButtons, syncLabel);
    canvasBar.append(viewGroup, schemeGroup);
    const whatifBanner = el("div", undefined, "whatif-banner");
    whatifBanner.hidden = true;
    const stage = el("div", undefined, "canvas-stage");
    preview.append(canvasBar, whatifBanner, stage);
    const controls = el("div", undefined, "mix");
    const brief = el("div", undefined, "mix-brief");
    const why = el("p");
    const swapBox = el("div", undefined, "swap-optin");
    swapBox.hidden = true;
    const whatifBox = el("details", undefined, "whatif-box");
    whatifBox.hidden = !draft;
    const adjust = el("div", undefined, "mix-adjust");
    const choices = el("div", undefined, "choices");
    const reset = button("고정 해제", () => { picks = []; widthOverrides.clear(); includeSwap = false; draw(compareId); });
    const status = el("p");
    status.setAttribute("role", "status");
    const accept = button(draft ? "이 배치 적용" : "메모 초안 만들기", commit, "accept");
    const foot = el("div", undefined, "studio-foot");
    foot.append(status, reset, accept);
    controls.append(brief, why, swapBox, whatifBox, adjust, el("strong", "구역마다 먼저 볼 부품 고정"),
      el("p", "고른 순서와 폭을 유지한 채 다른 시안으로 바꿔 보세요."), choices);
    body.append(preview, controls);
    dialog.replaceChildren(top, body, foot);
    dialog.showModal();
    if (draft) setupWhatIf();
    draw();

    async function setupWhatIf() {
      if (config.hasTable) {
        let tblData;
        try { tblData = await api("table"); } catch { whatifBox.hidden = true; return; }
        const tblKeys = Object.keys(tblData?.tables || {});
        if (!tblKeys.length) { whatifBox.hidden = true; return; }
        whatifBox.hidden = false;
        const summaryEl = el("summary", "가정 실험 · 원본 표 (저장 안 됨)");
        const inner = el("div", undefined, "whatif-inner");
        whatifBox.replaceChildren(summaryEl, inner);
        const tableSel = el("select");
        tableSel.setAttribute("aria-label", "가정 실험 표");
        for (const k of tblKeys) {
          const opt = el("option", tblData.tables[k].name);
          opt.value = k;
          tableSel.append(opt);
        }
        const ROW_CHUNK = 200;
        let shownRowCount = ROW_CHUNK;
        const rowSel = el("select");
        rowSel.setAttribute("aria-label", "가정 실험 행");
        const rowNumInp = el("input");
        rowNumInp.type = "number";
        rowNumInp.min = "1";
        rowNumInp.step = "1";
        rowNumInp.setAttribute("aria-label", "행 번호 바로 이동");
        const rowHint = el("small", "", "whatif-row-hint");
        const moreRowsBtn = button("행 더 불러오기", () => {
          const tbl = tblData.tables[tableSel.value];
          const prev = shownRowCount;
          shownRowCount = Math.min(tbl.rows.length, shownRowCount + ROW_CHUNK);
          const curSel = rowSel.value;
          for (let idx = prev; idx < shownRowCount; idx++) {
            if (!rowSel.querySelector('option[value="' + idx + '"]')) {
              appendRowOption(tbl, idx);
            }
          }
          rowSel.value = curSel;
          updateRowHint(tbl);
        }, "whatif-more-rows");
        const colSel = el("select");
        colSel.setAttribute("aria-label", "가정 실험 열");
        const gapCheck = el("input");
        gapCheck.type = "checkbox";
        gapCheck.setAttribute("aria-label", "선택 칸 비우기 (결측 가정)");
        const gapLabel = el("label", "값 비우기 (결측 가정)");
        gapLabel.prepend(gapCheck);
        const numInp = el("input");
        numInp.type = "number";
        numInp.step = "any";
        numInp.setAttribute("aria-label", "가정 칸 값");
        const resetHypBtn = button("처음으로", () => {
          hypothesis = null;
          whatifBanner.hidden = true;
          syncCellInput();
          draw(compareId);
        }, "whatif-reset");

        const appendRowOption = (tbl, idx) => {
          const row = tbl.rows[idx];
          const firstLabel = row[0] === null || row[0] === undefined ? "" : String(row[0]);
          const opt = el("option", (idx + 1) + "행" + (firstLabel ? " · " + firstLabel : ""));
          opt.value = String(idx);
          rowSel.append(opt);
          return opt;
        };
        const ensureRowOption = (tbl, targetIdx) => {
          if (rowSel.querySelector('option[value="' + targetIdx + '"]')) return;
          const row = tbl.rows[targetIdx];
          const firstLabel = row[0] === null || row[0] === undefined ? "" : String(row[0]);
          const opt = el("option", (targetIdx + 1) + "행" + (firstLabel ? " · " + firstLabel : ""));
          opt.value = String(targetIdx);
          const before = [...rowSel.options].find(o => Number(o.value) > targetIdx);
          if (before) before.before(opt);
          else rowSel.append(opt);
        };
        const updateRowHint = (tbl) => {
          rowNumInp.max = String(tbl.rows.length);
          const visible = Math.min(shownRowCount, tbl.rows.length);
          rowHint.textContent = tbl.rows.length > visible
            ? "전체 " + tbl.rows.length + "행 중 " + visible + "행 표시 · 행 번호 입력 또는 더 불러오기"
            : "전체 " + tbl.rows.length + "행";
          moreRowsBtn.hidden = tbl.rows.length <= visible;
        };
        const emitCellHyp = () => {
          const tKey = tableSel.value;
          const rIdx = Number(rowSel.value);
          const cKey = colSel.value;
          if (!cKey) return;
          const val = gapCheck.checked ? null : (numInp.value.trim() === "" ? null : Number(numInp.value));
          hypothesis = {edits: [{table: tKey, row: rIdx, col: cKey, value: val}]};
          draw(compareId);
        };
        const syncCellInput = () => {
          const tbl = tblData.tables[tableSel.value];
          const rIdx = Number(rowSel.value);
          rowNumInp.value = String(rIdx + 1);
          const cIdx = tbl.columns.findIndex(c => c.key === colSel.value);
          const curVal = cIdx >= 0 && tbl.rows[rIdx] ? tbl.rows[rIdx][cIdx] : null;
          numInp.value = curVal === null || curVal === undefined ? "" : String(curVal);
          gapCheck.checked = false;
          numInp.disabled = false;
        };
        const populateTableSelectors = () => {
          const tbl = tblData.tables[tableSel.value];
          shownRowCount = ROW_CHUNK;
          rowSel.replaceChildren();
          const limit = Math.min(shownRowCount, tbl.rows.length);
          for (let idx = 0; idx < limit; idx++) appendRowOption(tbl, idx);
          updateRowHint(tbl);
          colSel.replaceChildren();
          tbl.columns.filter(c => c.type === "number").forEach(c => {
            const opt = el("option", c.name + (c.unit ? " (" + c.unit + ")" : ""));
            opt.value = c.key;
            colSel.append(opt);
          });
          syncCellInput();
        };
        const jumpToRowNumber = () => {
          const tbl = tblData.tables[tableSel.value];
          const parsed = parseInt(rowNumInp.value, 10);
          if (!Number.isFinite(parsed) || tbl.rows.length === 0) return;
          const clamped = Math.max(1, Math.min(tbl.rows.length, parsed));
          ensureRowOption(tbl, clamped - 1);
          rowSel.value = String(clamped - 1);
          rowNumInp.value = String(clamped);
          syncCellInput();
        };
        tableSel.addEventListener("change", () => {
          hypothesis = null;
          whatifBanner.hidden = true;
          populateTableSelectors();
          draw(compareId);
        });
        rowSel.addEventListener("change", syncCellInput);
        rowNumInp.addEventListener("change", jumpToRowNumber);
        rowNumInp.addEventListener("keydown", e => {
          if (e.key === "Enter") { e.preventDefault(); jumpToRowNumber(); }
        });
        colSel.addEventListener("change", syncCellInput);
        gapCheck.addEventListener("change", () => {
          numInp.disabled = gapCheck.checked;
          emitCellHyp();
        });
        numInp.addEventListener("change", () => { if (!gapCheck.checked) emitCellHyp(); });
        populateTableSelectors();
        inner.append(
          el("p", "표의 한 칸을 바꿔 연결된 모든 부품 변화를 미리 보세요. 실제 파일은 바뀌지 않아요."),
          ...(tblKeys.length > 1 ? [tableSel] : []),
          rowSel, rowNumInp, rowHint, moreRowsBtn, colSel, gapLabel, numInp, resetHypBtn,
        );
        return;
      }
      const editableItems = items.filter(it => it.profile?.shape === "series" || it.profile?.shape === "single");
      if (!editableItems.length) { whatifBox.hidden = true; return; }
      whatifBox.hidden = false;
      const summaryEl = el("summary", "가정 실험 (저장 안 됨)");
      const inner = el("div", undefined, "whatif-inner");
      whatifBox.replaceChildren(summaryEl, inner);
      const partSel = el("select");
      partSel.setAttribute("aria-label", "가정 실험 대상 부품");
      for (const it of editableItems) {
        const opt = el("option", it.title);
        opt.value = it.id;
        partSel.append(opt);
      }
      const preferred = editableItems.find(it => it.id === plan.focus.id) || editableItems[0];
      hypPartId = preferred.id;
      partSel.value = hypPartId;
      const controlsArea = el("div", undefined, "whatif-controls");
      const resetHypBtn = button("처음으로", () => {
        hypothesis = null;
        whatifBanner.hidden = true;
        renderHypControls();
        draw(compareId);
      }, "whatif-reset");
      const renderHypControls = async () => {
        controlsArea.replaceChildren();
        try {
          if (!hypPartCache || hypPartCache.id !== hypPartId) {
            const fetched = await api("part", {id: hypPartId});
            hypPartCache = {id: hypPartId, info: fetched};
          }
        } catch {
          controlsArea.append(el("p", "부품 값을 불러오지 못했어요."));
          return;
        }
        const info = hypPartCache.info;
        const vals = info.values || {};
        if (info.shape === "series" && Array.isArray(vals.series) && vals.series.length) {
          const rowSel = el("select");
          rowSel.setAttribute("aria-label", "가정 실험 시점");
          vals.series.forEach((entry, idx) => {
            const lbl = typeof entry === "object" && entry !== null ? (entry.label || (idx + 1) + "번째") : (idx + 1) + "번째";
            const opt = el("option", lbl);
            opt.value = String(idx);
            rowSel.append(opt);
          });
          const gapCheck = el("input");
          gapCheck.type = "checkbox";
          gapCheck.setAttribute("aria-label", "선택 값 비우기 (결측 가정)");
          const gapLabel = el("label", "값 비우기 (결측 가정)");
          gapLabel.prepend(gapCheck);
          const numInp = el("input");
          numInp.type = "number";
          numInp.step = "any";
          numInp.setAttribute("aria-label", "가정 값 입력");
          const syncRow = () => {
            const idx = Number(rowSel.value);
            const cur = vals.series[idx];
            const curVal = typeof cur === "object" && cur !== null ? cur.value : cur;
            numInp.value = curVal === null || curVal === undefined ? "" : String(curVal);
            gapCheck.checked = false;
            numInp.disabled = false;
          };
          const emitSeriesHyp = () => {
            const idx = Number(rowSel.value);
            const nextSeries = vals.series.map((entry, i) => {
              if (i !== idx) return entry;
              const v = gapCheck.checked ? null : (numInp.value.trim() === "" ? null : Number(numInp.value));
              return typeof entry === "object" && entry !== null ? {...entry, value: v} : v;
            });
            hypothesis = {part_id: hypPartId, values: {...vals, series: nextSeries}, label: info.name + " · 가정"};
            draw(compareId);
          };
          syncRow();
          rowSel.addEventListener("change", () => { syncRow(); });
          gapCheck.addEventListener("change", () => {
            numInp.disabled = gapCheck.checked;
            emitSeriesHyp();
          });
          numInp.addEventListener("change", () => { if (!gapCheck.checked) emitSeriesHyp(); });
          controlsArea.append(rowSel, gapLabel, numInp);
        } else if (info.shape === "single") {
          const gapCheck = el("input");
          gapCheck.type = "checkbox";
          gapCheck.setAttribute("aria-label", "현재 값 비우기 (결측 가정)");
          const gapLabel = el("label", "값 비우기 (결측 가정)");
          gapLabel.prepend(gapCheck);
          const numInp = el("input");
          numInp.type = "number";
          numInp.step = "any";
          numInp.setAttribute("aria-label", "가정 현재 값");
          const initNum = resolveScalar(vals);
          numInp.value = initNum === null || initNum === undefined ? "" : String(initNum);
          const emitSingleHyp = () => {
            const v = gapCheck.checked ? null : (numInp.value.trim() === "" ? null : Number(numInp.value));
            hypothesis = {part_id: hypPartId, values: {...vals, value: v}, label: info.name + " · 가정"};
            draw(compareId);
          };
          gapCheck.addEventListener("change", () => {
            numInp.disabled = gapCheck.checked;
            emitSingleHyp();
          });
          numInp.addEventListener("change", () => { if (!gapCheck.checked) emitSingleHyp(); });
          controlsArea.append(gapLabel, numInp);
        }
      };
      partSel.addEventListener("change", () => {
        hypPartId = partSel.value;
        hypPartCache = null;
        hypothesis = null;
        whatifBanner.hidden = true;
        renderHypControls();
        draw(compareId);
      });
      inner.append(el("p", "가정 값을 바꿔 추천 근거 변화를 미리 보세요. 실제 파일은 바뀌지 않아요."), partSel, controlsArea, resetHypBtn);
      await renderHypControls();
    }

    function applyWidths(list) {
      return list.map(item => widthOverrides.has(item.node)
        ? {...item, width: widthOverrides.get(item.node)} : item);
    }

    function mixed() {
      if (!active) return items;
      const rest = active.order.filter(item => !picks.some(pick => pick.node === item.node));
      return applyWidths([...picks, ...rest].sort((a, b) => a.group - b.group));
    }

    function payload(order) {
      return order.map(({id, width}) => ({id, width}));
    }

    function reorderInGroup(item, delta, currentOrder) {
      const groupItems = currentOrder.filter(entry => entry.group === item.group);
      const pos = groupItems.findIndex(entry => entry.node === item.node);
      const targetPos = pos + delta;
      if (pos < 0 || targetPos < 0 || targetPos >= groupItems.length) return;
      [groupItems[pos], groupItems[targetPos]] = [groupItems[targetPos], groupItems[pos]];
      picks = [
        ...picks.filter(pick => pick.group !== item.group),
        ...groupItems.map(entry => ({...entry})),
      ];
      draw(item.id);
    }

    function setWidth(item, nextWidth) {
      const clamped = Math.max(1, Math.min(columns, nextWidth));
      widthOverrides.set(item.node, clamped);
      if (!picks.some(pick => pick.node === item.node)) picks.push({...item, width: clamped});
      else picks = picks.map(pick => pick.node === item.node ? {...pick, width: clamped} : pick);
      draw(item.id);
    }

    function drawAdjust(order, focusId) {
      adjust.replaceChildren();
      const focused = order.find(item => item.id === focusId) || order[0];
      if (!focused) return;
      const groupItems = order.filter(entry => entry.group === focused.group);
      const pos = groupItems.findIndex(entry => entry.node === focused.node);
      adjust.append(el("strong", "선택 부품 조정 · " + focused.title));
      const row = el("div", undefined, "mix-adjust-row");
      const shrink = button("-", () => setWidth(focused, focused.width - 1));
      shrink.setAttribute("aria-label", "폭 줄이기");
      shrink.disabled = !active || focused.width <= 1;
      const widthLabel = el("span", focused.width + " / " + columns + "열", "mix-width");
      const grow = button("+", () => setWidth(focused, focused.width + 1));
      grow.setAttribute("aria-label", "폭 늘리기");
      grow.disabled = !active || focused.width >= columns;
      const up = button("↑", () => reorderInGroup(focused, -1, order));
      up.setAttribute("aria-label", "같은 구역에서 위로");
      up.disabled = !active || pos <= 0;
      const down = button("↓", () => reorderInGroup(focused, 1, order));
      down.setAttribute("aria-label", "같은 구역에서 아래로");
      down.disabled = !active || pos < 0 || pos >= groupItems.length - 1;
      row.append(shrink, widthLabel, grow, up, down);
      adjust.append(row);
      const presets = el("div", undefined, "mix-adjust-presets");
      const presetDefs = [["1열", 1]];
      if (columns >= 4) presetDefs.push(["절반", Math.ceil(columns / 2)]);
      if (columns >= 2) presetDefs.push(["전체", columns]);
      for (const [label, value] of presetDefs) {
        const btn = button(label, () => setWidth(focused, value));
        btn.setAttribute("aria-pressed", String(focused.width === value));
        btn.disabled = !active;
        presets.append(btn);
      }
      adjust.append(presets);
    }

    async function draw(focusId = active?.focus.id) {
      compareId = focusId;
      const seq = ++revision;
      const order = mixed();
      deskBtn.setAttribute("aria-pressed", String(!splitCompare && previewViewport === "full"));
      tabBtn.setAttribute("aria-pressed", String(!splitCompare && previewViewport === "768"));
      mobBtn.setAttribute("aria-pressed", String(!splitCompare && previewViewport === "390"));
      const splitBtn = canvasBar.querySelector("[data-split]");
      if (splitBtn) splitBtn.setAttribute("aria-pressed", String(splitCompare));
      schemeButtons.forEach(btn => btn.setAttribute("aria-pressed", String(btn.dataset.scheme === previewScheme)));
      const vpText = previewViewport === "full" ? "데스크톱" : previewViewport + "px";
      const scText = previewScheme === "auto" ? "자동" : previewScheme === "dark" ? "어둡게" : "밝게";
      syncLabel.textContent = vpText + " · " + scText;
      stage.classList.toggle("mobile", !splitCompare && previewViewport === "390");
      stage.classList.toggle("tablet", !splitCompare && previewViewport === "768");
      stage.classList.toggle("split", splitCompare);
      stage.style.colorScheme = previewScheme === "auto" ? "light dark" : previewScheme;
      [...tabs.children].forEach((tab, i) =>
        tab.setAttribute("aria-pressed", String(i === 0 ? !active : plans[i - 1] === active)));
      reset.disabled = !picks.length && !widthOverrides.size && !includeSwap;
      brief.replaceChildren();
      if (active) {
        brief.append(
          el("strong", active.question),
          el("small", "근거: " + active.evidenceText),
          el("small", "알 수 없는 것: " + active.limitText, "mix-limit"),
        );
      }
      why.textContent = active ? active.focus.title + " · " + active.why : "편집을 시작하기 전의 배치입니다.";
      swapBox.replaceChildren();
      if (draft && active?.suggestedSwap) {
        const sw = active.suggestedSwap;
        swapBox.hidden = false;
        const cb = el("input");
        cb.type = "checkbox";
        cb.checked = includeSwap;
        cb.setAttribute("aria-label", "부품 변경도 포함");
        cb.addEventListener("change", () => {
          includeSwap = cb.checked;
          draw(compareId);
        });
        const lbl = el("label", "부품 변경도 포함" + (sw.userChoice ? " (직접 고른 부품)" : ""));
        lbl.prepend(cb);
        swapBox.append(
          lbl,
          el("small", sw.fromName + " → " + sw.toName + " · 데이터 유지 · " + (sw.slot || "같은 구역") + " · " + (active.focus.width || sw.width) + "열")
        );
      } else {
        swapBox.hidden = true;
      }
      drawAdjust(order, focusId);
      choices.replaceChildren();
      const groups = [...new Set(order.map(item => item.group))];
      let previous;
      for (const item of order) {
        if (groups.length > 1 && previous !== item.group) {
          choices.append(el("small", (groups.indexOf(item.group) + 1) + "구역"));
          previous = item.group;
        }
        const idx = picks.findIndex(pick => pick.node === item.node);
        const pin = button(item.title, () => {
          if (idx < 0) picks.push(item);
          else picks.splice(idx, 1);
          draw(item.id);
          [...choices.children].find(child => child.dataset.key === String(item.i))?.focus();
        });
        pin.dataset.key = String(item.i);
        if (item.id === focusId) pin.classList.add("current");
        pin.prepend(el("b", idx < 0 ? "+" : String(pinNumber(item))));
        pin.append(el("small", item.width + "열"));
        pin.setAttribute("aria-pressed", String(idx >= 0));
        pin.disabled = !active;
        choices.append(pin);
      }
      const current = choices.querySelector(".current");
      if (current && current.offsetTop > controls.offsetTop + controls.clientHeight)
        current.scrollIntoView({block: "nearest"});
      const movedCount = order.filter((item, i) => item.node !== items[i].node).length;
      const resizedCount = order.filter(item => {
        const orig = items.find(entry => entry.node === item.node);
        return orig && orig.width !== item.width;
      }).length;
      const same = movedCount === 0 && resizedCount === 0 && !(draft && active?.suggestedSwap && includeSwap);
      const diffParts = [];
      if (movedCount) diffParts.push("순서 " + movedCount + "개");
      if (resizedCount) diffParts.push("폭 " + resizedCount + "개");
      if (draft && active?.suggestedSwap && includeSwap) diffParts.push("부품 변경 " + active.suggestedSwap.toName);
      status.textContent = draft ? (same ? "현재 배치와 같습니다." :
        (diffParts.join(" · ") + " 변경 · 적용 후 한 번에 취소할 수 있어요.")) :
        "배치 예시입니다. 원본은 바뀌지 않습니다." + (items.length === 36 ? " 최대 36개 영역을 표시합니다." : "");
      accept.disabled = true;
      if (!draft) {
        stage.replaceChildren(grid(order, false));
        accept.disabled = !active;
        return;
      }
      const activeSwaps = active?.suggestedSwap && includeSwap
        ? [{id: active.suggestedSwap.id, kind: active.suggestedSwap.toKind, variant: active.suggestedSwap.variant}]
        : undefined;
      const hypPayload = hypothesis
        ? (hypothesis.edits ? {edits: hypothesis.edits} : {part_id: hypothesis.part_id, values: hypothesis.values})
        : undefined;
      try {
        stage.replaceChildren(el("p", "배치를 불러오고 있어요."));
        const schemeCSS = previewScheme === "auto" ? "" :
          "<style>:root{color-scheme:" + previewScheme + "!important}</style>";
        const buildFrame = (html, labelText) => {
          const frame = el("iframe");
          frame.title = labelText;
          frame.setAttribute("sandbox", "allow-same-origin");
          frame.addEventListener("load", () => {
            const target = frame.contentDocument?.querySelector('[data-part-id="' + CSS.escape(focusId) + '"]');
            if (!target) return;
            target.style.outline = "2px solid var(--dm-accent, #138075)";
            target.style.outlineOffset = "2px";
            const top = target.getBoundingClientRect().top;
            if (top > frame.clientHeight * .55) frame.contentWindow.scrollTo(0, top - 16);
          });
          frame.srcdoc = '<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:">' + schemeCSS + html;
          return frame;
        };
        let latestInv = null;
        if (splitCompare) {
          const [origRes, nextRes] = await Promise.all([
            api("layout-preview", {plan: payload(items)}),
            api("layout-preview", {plan: payload(order), ...(activeSwaps ? {swaps: activeSwaps} : {}), ...(hypPayload ? {hypothesis: hypPayload} : {})}),
          ]);
          if (seq !== revision || !dialog.open) return;
          latestInv = nextRes.inventory;
          const leftPane = el("div", undefined, "split-pane");
          leftPane.append(el("span", "원본", "split-label"), buildFrame(origRes.html, "원본 미리보기"));
          const rightPane = el("div", undefined, "split-pane");
          rightPane.append(el("span", hypPayload ? "새 조합 (가정)" : "새 조합", "split-label"), buildFrame(nextRes.html, "새 조합 미리보기"));
          stage.replaceChildren(leftPane, rightPane);
        } else {
          const res = await api("layout-preview", {plan: payload(order), ...(activeSwaps ? {swaps: activeSwaps} : {}), ...(hypPayload ? {hypothesis: hypPayload} : {})});
          if (seq !== revision || !dialog.open) return;
          latestInv = res.inventory;
          stage.replaceChildren(buildFrame(res.html, "배치 미리보기"));
        }
        if (hypPayload && hypPayload.edits && latestInv) {
          const changedParts = Object.keys(latestInv).filter(pid =>
            JSON.stringify(latestInv[pid]?.summary) !== JSON.stringify(config.inventory?.[pid]?.summary));
          whatifBanner.hidden = false;
          whatifBanner.textContent = "가정 실험 중 · ‘가정’ 값은 저장되지 않아요." +
            (changedParts.length ? " (연결 부품 " + changedParts.length + "개 변화)" : "");
        } else if (hypPayload && latestInv?.[hypPayload.part_id]) {
          const beforeInv = config.inventory?.[hypPayload.part_id];
          const afterInv = latestInv[hypPayload.part_id];
          const impact = [];
          if (beforeInv?.missing !== afterInv.missing) impact.push("결측 " + (beforeInv?.missing || 0) + " → " + afterInv.missing + "개");
          if (beforeInv?.type !== afterInv.type) impact.push("유형 " + (beforeInv?.type || "") + " → " + afterInv.type);
          whatifBanner.hidden = false;
          whatifBanner.textContent = "가정 실험 중 · ‘가정’ 값은 저장되지 않아요." + (impact.length ? " (" + impact.join(" · ") + ")" : "");
        } else {
          whatifBanner.hidden = true;
        }
        accept.disabled = !active || same;
      } catch (error) {
        if (seq === revision) {
          stage.replaceChildren();
          status.textContent = error.message;
        }
      }
    }

    async function commit() {
      const order = mixed();
      try {
        if (draft) {
          const activeSwaps = active?.suggestedSwap && includeSwap
            ? [{id: active.suggestedSwap.id, kind: active.suggestedSwap.toKind, variant: active.suggestedSwap.variant}]
            : undefined;
          const hadHyp = Boolean(hypothesis);
          dialog.close();
          hide();
          return await apply(payload(order), activeSwaps, hadHyp ? "가정 실험 값은 저장하지 않고 배치만 적용했어요." : undefined);
        }
        const currentItems = order.map(item => ({...item}));
        await analyze(currentItems);
        if (order.some((item, i) => !item.node.isConnected ||
            JSON.stringify(item.profile) !== JSON.stringify(currentItems[i].profile))) {
          dialog.close();
          await show();
          rail.prepend(el("p", "화면 데이터가 달라져 다시 분석했어요."));
          return;
        }
        const request = "‘" + active.name + "’ 배치 요청 · " +
          order.map(item => item.title + " (" + item.width + "/" + columns + "열)").join(" → ") +
          ". 기존 데이터와 동작은 유지해 주세요.";
        dialog.close();
        await memo(order[0].node, request);
      } catch (error) { status.textContent = error.message; }
    }
  }
  function openFirst() {
    if (!plans?.length || !items?.length) {
      show().then(() => { if (plans?.length) open(plans[0]); });
      return;
    }
    open(plans[0]);
  }
  return {show, hide, rail, launcher, dialog, forNode, openFirst};
}
