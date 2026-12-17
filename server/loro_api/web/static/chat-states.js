// UX-20: open the chat as `/?states=1` to see the usual states of a conversation at a glance (for reviewing the look).
// It only fills the screen with sample messages drawn by the real renderer; nothing is sent or saved.
(() => {
  if (!new URLSearchParams(location.search).has('states')) return;
  const now = Date.now();
  const user = (text, extra = {}) => ({ role: 'user', text, atts: [], steps: [], streaming: false, createdMs: now, ...extra });
  const bot = (text, extra = {}) => ({ role: 'assistant', text, atts: [], steps: [], streaming: false, createdMs: now, ...extra });
  const tool = (key, toolName, label, detail, extra = {}) => ({
    kind: 'tool', key, toolName, icon: 'terminal', label, detail, rawDetail: detail, output: '', paths: [], phase: 'DONE', startedMs: now - 4000, endedMs: now, ...extra,
  });
  const longOutput = Array.from({ length: 400 }, (_, i) => `line ${i + 1}: some output of a long command`).join('\n');
  const long = Array.from({ length: 30 }, (_, i) => `Line ${i + 1} of a long message that goes on and on.`).join('\n');
  const edited = '/Users/me/project/app/src/Main.kt';

  function samples() {
    return [
      user('— Chat states: every kind of message below is a sample —'),
      bot('A normal answer with **bold**, `code` and a list:\n\n- one\n- two', { durationSeconds: 42 }),
      user('> an earlier answer that I quote\n\nand my reply under it'),
      user(long),
      bot('', { streaming: true, status: LoroI18n.t('Thinking…'), steps: [tool('s1', 'bash', 'Running a command', 'ls -la', { phase: 'RUNNING', endedMs: 0 })] }),
      bot('It ran a command with a huge output.', { durationSeconds: 75, steps: [tool('s2', 'bash', 'Running a command', 'cat big.log', { output: longOutput })] }),
      bot('⚠️ The engine needs you to log in again.', { turnOutcome: 'error', errorKind: 'auth' }),
      bot('⚠️ Claude Code has run out of quota · resets at 19:00', { turnOutcome: 'quota', errorKind: 'quota' }),
      bot('A message right after a compaction.', { compacted: true }),
      bot('', { permissionRequest: { title: 'Run: rm -rf build', detail: 'rm -rf build', resolved: true } }),
      bot('', { permissionRequest: { title: 'Edit /etc/hosts', detail: '/etc/hosts', resolved: false } }),
      bot('I edited a file.', {
        durationSeconds: 130, filesExpanded: true,
        steps: [tool('s3', 'edit_file', 'Editing a file', edited, { icon: 'edit', paths: [edited] })],
      }),
    ];
  }

  function show() {
    if (typeof renderMessages !== 'function') return;
    messages = samples();
    isStreaming = false;
    document.title = `Loro · ${LoroI18n.t('Chat states')}`;
    renderMessages(false);
  }

  window.addEventListener('load', () => setTimeout(show, 1500));
})();
