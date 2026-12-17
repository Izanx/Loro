// The code editor of Loro: CodeMirror with the options both clients offer. Built into one file with
// `npm run build`; the web client and the Android app load the same one.
import { autocompletion, closeBrackets, closeBracketsKeymap, completeAnyWord, completionKeymap } from '@codemirror/autocomplete';
import { defaultKeymap, history, historyKeymap, indentWithTab, redo, undo } from '@codemirror/commands';
import { cpp } from '@codemirror/lang-cpp';
import { css } from '@codemirror/lang-css';
import { go } from '@codemirror/lang-go';
import { html } from '@codemirror/lang-html';
import { java } from '@codemirror/lang-java';
import { javascript } from '@codemirror/lang-javascript';
import { json } from '@codemirror/lang-json';
import { markdown } from '@codemirror/lang-markdown';
import { php } from '@codemirror/lang-php';
import { python } from '@codemirror/lang-python';
import { rust } from '@codemirror/lang-rust';
import { sql } from '@codemirror/lang-sql';
import { xml } from '@codemirror/lang-xml';
import { yaml } from '@codemirror/lang-yaml';
import { StreamLanguage, bracketMatching, foldGutter, foldKeymap, indentOnInput, indentUnit, syntaxHighlighting } from '@codemirror/language';
import { c, csharp, dart, kotlin, objectiveC, scala } from '@codemirror/legacy-modes/mode/clike';
import { gas as asm } from '@codemirror/legacy-modes/mode/gas';
import { clojure } from '@codemirror/legacy-modes/mode/clojure';
import { cmake } from '@codemirror/legacy-modes/mode/cmake';
import { cobol } from '@codemirror/legacy-modes/mode/cobol';
import { coffeeScript } from '@codemirror/legacy-modes/mode/coffeescript';
import { commonLisp } from '@codemirror/legacy-modes/mode/commonlisp';
import { crystal } from '@codemirror/legacy-modes/mode/crystal';
import { d } from '@codemirror/legacy-modes/mode/d';
import { elm } from '@codemirror/legacy-modes/mode/elm';
import { erlang } from '@codemirror/legacy-modes/mode/erlang';
import { fortran } from '@codemirror/legacy-modes/mode/fortran';
import { gherkin } from '@codemirror/legacy-modes/mode/gherkin';
import { haskell } from '@codemirror/legacy-modes/mode/haskell';
import { http } from '@codemirror/legacy-modes/mode/http';
import { jinja2 } from '@codemirror/legacy-modes/mode/jinja2';
import { julia } from '@codemirror/legacy-modes/mode/julia';
import { liveScript } from '@codemirror/legacy-modes/mode/livescript';
import { lua } from '@codemirror/legacy-modes/mode/lua';
import { fSharp, oCaml } from '@codemirror/legacy-modes/mode/mllike';
import { nsis } from '@codemirror/legacy-modes/mode/nsis';
import { pascal } from '@codemirror/legacy-modes/mode/pascal';
import { perl } from '@codemirror/legacy-modes/mode/perl';
import { powerShell } from '@codemirror/legacy-modes/mode/powershell';
import { protobuf } from '@codemirror/legacy-modes/mode/protobuf';
import { pug } from '@codemirror/legacy-modes/mode/pug';
import { puppet } from '@codemirror/legacy-modes/mode/puppet';
import { r } from '@codemirror/legacy-modes/mode/r';
import { sass } from '@codemirror/legacy-modes/mode/sass';
import { scheme } from '@codemirror/legacy-modes/mode/scheme';
import { sparql } from '@codemirror/legacy-modes/mode/sparql';
import { stylus } from '@codemirror/legacy-modes/mode/stylus';
import { stex } from '@codemirror/legacy-modes/mode/stex';
import { tcl } from '@codemirror/legacy-modes/mode/tcl';
import { turtle } from '@codemirror/legacy-modes/mode/turtle';
import { vb } from '@codemirror/legacy-modes/mode/vb';
import { verilog } from '@codemirror/legacy-modes/mode/verilog';
import { vhdl } from '@codemirror/legacy-modes/mode/vhdl';
import { diff } from '@codemirror/legacy-modes/mode/diff';
import { dockerFile } from '@codemirror/legacy-modes/mode/dockerfile';
import { groovy } from '@codemirror/legacy-modes/mode/groovy';
import { nginx } from '@codemirror/legacy-modes/mode/nginx';
import { properties } from '@codemirror/legacy-modes/mode/properties';
import { ruby } from '@codemirror/legacy-modes/mode/ruby';
import { shell } from '@codemirror/legacy-modes/mode/shell';
import { swift } from '@codemirror/legacy-modes/mode/swift';
import { toml } from '@codemirror/legacy-modes/mode/toml';
import { gotoLine, highlightSelectionMatches, openSearchPanel, search, searchKeymap } from '@codemirror/search';
import { Compartment, EditorSelection, EditorState } from '@codemirror/state';
import {
  EditorView, crosshairCursor, drawSelection, highlightActiveLine, highlightActiveLineGutter,
  keymap, lineNumbers, rectangularSelection,
} from '@codemirror/view';
import { classHighlighter } from '@lezer/highlight';
import { vim } from '@replit/codemirror-vim';

