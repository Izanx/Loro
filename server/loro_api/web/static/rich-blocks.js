/* Rich blocks in an agent's answer (CAP-22): ```loro-chart and ```loro-actions with a JSON body.
 *
 * Loro draws them with its own components. It never runs the agent's code and never inserts its HTML:
 * every text goes through LoroSafe.esc, numbers are checked to be finite and drawn from our own geometry.
 *
 * LoroRich.render(lang, code, t) -> HTML string, or null when the block is not one of ours or its data is
 * invalid (the caller then shows it as plain code). It never throws. `t` translates the fixed texts.
 */
window.LoroRich = (() => {
  const MAX_LABELS = 12;
  const MAX_SERIES = 4;
  const MAX_POINTS = 200;
  const MAX_TEXT = 60;
  const MAX_ACTIONS = 6;
  const MAX_ACTION_LABEL = 40;
  const MAX_PROMPT = 2000;
  const MAX_PATH = 300;
  const CHART_TYPES = ['bar', 'line', 'pie'];
  // Local commands that need no turn (06-composer.js); anything else is dropped.
  const COMMANDS = ['/estado', '/tests', '/lint', '/run', '/diffs'];
  const COLORS = ['--lo-primary', '--lo-secondary', '--lo-tertiary', '--lo-warning'];

  const esc = (v) => (window.LoroSafe ? window.LoroSafe.esc(v) : String(v ?? '').replace(/[&<>"'`]/g, (c) => `&#${c.charCodeAt(0)};`));
  const clip = (v, n) => { const s = String(v).replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
  const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
  const num = (n) => String(Number(n.toPrecision(4)));
  const px = (n) => n.toFixed(1);
  const color = (i) => `rgb(var(${COLORS[i % COLORS.length]}))`;

  function parseJson(code) {
    try { return JSON.parse(code); } catch (_) { return undefined; }
  }

  /** Chart spec from the agent's data, or null. Texts are clipped; counts and numbers are hard limits. */
  function validateChart(data) {
    if (!isObj(data) || !CHART_TYPES.includes(data.type)) return null;
    if (!Array.isArray(data.labels) || !data.labels.length || data.labels.length > MAX_LABELS) return null;
    if (!Array.isArray(data.series) || !data.series.length || data.series.length > MAX_SERIES) return null;
    if (data.labels.length * data.series.length > MAX_POINTS) return null;
    if (data.labels.some((l) => typeof l !== 'string' && typeof l !== 'number')) return null;
    const series = [];
    for (const s of data.series) {
      if (!isObj(s) || !Array.isArray(s.values) || s.values.length !== data.labels.length) return null;
      if (!s.values.every((v) => typeof v === 'number' && Number.isFinite(v))) return null;
      series.push({ name: clip(s.name ?? '', MAX_TEXT), values: s.values.slice() });
    }
    if (data.type === 'pie') {
      const values = series[0].values;
      if (values.some((v) => v < 0) || !(values.reduce((a, b) => a + b, 0) > 0)) return null;
    }
    return {
      type: data.type,
      title: typeof data.title === 'string' ? clip(data.title, MAX_TEXT) : '',
      labels: data.labels.map((l) => clip(l, MAX_TEXT)),
      series: data.type === 'pie' ? [series[0]] : series,
    };
  }

  /** A project-relative path: no absolute path, no `..`, no home, no drive or scheme. */
  function safeRelativePath(value) {
    if (typeof value !== 'string') return null;
    const path = value.trim();
    if (!path || path.length > MAX_PATH) return null;
    if (/[\u0000-\u001f\\]/.test(path) || /^[/~]/.test(path) || /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(path)) return null;
    if (path.split('/').some((part) => part === '..')) return null;
    return path;
  }

  /** Buttons from the agent's data: only the closed list of actions; invalid ones are dropped. */
  function validateActions(data) {
    if (!isObj(data) || !Array.isArray(data.actions)) return null;
    const actions = [];
    for (const item of data.actions) {
      if (actions.length >= MAX_ACTIONS) break;
      if (!isObj(item) || typeof item.label !== 'string' || typeof item.value !== 'string') continue;
      const label = clip(item.label, MAX_ACTION_LABEL);
      if (!label) continue;
      if (item.do === 'command') {
        const command = item.value.trim();
        if (COMMANDS.includes(command)) actions.push({ label, do: 'command', value: command });
      } else if (item.do === 'open_file') {
        const path = safeRelativePath(item.value);
        if (path) actions.push({ label, do: 'open_file', value: path });
      } else if (item.do === 'prompt') {
        const text = item.value.trim();
        if (text && text.length <= MAX_PROMPT) actions.push({ label, do: 'prompt', value: text });
      }
    }
    return actions.length ? actions : null;
  }

  const SR_ONLY = 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap';
  const AXIS_TEXT = 'fill:rgb(var(--lo-on-surface-variant));font-size:10px;font-family:inherit';

  function dataTable(spec, t) {
    const head = `<tr><th scope="col">${esc(t('Category'))}</th>${spec.series.map((s, i) => `<th scope="col">${esc(s.name || `${t('Series')} ${i + 1}`)}</th>`).join('')}</tr>`;
    const rows = spec.labels.map((l, r) => `<tr><th scope="row">${esc(l)}</th>${spec.series.map((s) => `<td>${esc(num(s.values[r]))}</td>`).join('')}</tr>`).join('');
    return `<table style="${SR_ONLY}">${head}${rows}</table>`;
  }

  function summary(spec, t) {
    const kind = { bar: t('Bar chart'), line: t('Line chart'), pie: t('Pie chart') }[spec.type];
    const parts = spec.series.map((s, i) => `${s.name || `${t('Series')} ${i + 1}`}: ${spec.labels.map((l, r) => `${l} ${num(s.values[r])}`).join(', ')}`);
    return `${kind}${spec.title ? ` - ${spec.title}` : ''}. ${parts.join('. ')}`;
  }

  const W = 320, H = 180, L = 36, R = 8, T = 10, B = 34;

  function cartesian(spec) {
    const all = spec.series.flatMap((s) => s.values);
    let lo = Math.min(0, ...all), hi = Math.max(0, ...all);
    if (lo === hi) hi = lo + 1;
    const plotW = W - L - R, plotH = H - T - B;
    const y = (v) => T + plotH - ((v - lo) / (hi - lo)) * plotH;
    const n = spec.labels.length;
    const step = plotW / n;
    let svg = '';
    for (let i = 0; i <= 4; i++) {
      const v = lo + ((hi - lo) * i) / 4;
      svg += `<line x1="${L}" x2="${W - R}" y1="${px(y(v))}" y2="${px(y(v))}" style="stroke:rgb(var(--lo-outline-variant));stroke-width:1"/>`
        + `<text x="${L - 4}" y="${px(y(v) + 3)}" text-anchor="end" style="${AXIS_TEXT}">${esc(num(v))}</text>`;
    }
    spec.labels.forEach((label, i) => {
      const shown = label.length > 8 ? `${label.slice(0, 7)}…` : label;
      const cx = L + step * (i + 0.5);
      svg += `<text x="${px(cx)}" y="${H - B + 14}" text-anchor="middle" style="${AXIS_TEXT}"><title>${esc(label)}</title>${esc(shown)}</text>`;
    });
    if (spec.type === 'bar') {
      const group = step * 0.7, bar = group / spec.series.length;
      spec.series.forEach((s, si) => s.values.forEach((v, i) => {
        const x = L + step * i + (step - group) / 2 + bar * si;
        const top = Math.min(y(v), y(0)), height = Math.abs(y(v) - y(0));
        svg += `<rect x="${px(x)}" y="${px(top)}" width="${px(Math.max(bar - 1, 1))}" height="${px(Math.max(height, 1))}" rx="2" style="fill:${color(si)}"><title>${esc(`${spec.labels[i]}: ${num(v)}`)}</title></rect>`;
      }));
    } else {
      spec.series.forEach((s, si) => {
        const pts = s.values.map((v, i) => `${px(L + step * (i + 0.5))},${px(y(v))}`);
        svg += `<polyline points="${pts.join(' ')}" style="fill:none;stroke:${color(si)};stroke-width:2;stroke-linejoin:round;stroke-linecap:round"/>`;
        s.values.forEach((v, i) => {
          svg += `<circle cx="${px(L + step * (i + 0.5))}" cy="${px(y(v))}" r="3" style="fill:${color(si)}"><title>${esc(`${spec.labels[i]}: ${num(v)}`)}</title></circle>`;
        });
      });
    }
    return svg;
  }

  function pie(spec) {
    const values = spec.series[0].values;
    const total = values.reduce((a, b) => a + b, 0);
    const cx = W / 2, cy = H / 2, r = 70;
    const live = values.filter((v) => v > 0).length;
    let angle = -Math.PI / 2, svg = '';
    values.forEach((v, i) => {
      if (v <= 0) return;
      const title = `<title>${esc(`${spec.labels[i]}: ${num(v)} (${Math.round((v / total) * 100)}%)`)}</title>`;
      if (live === 1) { svg += `<circle cx="${cx}" cy="${cy}" r="${r}" style="fill:${color(i)}">${title}</circle>`; return; }
      const next = angle + (v / total) * Math.PI * 2;
      const large = next - angle > Math.PI ? 1 : 0;
      svg += `<path d="M${cx},${cy} L${px(cx + r * Math.cos(angle))},${px(cy + r * Math.sin(angle))} A${r},${r} 0 ${large} 1 ${px(cx + r * Math.cos(next))},${px(cy + r * Math.sin(next))} Z" style="fill:${color(i)};stroke:rgb(var(--lo-surface-low));stroke-width:1">${title}</path>`;
      angle = next;
    });
    return svg;
  }

  function legend(spec, t) {
    const items = spec.type === 'pie'
      ? spec.labels.map((l, i) => [color(i), l])
      : (spec.series.length > 1 ? spec.series.map((s, i) => [color(i), s.name || `${t('Series')} ${i + 1}`]) : []);
    if (!items.length) return '';
    return `<div class="flex flex-wrap gap-x-3 gap-y-1 mt-1" aria-hidden="true">${items.map(([c, name]) => `<span class="inline-flex items-center gap-1 font-label text-[11px] text-on-surface-variant"><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${c}"></span>${esc(name)}</span>`).join('')}</div>`;
  }

  function chartHtml(spec, t) {
    const body = spec.type === 'pie' ? pie(spec) : cartesian(spec);
    return `<figure class="loro-rich loro-chart my-2 rounded-xl bg-surface-container-low border border-outline-variant p-3 overflow-x-auto">`
      + (spec.title ? `<figcaption class="font-label text-[12px] font-semibold text-on-surface mb-1">${esc(spec.title)}</figcaption>` : '')
      + `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(summary(spec, t))}" style="width:100%;max-width:480px;height:auto;display:block">${body}</svg>`
      + `${legend(spec, t)}${dataTable(spec, t)}</figure>`;
  }

  function actionsHtml(actions, t) {
    const icon = { command: 'play_arrow', open_file: 'description', prompt: 'edit_note' };
    const buttons = actions.map((a) => {
      const attr = a.do === 'command' ? 'data-rich-command' : a.do === 'open_file' ? 'data-chat-file' : 'data-rich-prompt';
      const hint = a.do === 'command' ? a.value : a.do === 'open_file' ? a.value : t('Fills the message box');
      return `<button type="button" ${attr}="${esc(a.value)}" title="${esc(hint)}" class="btn btn-sm gap-1">`
        + `<span class="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">${icon[a.do]}</span>${esc(a.label)}</button>`;
    });
    return `<div class="loro-rich loro-actions my-2 flex flex-wrap gap-2" role="group">${buttons.join('')}</div>`;
  }

  function render(lang, code, t) {
    try {
      const tr = typeof t === 'function' ? t : (s) => s;
      const kind = String(lang || '').toLowerCase();
      if (kind !== 'loro-chart' && kind !== 'loro-actions') return null;
      const data = parseJson(String(code || ''));
      if (data === undefined) return null;
      if (kind === 'loro-chart') {
        const spec = validateChart(data);
        return spec ? chartHtml(spec, tr) : null;
      }
      const actions = validateActions(data);
      return actions ? actionsHtml(actions, tr) : null;
    } catch (_) {
      return null;
    }
  }

  const isRich = (lang) => /^loro-(?:chart|actions)$/i.test(String(lang || ''));

  return { render, isRich, validateChart, validateActions, safeRelativePath, COMMANDS };
})();
