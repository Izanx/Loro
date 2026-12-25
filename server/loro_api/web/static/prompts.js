/* LoroI18n.t('Saved prompts'): reusable user prompts shared across web and Android. */
window.LoroPrompts = (() => {
  let panel = null;
  let dialog = null;
  let items = [];
  let loading = false;

  const esc = (s) => (window.LoroSafe ? LoroSafe.esc(s) : String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]));
  const UI = () => LoroDialog.ui;
  const project = () => (typeof activeWorkdir === 'string' ? activeWorkdir : '');

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      ...opts,
      headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(payload.detail || `Error ${res.status}`);
    return payload;
  }

  function shell() {
    panel?.dialog.close();
    panel = LoroDialog.panel({
      title: LoroI18n.t('Saved prompts'),
      subtitle: LoroI18n.t('Save frequent instructions to view and attach to the chat with one tap'),
      icon: 'bookmarks',
      width: 680,
    });
    dialog = panel.dialog;
    dialog.addEventListener('close', () => { dialog = null; panel = null; }, { once: true });
    dialog.addEventListener('click', onClick);
  }

  function render() {
    if (!dialog) return;
    const ui = UI();
    const muted = 'font-body text-[13px] text-on-surface-variant';
    const badge = 'rounded-btn bg-surface-container-high px-2 py-0.5 font-label text-[11px] text-on-surface-variant';
    const header = `<div class="flex items-center justify-between gap-3 mb-3">
      <p class="${muted}">${items.length ? `${items.length} ${LoroI18n.t(items.length === 1 ? 'prompt available' : 'prompts available')}` : LoroI18n.t('You have no saved prompts yet.')}</p>
      <button type="button" data-action="new" class="${ui.primary}">${LoroI18n.t('New prompt')}</button>
    </div>`;
    if (loading) {
      panel.body.innerHTML = header + LoroLoading.block(LoroI18n.t('Loading prompts…'));
      return;
    }
    if (!items.length) {
      panel.body.innerHTML = header + `<div class="${ui.card} text-center py-8">
        <p class="${muted}">${LoroI18n.t('Create your first prompt so you do not repeat the same instructions.')}</p>
      </div>`;
      return;
    }
    const cards = items.map((p) => {
      const scopeTag = p.project
        ? `<span class="${badge}">${LoroI18n.t('Project')}</span>`
        : `<span class="${badge}">General</span>`;
      return `<article class="${ui.card} flex flex-col gap-2">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2 flex-wrap">
              <h3 class="font-title text-[14.5px] font-semibold text-on-surface truncate">${esc(p.title)}</h3>
              ${scopeTag}
            </div>
          </div>
          <div class="flex items-center gap-1.5 shrink-0">
            <button type="button" data-attach="${esc(p.id)}" class="${ui.primary}">${LoroI18n.t('Attach')}</button>
            <button type="button" data-edit="${esc(p.id)}" class="${ui.secondary}">${LoroI18n.t('Edit')}</button>
            <button type="button" data-del="${esc(p.id)}" class="${ui.danger}">${LoroI18n.t('Delete')}</button>
          </div>
        </div>
        <p class="font-body text-[13px] text-on-surface-variant whitespace-pre-wrap break-words line-clamp-4">${esc(p.content)}</p>
      </article>`;
    }).join('');
    panel.body.innerHTML = `${header}<div class="flex flex-col gap-2.5">${cards}</div>`;
  }

  async function load() {
    loading = true;
    render();
    try {
      const q = project() ? `?project=${encodeURIComponent(project())}` : '';
      const res = await api(`/prompts${q}`);
      items = Array.isArray(res.prompts) ? res.prompts : [];
    } finally {
      loading = false;
      render();
    }
  }

  async function attachToComposer(template) {
    const content = await LoroTemplates.fill(template);
    if (content === null) return;
    const input = document.getElementById('prompt-input');
    if (!input) return;
    const prev = (input.value || '').trim();
    const next = prev ? `${prev}\n\n${content}` : content;
    input.value = next;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.focus();
    dialog?.close();
  }

  async function openEditor(existing = null, prefillText = '') {
    const fields = await LoroDialog.form({
      title: existing ? LoroI18n.t('Edit prompt') : LoroI18n.t('New prompt'),
      fields: [
        { name: 'title', label: LoroI18n.t('Title'), value: existing?.title || '', placeholder: LoroI18n.t('E.g.: Review a PR or run the tests') },
        { name: 'content', label: LoroI18n.t('Prompt text'), type: 'textarea', value: existing?.content || prefillText, placeholder: LoroI18n.t('Write the whole instruction here…') },
        { name: 'projectOnly', label: LoroI18n.t('Only for this project'), type: 'checkbox', checked: Boolean(existing?.project) },
      ],
    });
    if (!fields) return;
    const content = String(fields.content || '').trim();
    if (!content) {
      await LoroDialog.alert({ title: LoroI18n.t('Text required'), message: LoroI18n.t('Write the prompt before saving it.') });
      return;
    }
    const proj = fields.projectOnly ? project() : '';
    try {
      if (existing) {
        await api(`/prompts/${encodeURIComponent(existing.id)}`, {
          method: 'PUT',
          body: JSON.stringify({ title: fields.title || '', content, project: proj }),
        });
      } else {
        await api('/prompts', {
          method: 'POST',
          body: JSON.stringify({ title: fields.title || '', content, project: proj }),
        });
      }
      await load();
    } catch (err) {
      await LoroDialog.alert({ title: LoroI18n.t('Could not save'), message: err.message });
    }
  }

  async function onClick(ev) {
    const btn = ev.target.closest('button');
    if (!btn) return;
    if (btn.dataset.action === 'new') {
      await openEditor();
      return;
    }
    const attachId = btn.dataset.attach;
    if (attachId) {
      const found = items.find((p) => p.id === attachId);
      if (found) attachToComposer(found.content);
      return;
    }
    const editId = btn.dataset.edit;
    if (editId) {
      const found = items.find((p) => p.id === editId);
      if (found) await openEditor(found);
      return;
    }
    const delId = btn.dataset.del;
    if (delId) {
      const found = items.find((p) => p.id === delId);
      const ok = await LoroDialog.confirm({
        title: LoroI18n.t('Delete prompt'),
        message: LoroI18n.t('Delete “{}”?').replace('{}', found?.title || LoroI18n.t('this prompt')),
        ok: LoroI18n.t('Delete'),
        danger: true,
      });
      if (!ok) return;
      try {
        await api(`/prompts/${encodeURIComponent(delId)}`, { method: 'DELETE' });
        await load();
      } catch (err) {
        await LoroDialog.alert({ title: LoroI18n.t('Could not delete'), message: err.message });
      }
    }
  }

  async function open() {
    shell();
    try {
      await load();
    } catch (err) {
      await LoroDialog.alert({ title: LoroI18n.t('Could not load'), message: err.message });
    }
  }

  async function saveText(text) {
    await openEditor(null, String(text || '').trim());
  }

  return { open, saveText };
})();