const legacy = (mode) => () => StreamLanguage.define(mode);
const LANGUAGES = {
  js: javascript, mjs: javascript, cjs: javascript, jsx: () => javascript({ jsx: true }),
  ts: () => javascript({ typescript: true }), tsx: () => javascript({ typescript: true, jsx: true }),
  py: python, java, json, md: markdown, markdown, html, htm: html, vue: html, svelte: html,
  css, scss: css, less: css, xml, svg: xml, plist: xml, yaml, yml: yaml, sql, rs: rust, go, php,
  cpp, cc: cpp, cxx: cpp, hpp: cpp, h: cpp, c: legacy(c), cs: legacy(csharp), m: legacy(objectiveC),
  kt: legacy(kotlin), kts: legacy(kotlin), scala: legacy(scala), dart: legacy(dart), swift: legacy(swift),
  gradle: legacy(groovy), groovy: legacy(groovy), rb: legacy(ruby), toml: legacy(toml),
  sh: legacy(shell), bash: legacy(shell), zsh: legacy(shell), command: legacy(shell),
  properties: legacy(properties), ini: legacy(properties), env: legacy(properties), conf: legacy(properties),
  nginx: legacy(nginx), diff: legacy(diff), patch: legacy(diff),
  lua: legacy(lua), pl: legacy(perl), perl: legacy(perl), r: legacy(r), hs: legacy(haskell), haskell: legacy(haskell),
  ps1: legacy(powerShell), powershell: legacy(powerShell), pwsh: legacy(powerShell), proto: legacy(protobuf), protobuf: legacy(protobuf),
  cmake: legacy(cmake), clj: legacy(clojure), clojure: legacy(clojure), erl: legacy(erlang), erlang: legacy(erlang),
  elm: legacy(elm), jl: legacy(julia), julia: legacy(julia), ml: legacy(oCaml), ocaml: legacy(oCaml), fs: legacy(fSharp), fsharp: legacy(fSharp),
  pas: legacy(pascal), pascal: legacy(pascal), vb: legacy(vb), vbnet: legacy(vb), v: legacy(verilog), sv: legacy(verilog), verilog: legacy(verilog),
  vhd: legacy(vhdl), vhdl: legacy(vhdl), f90: legacy(fortran), fortran: legacy(fortran), scm: legacy(scheme), scheme: legacy(scheme),
  lisp: legacy(commonLisp), tcl: legacy(tcl), coffee: legacy(coffeeScript), coffeescript: legacy(coffeeScript), ls: legacy(liveScript),
  cr: legacy(crystal), crystal: legacy(crystal), d: legacy(d), http: legacy(http), j2: legacy(jinja2), jinja: legacy(jinja2), jinja2: legacy(jinja2),
  pp: legacy(puppet), puppet: legacy(puppet), sass: legacy(sass), styl: legacy(stylus), stylus: legacy(stylus), pug: legacy(pug), jade: legacy(pug),
  rq: legacy(sparql), sparql: legacy(sparql), ttl: legacy(turtle), turtle: legacy(turtle), asm: legacy(asm), s: legacy(asm),
  cob: legacy(cobol), cobol: legacy(cobol), nsi: legacy(nsis), nsis: legacy(nsis), feature: legacy(gherkin), gherkin: legacy(gherkin),
  tex: legacy(stex), latex: legacy(stex),
};

function language(name) {
  const file = String(name || '').split('/').pop().toLowerCase();
  const found = file.startsWith('dockerfile') ? legacy(dockerFile) : LANGUAGES[file.split('.').pop()];
  return found ? found() : [];
}

const SPANISH = {
  Find: 'Buscar', Replace: 'Reemplazar', next: 'siguiente', previous: 'anterior', all: 'todas',
  'match case': 'distinguir mayúsculas', regexp: 'expresión regular', 'by word': 'palabra completa',
  replace: 'reemplazar', 'replace all': 'reemplazar todas', close: 'cerrar', 'Go to line': 'Ir a la línea', go: 'ir',
  'current match': 'coincidencia actual', 'on line': 'en la línea', 'replaced match on line $': 'reemplazada en la línea $',
  'replaced $ matches': '$ coincidencias reemplazadas', 'Fold line': 'Plegar línea', 'Unfold line': 'Desplegar línea',
  'folded code': 'código plegado', unfold: 'desplegar', Completions: 'Sugerencias',
};

