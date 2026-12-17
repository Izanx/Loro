// What a diff shows beyond its lines: the changed part of each one and a way to jump between hunks (COD-03).
const LoroDiff = (() => {
  // [start, end) of what differs in each line of a removed/added pair, or null when they share nothing.
  function changedRanges(before, after) {
    const a = Array.from(before);
    const b = Array.from(after);
    const shortest = Math.min(a.length, b.length);
    let prefix = 0;
    while (prefix < shortest && a[prefix] === b[prefix]) prefix++;
    let suffix = 0;
    while (suffix < shortest - prefix && a[a.length - 1 - suffix] === b[b.length - 1 - suffix]) suffix++;
    if (!(a.slice(0, prefix).join('') + a.slice(a.length - suffix).join('')).trim()) return null;
    return [[prefix, a.length - suffix], [prefix, b.length - suffix]];
  }

  // Line index -> range, for blocks that remove and add the same number of lines.
  function changedParts(lines) {
    const parts = new Map();
    let inHunk = false;
    for (let start = 0; start < lines.length;) {
      if (lines[start].startsWith('@@')) inHunk = true;
      else if (lines[start].startsWith('diff --git')) inHunk = false;
      let added = start;
      while (inHunk && lines[added]?.startsWith('-')) added++;
      let end = added;
      while (inHunk && lines[end]?.startsWith('+')) end++;
      if (added > start && added - start === end - added) {
        for (let offset = 0; offset < added - start; offset++) {
          const ranges = changedRanges(lines[start + offset].slice(1), lines[added + offset].slice(1));
          if (ranges) { parts.set(start + offset, ranges[0]); parts.set(added + offset, ranges[1]); }
        }
      }
      start = Math.max(end, start + 1);
    }
    return parts;
  }

  function html(line, range, esc) {
    if (!range || range[0] >= range[1]) return esc(line || ' ');
    const text = Array.from(line.slice(1));
    return `${esc(line[0] + text.slice(0, range[0]).join(''))}<mark class="diff-mark">${esc(text.slice(...range).join(''))}</mark>${esc(text.slice(range[1]).join(''))}`;
  }

  function jump(body, step) {
    const bar = body.querySelector('[data-review-bar]');
    const margin = 12 + (bar ? bar.offsetHeight : 0);
    const top = body.getBoundingClientRect().top;
    const places = [...body.querySelectorAll('.diff-hunk')].map(hunk => hunk.getBoundingClientRect().top - top);
    const place = step > 0 ? places.find(p => p > margin + 4) : places.reverse().find(p => p < margin - 4);
    if (place !== undefined) body.scrollTop += place - margin;
  }

  function addHunkNav(body) {
    if (body.querySelectorAll('.diff-hunk').length < 2) return;
    const nav = document.createElement('div');
    nav.className = 'sticky bottom-0 left-0 flex justify-end gap-1.5 pointer-events-none';
    for (const [step, icon, label] of [[-1, 'keyboard_arrow_up', 'Previous change'], [1, 'keyboard_arrow_down', 'Next change']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-ghost btn-sm btn-square pointer-events-auto bg-surface-container border border-outline-variant';
      button.title = LoroI18n.t(label);
      button.setAttribute('aria-label', button.title);
      button.innerHTML = `<span class="material-symbols-outlined" aria-hidden="true">${icon}</span>`;
      button.onclick = () => jump(body, step);
      nav.append(button);
    }
    body.append(nav);
  }

  /** A diff as coloured lines (added, removed, hunk and file headers), without review comments. */
  function render(diff, esc) {
    const lines = String(diff || '').split('\n');
    const changed = changedParts(lines);
    let inHunk = false;
    return lines.map((line, index) => {
      let cls = 'diff-line';
      if (line.startsWith('diff --git')) { cls += ' diff-hdr'; inHunk = false; }
      else if (!inHunk && (line.startsWith('+++') || line.startsWith('---'))) cls += ' diff-hdr';
      else if (line.startsWith('@@')) { inHunk = true; cls += ' diff-hunk'; }
      else if (line.startsWith('+')) cls += ' diff-add';
      else if (line.startsWith('-')) cls += ' diff-del';
      else if (!inHunk || line.startsWith('\\')) cls += ' diff-hdr';
      return `<div class="${cls}">${html(line, changed.get(index), esc)}</div>`;
    }).join('');
  }

  /** The same diff on the whole screen, coloured, with the way to wrap long lines. */
  function openFullscreen(title, diff, esc) {
    const { dialog, heading, box } = LoroDialog.create(title, 'full');
    const bar = document.createElement('div');
    bar.className = 'mt-2 flex items-center justify-end gap-2';
    // Wrapped by default; the choice is kept (loro_diff_dialog_wrap), separate from the tools panel's.
    const wrapOn = getUiPreference('diff_dialog_wrap', '1') === '1';
    bar.innerHTML = `<button type="button" data-wrap class="btn btn-sm" aria-pressed="${wrapOn}">${esc(LoroI18n.t('Wrap long lines'))}</button>
      <button type="button" data-close class="btn btn-sm btn-primary">${esc(LoroI18n.t('Close'))}</button>`;
    const body = document.createElement('div');
    body.className = `mt-3 max-h-[76dvh] overflow-auto rounded-box bg-surface${wrapOn ? ' diff-wrap' : ''}`;
    body.innerHTML = render(diff, esc);
    box.append(heading, bar, body);
    document.body.append(dialog);
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    bar.querySelector('[data-close]').onclick = () => dialog.close();
    const wrap = bar.querySelector('[data-wrap]');
    wrap.onclick = () => {
      const on = body.classList.toggle('diff-wrap');
      wrap.setAttribute('aria-pressed', String(on));
      setUiPreference('diff_dialog_wrap', on ? '1' : '0');
    };
    dialog.showModal();
  }

  return { changedParts, html, addHunkNav, render, openFullscreen };
})();
