// The terminal screen: xterm.js dressed with Loro's colours, links, error highlighting and search.
// It only knows how to show bytes and report what the user types or the size it needs; the sessions live in terminal-workspace.js.
const LoroTerminalScreen = (() => {
  const LIMITS = { rows: [8, 300], columns: [20, 500] }; // what the server accepts for a PTY size
  const MAX_SCAN = 400; // lines looked at for highlighting after each write

  // xterm only takes colours it can parse: the computed «rgb(...)» of the host and the «#rrggbb» palette of theme.css.
  function theme(style) {
    const read = (name) => style.getPropertyValue(name).trim();
    const palette = Array.from({ length: 16 }, (_, index) => read(`--vt-${index}`));
    const [black, red, green, yellow, blue, magenta, cyan, white, ...bright] = palette;
    return {
      background: style.backgroundColor, foreground: style.color, cursor: style.color, cursorAccent: style.backgroundColor,
      selectionBackground: 'rgba(120, 150, 255, 0.35)',
      black, red, green, yellow, blue, magenta, cyan, white,
      brightBlack: bright[0], brightRed: bright[1], brightGreen: bright[2], brightYellow: bright[3],
      brightBlue: bright[4], brightMagenta: bright[5], brightCyan: bright[6], brightWhite: bright[7],
    };
  }

  const clamp = (value, [low, high]) => Math.max(low, Math.min(high, value));
  const size = (term) => ({ rows: clamp(term.rows, LIMITS.rows), columns: clamp(term.cols, LIMITS.columns) });

  // The addons' bundles publish their module (`window.FitAddon = { FitAddon }`), xterm.js publishes the class itself:
  // both shapes are accepted, so the screen does not fail with «FitAddon is not a constructor».
  const classOf = (value, name) => (value && typeof value === 'object' && typeof value[name] === 'function' ? value[name] : value);

  // Builds the screen inside `host`. `on` receives: data(text) typed, size({rows, columns}), link(kind, target), results(index, count).
  function create(host, on, libraries = window) {
    const { observe = true } = libraries;
    const Terminal = classOf(libraries.Terminal, 'Terminal');
    const FitAddon = classOf(libraries.FitAddon, 'FitAddon');
    const SearchAddon = classOf(libraries.SearchAddon, 'SearchAddon');
    const Unicode11Addon = classOf(libraries.Unicode11Addon, 'Unicode11Addon');
    const style = () => getComputedStyle(host);
    const term = new Terminal({
      allowProposedApi: true, // the Unicode and search decorations need it
      cursorBlink: true,
      fontSize: 12,
      fontFamily: style().fontFamily,
      lineHeight: 1.25,
      scrollback: 5000,
      macOptionIsMeta: true,
      theme: theme(style()),
    });
    const fit = new FitAddon();
    const search = new SearchAddon();
    term.loadAddon(fit);
    term.loadAddon(search);
    if (Unicode11Addon) {
      term.loadAddon(new Unicode11Addon());
      term.unicode.activeVersion = '11'; // wide characters (CJK, emoji) take two cells
    }
    term.open(host);

    term.onData((data) => on.data(data));
    term.onResize(() => on.size(size(term)));
    // Ctrl+C copies when something is selected (and is the interrupt otherwise), as in other terminals.
    term.attachCustomKeyEventHandler((event) => {
      if (event.type === 'keydown' && event.ctrlKey && !event.metaKey && event.key.toLowerCase() === 'c' && term.hasSelection()) {
        navigator.clipboard?.writeText(term.getSelection()).catch(() => {});
        term.clearSelection();
        return false;
      }
      return true;
    });

    term.registerLinkProvider({
      provideLinks(row, done) {
        const line = term.buffer.active.getLine(row - 1);
        if (!line) return done(undefined);
        done(LoroTerminalText.links(line.translateToString(true)).map(({ start, end, kind, target }) => ({
          range: { start: { x: start + 1, y: row }, end: { x: end, y: row } },
          text: target,
          activate: () => on.link(kind, target),
        })));
      },
    });

    // Error, warning and success lines the program did not colour itself (COD-06). Only the normal screen: full-screen programs paint their own.
    let highlighting = false;
    let scanned = null; // marker on the last line already looked at
    let decorations = [];
    const levelColour = () => {
      const { red, yellow, green } = theme(style());
      return { error: red, warn: yellow, ok: green };
    };
    function scan() {
      const buffer = term.buffer.active;
      if (!highlighting || buffer.type !== 'normal') return;
      const current = buffer.baseY + buffer.cursorY;
      const from = Math.max(scanned && !scanned.isDisposed ? scanned.line + 1 : 0, current - MAX_SCAN);
      const colours = levelColour();
      const cell = buffer.getNullCell();
      for (let at = from; at < current; at++) {
        const line = buffer.getLine(at);
        const text = line?.translateToString(true);
        if (!text) continue;
        const level = LoroTerminalText.level(text);
        if (!level) continue;
        let painted = false;
        for (let x = 0; x < text.length && !painted; x++) painted = !line.getCell(x, cell).isFgDefault();
        if (painted) continue;
        const marker = term.registerMarker(at - current);
        if (!marker) continue;
        const decoration = term.registerDecoration({ marker, x: 0, width: text.length, foregroundColor: colours[level] });
        if (decoration) decorations.push(decoration);
      }
      scanned?.dispose();
      scanned = term.registerMarker(-1) || null;
    }
    function clearHighlights() {
      decorations.forEach((decoration) => decoration.dispose());
      decorations = [];
    }

    const searchOptions = (incremental) => ({
      incremental,
      decorations: {
        matchBackground: '#665c00', matchOverviewRuler: '#d4b106',
        activeMatchBackground: '#a67c00', activeMatchColorOverviewRuler: '#ffd666',
      },
    });
    search.onDidChangeResults?.(({ resultIndex, resultCount }) => on.results(resultIndex, resultCount));

    let pending;
    function refit() {
      clearTimeout(pending);
      pending = setTimeout(() => {
        if (host.clientWidth > 0 && host.clientHeight > 0) fit.fit();
      }, 80);
    }
    let resizer = null;
    let themer = null;
    if (observe) {
      resizer = new ResizeObserver(refit);
      resizer.observe(host);
      // The palette follows the light/dark switch and the colour themes, which change attributes of <html>.
      themer = new MutationObserver(() => { term.options.theme = theme(style()); });
      themer.observe(document.documentElement, { attributes: true });
    }

    return {
      term,
      write(text) { term.write(text, scan); },
      reset() { clearHighlights(); scanned?.dispose(); scanned = null; term.reset(); },
      fit() { if (host.clientWidth > 0 && host.clientHeight > 0) fit.fit(); },
      focus() { term.focus(); },
      size: () => size(term),
      highlight(enabled) { highlighting = enabled; if (!enabled) clearHighlights(); },
      find(query, { backwards = false, incremental = false } = {}) {
        if (!query) { search.clearDecorations(); on.results(-1, 0); return false; }
        const options = searchOptions(incremental);
        return backwards ? search.findPrevious(query, options) : search.findNext(query, options);
      },
      clearSearch() { search.clearDecorations(); },
      // The last characters of what is on the screen and in the scrollback, to hand to the chat.
      text(limit) {
        const buffer = term.buffer.active;
        const lines = [];
        for (let at = buffer.length - 1, total = 0; at >= 0 && total < limit; at--) {
          const line = buffer.getLine(at)?.translateToString(true) ?? '';
          lines.unshift(line);
          total += line.length + 1;
        }
        return lines.join('\n').trim().slice(-limit);
      },
      dispose() { resizer?.disconnect(); themer?.disconnect(); clearTimeout(pending); term.dispose(); },
    };
  }

  return { create, theme, size };
})();