const frame = EditorView.theme({
  '&': { height: '100%', color: 'var(--ed-fg)', backgroundColor: 'var(--ed-bg)' },
  '.cm-scroller': { fontFamily: 'var(--ed-font, monospace)', lineHeight: '1.55' },
  '.cm-content': { caretColor: 'var(--ed-accent)' },
  '.cm-cursor, .cm-dropCursor': { borderLeftColor: 'var(--ed-accent)' },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground': { backgroundColor: 'var(--ed-selection)' },
  '.cm-gutters': { backgroundColor: 'var(--ed-bg)', color: 'var(--ed-muted)', borderRight: '1px solid var(--ed-line)' },
  '.cm-activeLine, .cm-activeLineGutter': { backgroundColor: 'var(--ed-active)' },
  '.cm-panels': { backgroundColor: 'var(--ed-bg)', color: 'var(--ed-fg)' },
  '.cm-panels-top': { borderBottom: '1px solid var(--ed-line)' },
  '.cm-textfield': { backgroundColor: 'transparent', color: 'var(--ed-fg)', border: '1px solid var(--ed-line)', borderRadius: '8px' },
  '.cm-button': { background: 'transparent', color: 'var(--ed-fg)', border: '1px solid var(--ed-line)', borderRadius: '8px' },
  '.cm-searchMatch': { backgroundColor: 'var(--ed-match)' },
  '.cm-searchMatch-selected': { outline: '2px solid var(--ed-accent)' },
  '.cm-tooltip': { backgroundColor: 'var(--ed-bg)', color: 'var(--ed-fg)', border: '1px solid var(--ed-line)' },
});

/** `options`: { wrap, fold, suggest, readOnly, vim }. */
export function create(parent, { doc = '', name = '', spanish = false, options = {}, onChange, onSave } = {}) {
  const switches = {
    vim: [new Compartment(), (on) => (on ? vim() : [])],
    wrap: [new Compartment(), (on) => (on ? EditorView.lineWrapping : [])],
    fold: [new Compartment(), (on) => (on ? foldGutter() : [])],
    suggest: [new Compartment(), (on) => (on ? autocompletion() : [])],
    readOnly: [new Compartment(), (on) => (on ? [EditorState.readOnly.of(true), EditorView.editable.of(false)] : [])],
  };
  const wanted = { wrap: false, fold: true, suggest: true, readOnly: false, vim: false, ...options };
  const unit = /\.(go)$/i.test(name) || /(^|\/)makefile$/i.test(name) ? '\t' : /^\t/m.test(doc) ? '\t' : /^ {2}\S/m.test(doc) ? '  ' : '    ';
  const view = new EditorView({
    parent,
    state: EditorState.create({
      doc,
      extensions: [
        // Vim goes first so its keys win over the ones below.
        switches.vim[0].of(switches.vim[1](wanted.vim)),
        keymap.of([{ key: 'Mod-s', preventDefault: true, run: () => { onSave?.(); return true; } }]),
        lineNumbers(), highlightActiveLine(), highlightActiveLineGutter(), history(), drawSelection(),
        EditorState.allowMultipleSelections.of(true), rectangularSelection(), crosshairCursor(),
        indentOnInput(), indentUnit.of(unit), bracketMatching(), closeBrackets(), highlightSelectionMatches(), search({ top: true }),
        language(name), EditorState.languageData.of(() => [{ autocomplete: completeAnyWord }]),
        syntaxHighlighting(classHighlighter), frame,
        EditorState.phrases.of(spanish ? SPANISH : {}),
        ...['wrap', 'fold', 'suggest', 'readOnly'].map((key) => switches[key][0].of(switches[key][1](wanted[key]))),
        keymap.of([...closeBracketsKeymap, ...defaultKeymap, ...searchKeymap, ...historyKeymap, ...foldKeymap, ...completionKeymap, indentWithTab]),
        EditorView.contentAttributes.of({ spellcheck: 'false', autocorrect: 'off', autocapitalize: 'off', 'aria-label': name }),
        EditorView.updateListener.of((update) => { if (update.docChanged) onChange?.(update.state.doc.toString()); }),
      ],
    }),
  });
  const clamp = (at) => Math.max(0, Math.min(at, view.state.doc.length));
  return {
    text: () => view.state.doc.toString(),
    setText(text) {
      const { anchor } = view.state.selection.main;
      view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: text }, selection: { anchor: Math.min(anchor, text.length) } });
    },
    configure(next) {
      view.dispatch({ effects: Object.keys(next).filter((key) => switches[key]).map((key) => switches[key][0].reconfigure(switches[key][1](next[key]))) });
    },
    goToLine(number) {
      const line = view.state.doc.line(Math.max(1, Math.min(number, view.state.doc.lines)));
      view.dispatch({ selection: { anchor: line.from }, effects: EditorView.scrollIntoView(line.from, { y: 'center' }) });
      view.focus();
    },
    selection: () => [view.state.selection.main.anchor, view.state.selection.main.head],
    select(anchor, head) { view.dispatch({ selection: EditorSelection.single(clamp(anchor), clamp(head)) }); },
    scroll: () => view.scrollDOM.scrollTop,
    scrollTo(top) { view.requestMeasure({ read: () => null, write: () => { view.scrollDOM.scrollTop = top; } }); },
    search: () => openSearchPanel(view),
    askLine: () => gotoLine(view),
    undo: () => undo(view),
    redo: () => redo(view),
    insert(text) { view.dispatch(view.state.replaceSelection(text)); view.focus(); },
    focus: () => view.focus(),
    destroy: () => view.destroy(),
  };
}
