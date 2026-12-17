// What the terminal view adds to the raw output: links to files and pages and the kind of each line (COD-06).
const LoroTerminalText = (() => {
  const URL_LINK = /https?:\/\/[^\s<>"'`]+/g;
  const PYTHON_LINK = /File "([^"\n]+)", line (\d+)/g;
  const FILE_LINK = /(?:file:\/\/)?(?:\.?\/)?(?:[\w@.+~-]+\/)*[\w@+-][\w@.+-]*\.[A-Za-z][A-Za-z0-9]{0,7}:\d+(?::\d+)?/g;
  const NOTHING_WRONG = /\b(?:0|no) (?:errors?|warnings?|fail\w*)\b/i;
  const ERROR = /\b(?:error|errors|failed|failure|fatal|exception|traceback)\b|^e: |✗|✘/i;
  const WARNING = /\b(?:warn|warning|warnings|deprecated)\b|^w: /i;
  const SUCCESS = /\b(?:passed|success|successful|succeeded)\b|BUILD SUCCESSFUL|^OK\b|✓|✔/;

  function level(line) {
    if (NOTHING_WRONG.test(line)) return null;
    return ERROR.test(line) ? 'error' : WARNING.test(line) ? 'warn' : SUCCESS.test(line) ? 'ok' : null;
  }

  function links(text) {
    const found = [];
    const add = (start, end, kind, target) => {
      if (!found.some((other) => start < other.end && end > other.start)) found.push({ start, end, kind, target });
    };
    for (const match of text.matchAll(URL_LINK)) {
      const url = match[0].replace(/[),.;:!?\]}]+$/, '');
      add(match.index, match.index + url.length, 'url', url);
    }
    for (const match of text.matchAll(PYTHON_LINK)) add(match.index, match.index + match[0].length, 'file', `${match[1]}:${match[2]}`);
    for (const match of text.matchAll(FILE_LINK)) {
      add(match.index, match.index + match[0].length, 'file', match[0].replace(/^file:\/\//, '').replace(/(:\d+):\d+$/, '$1'));
    }
    return found.sort((a, b) => a.start - b.start);
  }

  return { level, links };
})();
