// Saved prompts with {{variables}}: asked for when used, except the ones Loro already knows.
const LoroTemplates = (() => {
  const PATTERN = /\{\{\s*([^{}\n]{1,40}?)\s*\}\}/g;
  const AUTOMATIC = { project: 'project', proyecto: 'project', branch: 'branch', rama: 'branch', clipboard: 'clipboard', portapapeles: 'clipboard' };

  const variables = (content) => [...new Set([...content.matchAll(PATTERN)].map(match => match[1]))];

  async function known(kind) {
    try {
      if (kind === 'project') return activeWorkdir.split('/').filter(Boolean).pop() || '';
      if (kind === 'clipboard') return await navigator.clipboard.readText();
      const response = await apiFetch(`/git/workspace?${new URLSearchParams({ workdir: activeWorkdir })}`);
      return response.ok ? (await response.json()).branch : '';
    } catch (_) { return ''; }
  }

  // The text with every variable replaced, or null when the user backs out.
  async function fill(content) {
    const names = variables(content);
    if (!names.length) return content;
    const values = new Map();
    const ask = [];
    for (const name of names) {
      const kind = AUTOMATIC[name.toLowerCase()];
      const value = kind ? await known(kind) : '';
      if (value) values.set(name, value);
      else ask.push(name);
    }
    if (ask.length) {
      const answers = await LoroDialog.form({
        title: LoroI18n.t('Fill in the template'),
        fields: ask.map((name, index) => ({ name: `v${index}`, label: name, value: '' })),
        ok: LoroI18n.t('Use'),
      });
      if (!answers) return null;
      ask.forEach((name, index) => values.set(name, answers[`v${index}`] || ''));
    }
    return content.replace(PATTERN, (_, name) => values.get(name) ?? '');
  }

  return { fill, variables };
})();
