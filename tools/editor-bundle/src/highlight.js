// Read-only colouring of the code blocks in the conversation. Same language definitions as the editor,
// but without the editor itself, so it stays small. Built with `npm run build`.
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
import { StreamLanguage } from '@codemirror/language';
import { c, csharp, dart, kotlin, scala } from '@codemirror/legacy-modes/mode/clike';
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
import { classHighlighter, highlightCode } from '@lezer/highlight';

const legacy = (mode) => () => StreamLanguage.define(mode);
const LANGUAGES = {
  js: javascript, javascript, mjs: javascript, jsx: () => javascript({ jsx: true }),
  ts: () => javascript({ typescript: true }), typescript: () => javascript({ typescript: true }),
  tsx: () => javascript({ typescript: true, jsx: true }),
  py: python, python, java, json, jsonc: json, md: markdown, markdown, html, htm: html, vue: html,
  css, scss: css, less: css, xml, svg: xml, yaml, yml: yaml, sql, rs: rust, rust, go, golang: go, php,
  cpp, 'c++': cpp, h: cpp, c: legacy(c), cs: legacy(csharp), csharp: legacy(csharp),
  kt: legacy(kotlin), kotlin: legacy(kotlin), scala: legacy(scala), dart: legacy(dart), swift: legacy(swift),
  gradle: legacy(groovy), groovy: legacy(groovy), rb: legacy(ruby), ruby: legacy(ruby), toml: legacy(toml),
  sh: legacy(shell), bash: legacy(shell), zsh: legacy(shell), shell: legacy(shell), console: legacy(shell),
  properties: legacy(properties), ini: legacy(properties), env: legacy(properties), conf: legacy(properties),
  nginx: legacy(nginx), diff: legacy(diff), patch: legacy(diff),
  dockerfile: legacy(dockerFile), docker: legacy(dockerFile),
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
const MAX_CHARS = 60000;  // beyond this the block stays plain: colouring it would stall the page

const escapeHtml = (text) => text.replace(/[&<>]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[ch]);

/** The block as HTML with `tok-*` classes, or null when the language is unknown or the block too long. */
function highlight(code, name) {
  const make = LANGUAGES[String(name || '').toLowerCase()];
  if (!make || code.length > MAX_CHARS) return null;
  try {
    const built = make();
    const parser = (built.language || built).parser;
    const tree = parser.parse(code);
    let out = '';
    highlightCode(
      code, tree, classHighlighter,
      (text, classes) => { out += classes ? `<span class="${classes}">${escapeHtml(text)}</span>` : escapeHtml(text); },
      () => { out += '\n'; },
    );
    return out;
  } catch (_) {
    return null;
  }
}

export { highlight };
