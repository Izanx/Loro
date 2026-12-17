/* What Loro adds to the agent's turn, and how to trim it: this conversation (or the next new one) or the general default. */
window.LoroContext = (() => {
  async function api(path, opts = {}) {
    const res = await fetch(path, { ...opts, headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) } });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(payload.detail || `Error ${res.status}`);
    return payload;
  }

  const KNOWLEDGE = () => [['all', LoroI18n.t('Memories and skills')], ['memories', LoroI18n.t('Only memories')],
    ['titles', LoroI18n.t('Only titles')], ['none', LoroI18n.t('Nothing')]];
  const TOOLS = () => [['all', LoroI18n.t('All of them')], ['read', LoroI18n.t('Only the ones that read')], ['none', LoroI18n.t('None')]];

  function fields(current) {
    return [
      { name: 'knowledge', type: 'select', label: LoroI18n.t('Memory and skills in the context'), value: current.knowledge, options: KNOWLEDGE() },
      { name: 'tools', type: 'select', label: LoroI18n.t('Loro tools for the agent (MCP)'), value: current.tools, options: TOOLS() },
      { name: 'title', type: 'checkbox', label: LoroI18n.t('Ask the agent for a name when the conversation is new'), checked: current.title },
      { name: 'proposals', type: 'checkbox', label: LoroI18n.t('Let the agent propose memories and skills'), checked: current.proposals },
      { name: 'progress', type: 'checkbox', label: LoroI18n.t('Ask for a short progress line every few steps on long tasks'), checked: current.progress },
    ];
  }

  /** `general` edits the default for every conversation; otherwise this one (or the next new one when none is open). */
  async function edit({ general = false } = {}) {
    const conversationId = general ? '' : (typeof activeConversationId === 'string' ? activeConversationId : '');
    let state;
    try {
      state = await api(`/context-options${conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : ''}`);
    } catch (err) {
      window.LoroToast?.show({ message: err.message, icon: 'error' });
      return;
    }
    const current = general ? state.defaults : state.effective;
    const note = general
      ? LoroI18n.t('The default for every conversation that has no choice of its own.')
      : conversationId
        ? LoroI18n.t('Applies to this conversation from the next message. The agent already saw what it was sent before.')
        : LoroI18n.t('Applies to the next new conversation.');
    const values = await LoroDialog.form({
      title: general ? LoroI18n.t('What is sent by default') : LoroI18n.t('What is sent to the agent'),
      fields: [{ name: 'note', type: 'note', label: note }, ...fields(current)],
    });
    if (!values) return;
    const chosen = { knowledge: values.knowledge, tools: values.tools, title: values.title, proposals: values.proposals, progress: values.progress };
    const base = general ? { knowledge: 'all', tools: 'all', title: true, proposals: true, progress: true } : state.defaults;
    const same = Object.keys(chosen).every((key) => chosen[key] === base[key]);
    try {
      await api('/context-options', {
        method: 'PUT',
        body: JSON.stringify({ scope: general ? 'general' : conversationId ? 'conversation' : 'new', conversation_id: conversationId, options: same ? {} : chosen }),
      });
      window.LoroToast?.show({ message: LoroI18n.t('Saved'), icon: 'task_alt' });
    } catch (err) {
      window.LoroToast?.show({ message: err.message, icon: 'error' });
    }
  }

  return { edit };
})();
