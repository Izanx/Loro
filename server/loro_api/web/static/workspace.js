/* Remote workspace. The agent chat, explorer and editor use the same project paths. */
const LoroWorkspace = (() => {
  const panel = document.getElementById('rp-workspace-pane');
  const projects = new Map();
  let selectedProject = '';
  let requestSerial = 0;
  let searchTimer;
  let codeLoading;
  let diskTimer;

  // The editor is a large library: it is fetched when the first file is opened.
  function loadCode() {
    codeLoading ||= new Promise((resolve, reject) => {
      document.head.append(Object.assign(document.createElement('link'), { rel: 'stylesheet', href: '/static/vendor/editor/editor.css' }));
      const script = Object.assign(document.createElement('script'), { src: '/static/vendor/editor/codemirror.js', onload: resolve });
      script.onerror = () => { codeLoading = null; reject(new Error(LoroI18n.t('The editor could not be loaded.'))); };
      document.head.append(script);
    });
    return codeLoading;
  }

  function editorOptions() {
    try { return { wrap: false, fold: true, suggest: true, readOnly: false, vim: false, ...JSON.parse(localStorage.getItem('loro_editor') || '{}') }; }
    catch (_) { return { wrap: false, fold: true, suggest: true, readOnly: false, vim: false }; }
  }

  // Unsaved text survives leaving the page, except in files that usually hold secrets.
  const SENSITIVE = /(^|\/)(\.env[^/]*|\.(npmrc|netrc|pypirc|htpasswd)|id_(rsa|dsa|ecdsa|ed25519)|kubeconfig|[^/]*\.(pem|key|p12|pfx|p8|jks|keystore|tfvars)|[^/]*(credential|secret|token|service-account)[^/]*)$/i;
  const draftKey = (project, path) => `loro_draft:${project}:${path}`;

  function keepDraft(project, path, tab) {
    clearTimeout(tab.draftTimer);
    tab.draftTimer = setTimeout(() => {
      try {
        if (tab.text === tab.saved || SENSITIVE.test(path)) localStorage.removeItem(draftKey(project, path));
        else localStorage.setItem(draftKey(project, path), JSON.stringify({ text: tab.text, revision: tab.revision }));
      } catch (_) { /* A full storage only costs the draft. */ }
    }, 400);
  }

  function dropDraft(path, tab) {
    clearTimeout(tab?.draftTimer);
    localStorage.removeItem(draftKey(selectedProject, path));
    tab?.code?.destroy();
  }

  function markDirty(tab) {
    const saveBtn = panel.querySelector('[data-action="save"]');
    if (!saveBtn) return;
    const dirty = tab.text !== tab.saved;
    saveBtn.disabled = !dirty;
    saveBtn.style.opacity = dirty ? '' : '0.4';
    saveBtn.setAttribute('aria-pressed', String(dirty));
  }

  // Puts the tab's editor where the freshly drawn panel expects it: it is kept, so undo survives redraws.
  function mountEditor(path, tab) {
    const slot = panel.querySelector('[data-code-slot]');
    if (!slot) return;
    if (tab.host) {
      slot.replaceWith(tab.host);
      tab.code.scrollTo(tab.scroll || 0);
      return;
    }
    const project = selectedProject;
    loadCode().then(() => {
      if (tab.host || !slot.isConnected) return;
      tab.host = Object.assign(document.createElement('div'), { className: 'lo-code flex-1 min-h-0 overflow-hidden' });
      tab.host.dataset.noI18n = '';
      slot.replaceWith(tab.host);
      tab.code = LoroCode.create(tab.host, {
        doc: tab.text, name: path, options: editorOptions(), spanish: LoroI18n.t('Search') === 'Buscar',
        onChange: (text) => { tab.text = text; markDirty(tab); keepDraft(project, path, tab); },
        onSave: () => save(path).catch(error => showError(LoroDialog.readable(error.message))),
      });
      if (tab.pendingLine) tab.code.goToLine(tab.pendingLine);
      tab.pendingLine = 0;
    }).catch(error => showError(LoroDialog.readable(error.message)));
  }

  async function save(path) {
    const model = state();
    const tab = model.tabs.get(path);
    if (!tab || tab.text === tab.saved || tab.saving) return;
    const content = tab.text;
    tab.saving = true;
    try {
      const result = await (await write('text', { path, content, revision: tab.revision }, 'PUT')).json();
      tab.saved = content;
      tab.revision = result.revision;
      tab.changed = '';
    } finally { tab.saving = false; }
    keepDraft(selectedProject, path, tab);
    render();
    showError(LoroI18n.t('Saved.'));
  }

  // Notices that the open file changed on disk, typically because the agent edited it (COD-12).
  async function checkDisk() {
    const model = state();
    const path = model.active;
    const tab = model.tabs.get(path);
    if (!tab || tab.error || tab.saving || tab.changed === 'deleted' || !panel.offsetParent || document.hidden) return;
    const known = tab.revision;
    const project = selectedProject;
    try {
      const disk = await (await request(`/workspace/revision?${query({ path })}`)).json();
      if (project !== selectedProject || tab.saving || tab.revision !== known || state().tabs.get(path) !== tab) return;
      if (disk.missing) { tab.changed = 'deleted'; render(); return; }
      if (disk.revision === known || disk.revision === tab.diskRevision) return;
      if (tab.text === tab.saved) return reload(path);
      tab.diskRevision = disk.revision;
      tab.changed = 'modified';
      render();
    } catch (_) { /* Opening or saving already reports what is wrong with the file. */ }
  }

  async function reload(path) {
    const tab = state().tabs.get(path);
    const response = await (await request(`/workspace/text?${query({ path })}`)).json();
    Object.assign(tab, { saved: response.content, text: response.content, revision: response.revision, changed: '', diskRevision: '' });
    tab.code?.setText(response.content);
    keepDraft(selectedProject, path, tab);
    render();
    showError(LoroI18n.t('Updated from disk.'));
  }

  // The folders left open in the tree, per project (loro_files_expanded_<project>).
  const expandedKey = (project) => `files_expanded_${project}`;
  function readExpanded(project) {
    try { return JSON.parse(getUiPreference(expandedKey(project), '[]')).filter((path) => typeof path === 'string'); }
    catch (_) { return []; }
  }
  function saveExpanded(project, model) {
    setUiPreference(expandedKey(project), JSON.stringify([...model.expanded]));
  }

  function state() {
    if (!projects.has(selectedProject)) {
      const hidden = getUiPreference(`files_hidden_${selectedProject}`, 'false') === 'true';
      const folders = readExpanded(selectedProject);
      projects.set(selectedProject, {
        path: '', entries: [], picked: new Set(), tabs: new Map(), active: '', q: '', hidden, selecting: false, menu: '', directoryScroll: 0,
        sort: getUiPreference('files_sort', 'name'), expanded: new Set(folders), children: new Map(), restoring: folders.length > 0,
      });
    }
    return projects.get(selectedProject);
  }

  const query = (params = {}) => new URLSearchParams({ project: selectedProject, ...params });
  function button(label, action, attrs = '') {
    return `<button type="button" data-action="${action}" ${attrs} class="btn btn-ghost btn-sm">${esc(label)}</button>`;
  }

  function iconButton(icon, label, action, attrs = '') {
    return `<button type="button" class="btn btn-ghost btn-sm btn-square" data-action="${action}" ${attrs}
      aria-label="${esc(label)}" title="${esc(label)}"><span class="material-symbols-outlined" aria-hidden="true">${icon}</span></button>`;
  }

  async function request(url, options) {
    const response = await apiFetch(url, options);
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : `Error ${response.status}`);
    }
    return response;
  }

  async function write(endpoint, fields, method = 'POST') {
    return request(`/workspace/${endpoint}`, {
      method, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: selectedProject, ...fields }),
    });
  }

  function showError(message) {
    const el = panel.querySelector('[data-workspace-status]');
    if (el) el.textContent = message;
  }

  async function browse(path = state().path, append = false) {
    const model = state();
    const serial = ++requestSerial;
    if (path !== model.path) {
      model.path = path;
      model.q = '';
      model.picked.clear();
      model.menu = '';
      model.directoryScroll = 0;
      model.entries = [];
    }
    model.loading = true;
    if (!append) render();
    try {
      const params = query({ path, q: model.q, hidden: String(model.hidden), sort: model.sort, offset: append ? model.nextOffset : 0 });
      const result = await (await request(`/workspace/files?${params}`)).json();
      if (serial !== requestSerial) return;
      model.path = result.path;
      model.entries = append ? model.entries.concat(result.entries) : result.entries;
      model.nextOffset = result.next_offset;
      model.error = '';
    } catch (error) {
      if (serial !== requestSerial) return;
      model.error = LoroDialog.readable(error.message);
    } finally {
      if (serial === requestSerial) {
        model.loading = false;
        render();
      }
    }
  }

  // The whole of one folder, for a branch of the tree.
  async function listFolder(path) {
    const model = state();
    let entries = [];
    for (let offset = 0; offset !== null;) {
      const result = await (await request(`/workspace/files?${query({ path, hidden: String(model.hidden), sort: model.sort, offset, limit: 200 })}`)).json();
      entries = entries.concat(result.entries);
      offset = result.next_offset;
    }
    return entries;
  }

  async function toggleFolder(path) {
    const model = state();
    const project = selectedProject;
    if (model.expanded.delete(path)) {
      saveExpanded(project, model);
      return render();
    }
    model.expanded.add(path);
    saveExpanded(project, model);
    render();
    try { model.children.set(path, await listFolder(path)); }
    catch (error) { model.expanded.delete(path); saveExpanded(project, model); throw error; }
    render();
  }

  // Reads again every branch left open. A folder that no longer exists is dropped, and forgotten with it.
  async function readOpenFolders() {
    const model = state();
    const project = selectedProject;
    await Promise.all([...model.expanded].map(async path => {
      try { model.children.set(path, await listFolder(path)); }
      catch (_) { model.expanded.delete(path); model.children.delete(path); }
    }));
    saveExpanded(project, model);
  }

  // Reads again the folder on screen and every branch left open.
  async function refresh() {
    await readOpenFolders();
    await browse();
  }

  function findEntry(path) {
    const model = state();
    return model.entries.concat(...model.children.values()).find(entry => entry.path === path);
  }

  const ICONS = [
    [/\.(png|jpe?g|gif|webp|bmp|svg|ico)$/i, 'image', 'text-tertiary'],
    [/\.(md|markdown|txt|pdf|docx?)$/i, 'article', 'text-on-surface-variant'],
    [/\.(json|ya?ml|toml|xml|ini|properties|env|conf|lock|gradle|kts)$/i, 'data_object', 'text-warning'],
    [/\.(sh|bash|zsh|command)$/i, 'terminal', 'text-success'],
    [/\.(zip|tar|gz|7z|rar|jar|apk)$/i, 'folder_zip', 'text-on-surface-variant'],
    [/\.(mp3|wav|m4a|ogg|mp4|mov|webm)$/i, 'movie', 'text-tertiary'],
    [/\.(kt|java|py|js|ts|jsx|tsx|c|h|cpp|rs|go|rb|php|swift|dart|cs|html?|css|scss|sql|vue)$/i, 'code', 'text-primary'],
  ];
  const fileIcon = name => ICONS.find(([pattern]) => pattern.test(name))?.slice(1) || ['description', 'text-on-surface-variant'];

  function parent(path) {
    const index = path.lastIndexOf('/');
    return index < 0 ? '' : path.slice(0, index);
  }

  /** COD-04: names or text of the whole project, instead of this folder only. */
  async function searchProject() {
    const model = state();
    const serial = ++requestSerial;
    if (model.q.trim().length < 2) { model.found = null; render(); return; }
    try {
      const found = await (await request(`/workspace/search?${query({ q: model.q, text: String(model.scope === 'text') })}`)).json();
      if (serial !== requestSerial) return;
      model.found = found;
      model.error = '';
    } catch (error) {
      if (serial !== requestSerial) return;
      model.error = LoroDialog.readable(error.message);
    }
    render();
  }

  function foundRows(model) {
    if (!model.found) return `<p class="p-2 text-sm text-on-surface-variant">${LoroI18n.t('Write at least two letters.')}</p>`;
    const rows = model.found.matches.map(m => `<button type="button" data-action="found" data-path="${esc(m.path)}" data-line="${m.line}"
        class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap justify-start w-full">
        <span class="block truncate text-sm">${esc(m.path)}${m.line ? `:${m.line}` : ''}</span>
        ${m.text ? `<span class="block truncate font-code text-[11px] text-on-surface-variant">${esc(m.text)}</span>` : ''}
      </button>`).join('');
    const more = model.found.truncated ? `<p class="p-2 text-xs text-on-surface-variant">${LoroI18n.t('There are more: narrow the search.')}</p>` : '';
    return (rows || `<p class="p-2 text-sm text-on-surface-variant">${LoroI18n.t('Nothing found.')}</p>`) + more;
  }

  function render() {
    if (!selectedProject) {
      panel.innerHTML = '<p class="p-4 text-sm text-on-surface-variant">Select a project to open its files.</p>';
      return;
    }
    const model = state();
    const tab = model.tabs.get(model.active);
    const focusSearch = document.activeElement?.matches('[data-workspace-search]');
    const selection = focusSearch ? document.activeElement.selectionStart : null;
    const oldList = panel.querySelector('[data-file-list]');
    if (oldList && oldList.dataset.directory === model.path && oldList.getClientRects().length) {
      model.directoryScroll = oldList.scrollTop;
    }
    const oldRoute = panel.querySelector('[data-workspace-route]');
    const pathScroll = oldRoute?.dataset.directory === model.path ? oldRoute.scrollLeft : null;
    const editorScroll = panel.querySelector('[data-editor]')?.scrollTop ?? 0;
    const tabButtons = [...model.tabs.entries()].map(([path, item]) => {
      const current = path === model.active;
      return `<div class="inline-flex shrink-0 items-center rounded-btn border ${current ? 'bg-primary-container text-on-primary-container border-primary' : 'bg-surface-container border-outline-variant'}">
        <button type="button" data-action="tab" data-path="${esc(path)}" class="btn btn-ghost btn-sm">${esc(item.name + (item.text !== item.saved ? ' •' : ''))}</button>
        <button type="button" data-action="close-tab" data-path="${esc(path)}" aria-label="${esc(LoroI18n.t('Close {}').replace('{}', item.name))}" class="btn btn-ghost btn-sm btn-square inline-flex items-center justify-center mr-1">×</button>
      </div>`;
    }).join('');
    const crumbs = model.path.split('/').filter(Boolean);
    const breadcrumb = (name, path, icon, current) => `<button type="button" class="btn btn-ghost btn-sm" data-action="folder"
      data-path="${esc(path)}" title="${esc(name)}" ${current ? 'aria-current="location"' : ''}>
      <span class="material-symbols-outlined" aria-hidden="true">${icon}</span>
      <span class="lo-file-name max-w-[12rem]">${esc(name)}</span></button>`;
    const route = breadcrumb(LoroI18n.t('Project'), '', 'home', !crumbs.length) + crumbs.map((name, index) =>
      `<span class="material-symbols-outlined shrink-0 text-[15px]" aria-hidden="true">chevron_right</span>
      ${breadcrumb(name, crumbs.slice(0, index + 1).join('/'), 'folder', index === crumbs.length - 1)}`
    ).join('');
    const sizeText = (bytes) => (bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB` : bytes < 1073741824 ? `${(bytes / 1048576).toFixed(1)} MB` : `${(bytes / 1073741824).toFixed(1)} GB`);
    const dateText = (seconds) => {
      const date = new Date(seconds * 1000);
      const today = new Date();
      const sameDay = date.toDateString() === today.toDateString();
      const options = sameDay ? { hour: '2-digit', minute: '2-digit' } : date.getFullYear() === today.getFullYear() ? { day: 'numeric', month: 'short' } : { day: 'numeric', month: 'short', year: '2-digit' };
      return date.toLocaleString(LoroI18n.locale(), options);
    };
    /** Weight and last change of an entry, at the right of its name. */
    const entryMeta = (entry) => {
      const parts = [entry.directory || entry.size == null ? '' : sizeText(entry.size), entry.modified ? dateText(entry.modified) : ''].filter(Boolean);
      if (!parts.length) return '';
      const full = entry.modified ? new Date(entry.modified * 1000).toLocaleString(LoroI18n.locale()) : '';
      return `<span class="lo-file-meta" title="${esc(full)}">${parts.map((text) => `<span>${esc(text)}</span>`).join('')}</span>`;
    };

    const row = (entry, depth) => {
      const path = `data-path="${esc(entry.path)}"`;
      const active = Boolean(tab) && !entry.directory && entry.path === model.active;
      const expanded = model.menu === entry.path;
      const open = entry.directory && model.expanded.has(entry.path);
      const menu = entry.directory ? [['open', 'folder_open', LoroI18n.t('Open this folder')], ['zip', 'folder_zip', LoroI18n.t('Download ZIP')]]
        : [['download', 'download', LoroI18n.t('Download')], ['attach', 'attach_file', LoroI18n.t('Attach to chat')]];
      menu.push(['copy-path', 'content_copy', LoroI18n.t('Copy path')], ['copy-full', 'link', LoroI18n.t('Copy full path')],
        ['duplicate', 'file_copy', LoroI18n.t('Duplicate')], ['move', 'drive_file_move', LoroI18n.t('Move')],
        ['computer', 'computer', LoroI18n.t('Open on the computer')], ['rename', 'edit', LoroI18n.t('Rename')], ['delete', 'delete', LoroI18n.t('Delete')]);
      const [icon, colour] = entry.directory ? [open ? 'folder_open' : 'folder', 'text-primary'] : fileIcon(entry.name);
      return `<div class="lo-file-row${active ? ' lo-file-row--active' : ''}">
        <div class="flex items-center gap-2 min-w-0 px-1" style="padding-left:${depth * 14 + 4}px">
          ${model.selecting ? `<input type="checkbox" class="checkbox checkbox-sm m-2 shrink-0" data-pick="${esc(entry.path)}" aria-label="Seleccionar ${esc(entry.name)}" ${model.picked.has(entry.path) ? 'checked' : ''}>` : ''}
          <button type="button" data-action="${entry.directory ? 'toggle' : 'file'}" ${path} ${entry.directory ? `aria-expanded="${open}"` : ''} ${active ? 'aria-current="true"' : ''}
              class="btn btn-ghost btn-sm flex flex-1 items-center gap-2" title="${esc(entry.name)}">
            <span class="material-symbols-outlined text-[16px] w-4 shrink-0" aria-hidden="true">${entry.directory ? (open ? 'expand_more' : 'chevron_right') : ''}</span>
            <span class="material-symbols-outlined text-[18px] ${colour}" aria-hidden="true">${icon}</span>
            <span class="lo-file-name">${esc(entry.name)}</span>
            ${entry.git ? `<span class="shrink-0 text-[11px] font-semibold ${entry.git === 'new' ? 'text-success' : 'text-warning'}" title="${esc(LoroI18n.t(entry.git === 'new' ? 'New in Git' : 'Changed in Git'))}">${entry.git === 'new' ? 'N' : 'M'}</span>` : ''}
            ${entryMeta(entry)}
          </button>
          ${iconButton('more_vert', `Acciones de ${entry.name}`, 'actions', `${path} aria-expanded="${expanded}"`)}
        </div>
        ${expanded ? `<div class="m-2 flex flex-wrap gap-1 rounded-xl border border-outline-variant bg-surface-container/50 p-2">
          ${menu.map(([action, icon, label]) => `<button type="button" class="btn btn-ghost btn-sm${action === 'delete' ? ' text-error' : ''}"
            data-action="entry-${action}" ${path}><span class="material-symbols-outlined" aria-hidden="true">${icon}</span>${label}</button>`).join('')}
        </div>` : ''}
      </div>${open ? (model.children.get(entry.path) || []).map(child => row(child, depth + 1)).join('') : ''}`;
    };
    const rows = model.entries.map(entry => row(entry, 0)).join('');
    panel.innerHTML = `
      <div class="shrink-0 flex items-center gap-1.5 border-b border-outline-variant px-2 py-1.5 overflow-x-auto"><button type="button" data-action="explorer" class="btn btn-sm shrink-0 gap-1 ${!tab ? 'btn-secondary' : ''}">${LoroI18n.t('Files')}</button>${tabButtons}</div>
      <p data-workspace-status role="status" class="px-3 text-xs text-on-surface-variant empty:hidden">${esc(model.error || '')}</p>
      <div class="lo-ws-layout" data-has-tab="${tab ? 'true' : 'false'}">
        <div class="lo-ws-tree">
        <nav data-workspace-route data-directory="${esc(model.path)}" class="shrink-0 flex items-center gap-1 overflow-x-auto px-3 py-2 whitespace-nowrap text-on-surface-variant" aria-label="Project path">${route}</nav>
        <div class="flex items-center gap-1.5 px-3 pb-2 overflow-x-auto shrink-0" aria-label="Folder actions" role="group">
          ${iconButton('check_box', model.selecting ? LoroI18n.t('Leave selection') : LoroI18n.t('Select files'), 'selection', `aria-pressed="${model.selecting}"`)}
          ${iconButton('note_add', LoroI18n.t('New file'), 'new-file')}
          ${iconButton('create_new_folder', LoroI18n.t('New folder'), 'new-folder')}
          ${iconButton('upload', LoroI18n.t('Upload files'), 'upload')}
          ${iconButton('drive_folder_upload', LoroI18n.t('Upload a folder'), 'upload-folder')}
          ${iconButton('refresh', LoroI18n.t('Refresh'), 'refresh')}
          ${iconButton(model.hidden ? 'visibility' : 'visibility_off', model.hidden ? LoroI18n.t('Hide hidden files') : LoroI18n.t('Show hidden files'), 'hidden', `aria-pressed="${model.hidden}"`)}
          <input type="file" data-workspace-upload multiple hidden>
          <input type="file" data-workspace-upload-folder webkitdirectory hidden>
          <select data-workspace-sort aria-label="${esc(LoroI18n.t('Order'))}" class="select select-bordered select-sm ml-auto shrink-0 pl-3 pr-8 text-xs">
            ${[['name', 'By name'], ['date', 'By date'], ['size', 'By size']].map(([value, label]) => `<option value="${value}" ${model.sort === value ? 'selected' : ''}>${esc(LoroI18n.t(label))}</option>`).join('')}
          </select>
        </div>
        <div class="shrink-0 px-3 pb-2">
          <input data-workspace-search aria-label="Search" placeholder="Search…" value="${esc(model.q)}" class="input input-bordered input-sm w-full text-sm">
          <div class="mt-1.5 flex gap-1" role="group" aria-label="${esc(LoroI18n.t('Where to search'))}">
            ${[['folder', LoroI18n.t('This folder')], ['names', LoroI18n.t('Names in the project')], ['text', LoroI18n.t('Text in the project')]].map(([scope, label]) =>
              `<button type="button" data-action="scope" data-scope="${scope}" aria-pressed="${(model.scope || 'folder') === scope}" class="btn btn-sm ${(model.scope || 'folder') === scope ? 'btn-secondary' : ''}">${esc(label)}</button>`).join('')}
          </div>
        </div>
        <div data-file-list data-directory="${esc(model.path)}" aria-busy="${Boolean(model.loading)}" class="flex-1 min-h-0 overflow-y-auto mx-3 mb-2 px-2 rounded-xl border border-outline-variant">
          ${(model.scope || 'folder') !== 'folder' ? foundRows(model) : `
          ${model.path ? button(LoroI18n.t('↑ Parent folder'), 'folder', `data-path="${esc(parent(model.path))}"`) : ''}
          ${rows || `<p class="p-2 text-sm text-on-surface-variant">${model.loading ? LoroI18n.t('Loading files…') : LoroI18n.t('No files to show.')}</p>`}
          ${model.nextOffset != null ? button(LoroI18n.t('Load more'), 'more') : ''}`}
        </div>
        ${model.picked.size ? `<div class="shrink-0 border-t border-outline-variant px-3 py-1 flex flex-wrap items-center justify-between gap-1"><span class="text-xs">${model.picked.size} seleccionados</span>${button(LoroI18n.t('Download ZIP'), 'archive')}${button('Limpiar', 'clear-selection')}</div>` : ''}
        </div>
        ${tab ? `<div class="lo-ws-editor">${editor(tab)}</div>` : ''}
      </div>`;
    const layout = panel.querySelector('.lo-ws-layout');
    if (tab) LoroSplit.attach(layout, { name: 'files', label: LoroI18n.t('Width of the file tree'), min: 200, minRest: 320 });
    const list = panel.querySelector('[data-file-list]');
    if (list) list.scrollTop = model.directoryScroll;
    if (list && model.revealing) {
      // Only right after revealing: later renders keep where the list was scrolled to.
      list.querySelector('.lo-file-row--active')?.scrollIntoView({ block: 'nearest' });
      model.revealing = '';
    }
    const nav = panel.querySelector('[data-workspace-route]');
    if (nav) nav.scrollLeft = pathScroll ?? nav.scrollWidth;
    if (tab && !tab.error && !tab.preview) mountEditor(model.active, tab);
    const markdown = panel.querySelector('[data-markdown]');
    if (markdown) renderMermaidBlocks(markdown);
    if (focusSearch) {
      const search = panel.querySelector('[data-workspace-search]');
      search?.focus();
      if (selection !== null) search?.setSelectionRange(selection, selection);
    }
  }

  const PREVIEWABLE = /\.(html?|svg|md|markdown)$/i;

  function editor(tab) {
    if (tab.error) return `<p class="p-3 text-sm text-on-surface-variant">${esc(tab.error)}</p><div class="flex items-center gap-1.5 p-2">${iconButton('download', LoroI18n.t('Download'), 'download')}${iconButton('attach_file', LoroI18n.t('Attach to chat'), 'attach')}</div>`;
    const dirty = tab.text !== tab.saved;
    const path = state().active;
    const banner = tab.changed ? `<div role="alert" class="flex flex-wrap items-center gap-2 px-3 py-2 bg-warning-container text-xs">
        <span class="flex-1">${esc(LoroI18n.t(tab.changed === 'deleted' ? 'This file was deleted on disk.' : 'This file changed on disk while you were editing it.'))}</span>
        ${tab.changed === 'deleted' ? '' : `${button(LoroI18n.t('Reload'), 'reload')}${button(LoroI18n.t('Keep mine'), 'keep')}`}
      </div>` : '';
    // No scripts run in the preview: the sandbox is empty and an SVG shown as an image cannot run any.
    const preview = !tab.preview ? '' : /\.(md|markdown)$/i.test(path)
      ? `<div data-markdown data-no-i18n class="flex-1 min-h-0 overflow-auto p-4 font-body text-[14px] leading-relaxed space-y-2">${formatSimpleMd(tab.text)}</div>`
      : /\.svg$/i.test(path)
      ? `<div class="flex-1 min-h-0 overflow-auto bg-white p-3"><img class="max-w-full mx-auto" alt="${esc(tab.name)}" src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(tab.text)}"></div>`
      : `<iframe class="flex-1 min-h-0 w-full border-0 bg-white" sandbox="" title="${esc(tab.name)}" srcdoc="${esc(tab.text)}"></iframe>`;
    return `<div class="flex items-center justify-end gap-1.5 px-3 py-1.5 border-b border-outline-variant overflow-x-auto">
      ${iconButton('save', LoroI18n.t('Save'), 'save', dirty ? 'aria-pressed="true"' : 'disabled style="opacity:0.4"')}
      ${iconButton('undo', LoroI18n.t('Undo'), 'undo')}
      ${iconButton('redo', LoroI18n.t('Redo'), 'redo')}
      ${iconButton('search', LoroI18n.t('Search and replace'), 'find')}
      ${iconButton('pin', LoroI18n.t('Go to line'), 'line')}
      ${PREVIEWABLE.test(path) ? iconButton('preview', LoroI18n.t('Preview'), 'preview', `aria-pressed="${Boolean(tab.preview)}"`) : ''}
      ${iconButton('tune', LoroI18n.t('Editor options'), 'options')}
      ${iconButton('computer', LoroI18n.t('Open on the computer'), 'computer')}
      ${iconButton('download', LoroI18n.t('Download'), 'download')}
      ${iconButton('attach_file', LoroI18n.t('Attach to chat'), 'attach')}
    </div>${banner}${preview || '<div data-code-slot class="flex-1 min-h-0"></div>'}`;
  }

  async function openFile(path, line) {
    if (isImagePath(path)) return openServerImage(`${selectedProject.replace(/\/$/, '')}/${path}`);
    const model = state();
    const project = selectedProject;
    if (!model.tabs.has(path)) {
      const name = path.split('/').pop();
      try {
        const response = await (await request(`/workspace/text?${query({ path })}`)).json();
        const tab = { name, text: response.content, saved: response.content, revision: response.revision };
        let draft = null;
        try { draft = JSON.parse(localStorage.getItem(draftKey(project, path)) || 'null'); } catch (_) {}
        if (draft && draft.text !== response.content) Object.assign(tab, { text: draft.text, revision: draft.revision, recovered: true });
        model.tabs.set(path, tab);
      } catch (error) {
        model.tabs.set(path, { name, error: LoroDialog.readable(error.message) });
      }
    }
    if (project !== selectedProject) return;
    model.active = path;
    const tab = model.tabs.get(path);
    if (line > 0) {
      tab.preview = false;
      if (tab.code) setTimeout(() => tab.code.goToLine(line), 0);
      else tab.pendingLine = line;
    }
    render();
    if (tab.recovered) { tab.recovered = false; showError(LoroI18n.t('Your unsaved changes were recovered.')); }
    await reveal(path);
  }

  /**
   * The open file in the tree beside it: every folder on its way is opened (from the folder on screen, or from the
   * project when the file is outside it), its row is marked and scrolled into sight.
   */
  async function reveal(path) {
    const model = state();
    const project = selectedProject;
    if (!path || (model.scope || 'folder') !== 'folder') return;
    if (model.path && !path.startsWith(`${model.path}/`)) await browse('');
    if (project !== selectedProject || model.active !== path) return;
    const parts = path.split('/').slice(0, -1);
    const base = model.path ? model.path.split('/').length : 0;
    try {
      for (let index = base; index < parts.length; index++) {
        const folder = parts.slice(0, index + 1).join('/');
        model.expanded.add(folder);
        if (!model.children.has(folder)) model.children.set(folder, await listFolder(folder));
      }
    } catch (_) { /* a folder that cannot be read leaves the tree as it is */ }
    saveExpanded(project, model);
    if (project !== selectedProject || model.active !== path) return;
    model.revealing = path;
    render();
  }

  function snapshot() {
    const model = state();
    const tab = model.tabs.get(model.active);
    if (tab?.code && tab.host?.isConnected) tab.scroll = tab.code.scroll();
  }

  function download(path) {
    const link = document.createElement('a');
    link.href = `/workspace/download?${query({ path })}`;
    link.download = path.split('/').pop();
    link.click();
  }

  function attach(result) {
    pendingAttachments.push({
      id: result.id, filename: result.filename, is_image: result.is_image,
      url: result.url, previewUrl: result.is_image ? result.url : '',
    });
    renderAttachments();
    showError(LoroI18n.t('File added to the draft.'));
  }

  async function fileAction(path, choice) {
    const entry = findEntry(path);
    if (!entry) return;
    if (choice === 'open') await browse(path);
    if (choice === 'copy-path' || choice === 'copy-full') {
      try {
        await navigator.clipboard.writeText(choice === 'copy-path' ? path : `${selectedProject.replace(/\/$/, '')}/${path}`);
      } catch (_) {}  // no clipboard outside https or localhost
      showError(LoroI18n.t('Path copied.'));
    }
    if (choice === 'duplicate') {
      await write('duplicate', { path });
      await refresh();
    }
    if (choice === 'move') {
      const target = await LoroDialog.ask({ title: LoroI18n.t('Move'), label: LoroI18n.t('Folder inside the project (empty for its root)'), value: parent(path), ok: LoroI18n.t('Move'), allowEmpty: true });
      if (target === null || target === undefined) return;
      const destination = [target.replace(/^\/+|\/+$/g, ''), entry.name].filter(Boolean).join('/');
      if (destination === path) return;
      await write('move', { path, destination });
      dropDraft(path, state().tabs.get(path));
      state().tabs.delete(path);
      await refresh();
    }
    if (choice === 'computer') await openOnComputer(path, entry.directory);
    if (choice === 'zip') await archive([path]);
    if (choice === 'download') download(path);
    if (choice === 'attach') attach(await (await write('attach', { path })).json());
    if (choice === 'rename') {
      const name = await LoroDialog.ask({ title: LoroI18n.t('Rename'), label: LoroI18n.t('New name'), value: entry.name, ok: LoroI18n.t('Rename') });
      if (!name || name === entry.name || /[\\/]/.test(name)) return;
      await write('move', { path, destination: [parent(path), name].filter(Boolean).join('/') });
      dropDraft(path, state().tabs.get(path));
      state().tabs.delete(path);
      await refresh();
    }
    if (choice === 'delete' && await LoroDialog.confirm({
      title: LoroI18n.t(`Delete ${entry.name}?`), message: LoroI18n.t('It goes to the Trash of the computer.'), ok: LoroI18n.t('Delete'), danger: true,
    })) {
      await write('delete', { path });
      dropDraft(path, state().tabs.get(path));
      state().tabs.delete(path);
      state().expanded.delete(path);
      state().children.delete(path);
      await refresh();
    }
  }

  // `items`: [{ file, folder }]. Names already taken are asked about once, for all of them.
  async function upload(items, parents = false) {
    const send = async ({ file, folder }, conflict) => {
      const data = new FormData();
      data.append('files', file);
      const response = await apiFetch(`/workspace/upload?${query({ path: folder, conflict, parents: String(parents) })}`, { method: 'POST', body: data });
      if (response.status === 409) return false;
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || `Error ${response.status}`);
      return true;
    };
    const taken = [];
    try {
      for (const [index, item] of items.entries()) {
        if (items.length > 1) showError(`${LoroI18n.t('Uploading…')} ${index + 1}/${items.length}`);
        if (!await send(item, 'fail')) taken.push(item);
      }
      if (taken.length) {
        const choice = await LoroDialog.choose({
          title: LoroI18n.t('Some names already exist'),
          message: taken.slice(0, 8).map(({ file }) => file.name).join(', ') + (taken.length > 8 ? '…' : ''),
          options: [{ value: 'replace', label: LoroI18n.t('Replace') }, { value: 'rename', label: LoroI18n.t('Keep both'), primary: true }],
        });
        if (choice) for (const item of taken) await send(item, choice);
      }
    } finally { await refresh(); }
  }

  const into = (folder, relative) => [folder, relative.split('/').slice(0, -1).join('/')].filter(Boolean).join('/');

  async function uploadFolder(files) {
    if (!files.length || !await LoroDialog.confirm({ title: LoroI18n.t('Upload a folder'), message: `${files.length} ${LoroI18n.t('files')}`, ok: LoroI18n.t('Upload') })) return;
    await upload(files.map(({ file, relative }) => ({ file, folder: into(state().path, relative) })), true);
  }

  // What was dropped, walking the folders.
  async function dropped(entry, prefix = '') {
    if (entry.isFile) {
      const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
      return [{ file, relative: prefix + entry.name }];
    }
    const reader = entry.createReader();
    let found = [];
    for (;;) {
      const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
      if (!batch.length) return found;
      for (const child of batch) found = found.concat(await dropped(child, `${prefix}${entry.name}/`));
    }
  }

  panel.addEventListener('dragover', event => {
    if (selectedProject && !state().active && event.dataTransfer?.types.includes('Files')) event.preventDefault();
  });
  panel.addEventListener('drop', async event => {
    if (!selectedProject || state().active || !event.dataTransfer?.files.length) return;
    event.preventDefault();
    event.stopPropagation();
    const entries = [...event.dataTransfer.items].map(item => item.webkitGetAsEntry?.()).filter(Boolean);
    const plain = [...event.dataTransfer.files];
    try {
      if (!entries.some(entry => entry.isDirectory)) return await upload(plain.map(file => ({ file, folder: state().path })));
      let found = [];
      for (const entry of entries) found = found.concat(await dropped(entry));
      await uploadFolder(found);
    } catch (error) { showError(LoroDialog.readable(error.message)); }
  });

  async function openOnComputer(path, folder = false) {
    const how = folder ? 'reveal' : await LoroDialog.choose({
      title: LoroI18n.t('Open on the computer'),
      options: [{ value: 'reveal', label: LoroI18n.t('Show in its folder') }, { value: 'edit', label: LoroI18n.t('Open as text'), primary: true }],
    });
    if (!how) return;
    await write('open', { path, how });
    showError(LoroI18n.t('Opened on the computer.'));
  }

  async function archive(paths) {
    const blob = await (await write('archive', { paths })).blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = LoroI18n.t('loro-files.zip');
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
  }

  panel.addEventListener('input', event => {
    if (!event.target.matches('[data-workspace-search]')) return;
    state().q = event.target.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => ((state().scope || 'folder') === 'folder' ? browse() : searchProject()), 300);
  });

  panel.addEventListener('change', async event => {
    if (event.target.matches('[data-pick]')) {
      const path = event.target.dataset.pick;
      if (event.target.checked) state().picked.add(path);
      else state().picked.delete(path);
      render();
    }
    try {
      if (event.target.matches('[data-workspace-upload]') && event.target.files.length) {
        await upload([...event.target.files].map(file => ({ file, folder: state().path })));
      }
      if (event.target.matches('[data-workspace-upload-folder]')) {
        await uploadFolder([...event.target.files].map(file => ({ file, relative: file.webkitRelativePath || file.name })));
      }
      if (event.target.matches('[data-workspace-sort]')) {
        state().sort = event.target.value;
        setUiPreference('files_sort', state().sort);
        await refresh();
      }
    } catch (error) { showError(LoroDialog.readable(error.message)); }
  });

  // Right click on a file or folder: the same actions as the three dots, in a floating menu (ESC-18).
  panel.addEventListener('contextmenu', event => {
    const target = event.target.closest('.lo-file-row [data-action="file"], .lo-file-row [data-action="toggle"]');
    if (!target || !window.LoroMenu) return;
    event.preventDefault();
    const path = target.dataset.path;
    const directory = target.dataset.action === 'toggle';
    const run = action => () => { snapshot(); fileAction(path, action).catch(() => {}); };
    LoroMenu.open({
      point: { x: event.clientX, y: event.clientY },
      items: [
        directory ? { icon: 'folder_open', label: LoroI18n.t('Open this folder'), run: run('open') } : { icon: 'download', label: LoroI18n.t('Download'), run: run('download') },
        directory ? { icon: 'folder_zip', label: LoroI18n.t('Download ZIP'), run: run('zip') } : { icon: 'attach_file', label: LoroI18n.t('Attach to chat'), run: run('attach') },
        { icon: 'content_copy', label: LoroI18n.t('Copy path'), run: run('copy-path'), divider: true },
        { icon: 'link', label: LoroI18n.t('Copy full path'), run: run('copy-full') },
        { icon: 'file_copy', label: LoroI18n.t('Duplicate'), run: run('duplicate') },
        { icon: 'drive_file_move', label: LoroI18n.t('Move'), run: run('move') },
        { icon: 'edit', label: LoroI18n.t('Rename'), run: run('rename') },
        { icon: 'delete', label: LoroI18n.t('Delete'), run: run('delete'), danger: true },
      ],
    });
  });

  panel.addEventListener('click', async event => {
    const action = event.target.closest('[data-action]');
    if (!action) return;
    const model = state();
    const path = action.dataset.path ?? model.active;
    snapshot();
    try {
      if (action.dataset.action.startsWith('entry-')) {
        model.menu = '';
        render();
        await fileAction(path, action.dataset.action.slice(6));
        return;
      }
      switch (action.dataset.action) {
        case 'explorer': model.active = ''; render(); break;
        case 'more': await browse(model.path, true); break;
        case 'folder': await browse(path); break;
        case 'toggle': await toggleFolder(path); break;
        case 'refresh': await refresh(); break;
        case 'upload-folder': panel.querySelector('[data-workspace-upload-folder]')?.click(); break;
        case 'file': await openFile(path); break;
        case 'found': await openFile(path, Number(action.dataset.line) || undefined); break;
        case 'scope': {
          const model = state();
          model.scope = action.dataset.scope;
          model.found = null;
          if (model.scope === 'folder') await browse(model.path); else await searchProject();
          break;
        }
        case 'tab': model.active = path; render(); await reveal(path); break;
        case 'close-tab': {
          const tab = model.tabs.get(path);
          if (tab.text !== tab.saved && !(await LoroDialog.confirm({ title: LoroI18n.t('Close without saving?'), message: LoroI18n.t('You will lose the changes to this file.'), ok: LoroI18n.t('Close'), danger: true }))) return;
          dropDraft(path, tab);
          model.tabs.delete(path);
          if (model.active === path) model.active = '';
          render();
          break;
        }
        case 'save': await save(path); break;
        case 'undo': model.tabs.get(path).code?.undo(); break;
        case 'redo': model.tabs.get(path).code?.redo(); break;
        case 'find': model.tabs.get(path).code?.search(); break;
        case 'line': model.tabs.get(path).code?.askLine(); break;
        case 'preview': model.tabs.get(path).preview = !model.tabs.get(path).preview; render(); break;
        case 'options': {
          const current = editorOptions();
          const values = await LoroDialog.form({
            title: LoroI18n.t('Editor options'),
            fields: [['wrap', 'Wrap long lines'], ['fold', 'Fold code blocks'], ['suggest', 'Suggestions while typing'], ['readOnly', 'Read only'], ['vim', 'Vim mode']]
              .map(([name, label]) => ({ name, type: 'checkbox', label: LoroI18n.t(label), checked: current[name] })),
          });
          if (!values) return;
          localStorage.setItem('loro_editor', JSON.stringify({ ...current, ...values }));
          for (const tab of model.tabs.values()) tab.code?.configure(values);
          break;
        }
        case 'computer': await openOnComputer(path); break;
        case 'reload': await reload(path); break;
        case 'keep': {
          const tab = model.tabs.get(path);
          tab.revision = tab.diskRevision;
          tab.changed = '';
          keepDraft(selectedProject, path, tab);
          render();
          break;
        }
        case 'new-file':
        case 'new-folder': {
          const directory = action.dataset.action === 'new-folder';
          const title = directory ? LoroI18n.t('New folder') : LoroI18n.t('New file');
          const name = await LoroDialog.ask({ title, label: LoroI18n.t('Name'), ok: LoroI18n.t('Create') });
          if (!name || /[\\/]/.test(name)) return;
          await write('create', { path: [model.path, name].filter(Boolean).join('/'), directory });
          await browse();
          break;
        }
        case 'download': download(path); break;
        case 'attach': attach(await (await write('attach', { path })).json()); break;
        case 'actions':
          model.menu = model.menu === path ? '' : path;
          render();
          [...panel.querySelectorAll('[data-action="actions"]')].find(item => item.dataset.path === path)?.focus();
          break;
        case 'selection':
          model.selecting = !model.selecting;
          if (!model.selecting) model.picked.clear();
          render();
          panel.querySelector('[data-action="selection"]')?.focus();
          break;
        case 'upload': panel.querySelector('[data-workspace-upload]')?.click(); break;
        case 'archive': await archive([...model.picked]); break;
        case 'clear-selection': model.picked.clear(); render(); break;
        case 'hidden':
          model.hidden = !model.hidden;
          setUiPreference(`files_hidden_${selectedProject}`, model.hidden);
          await browse();
          break;
      }
    } catch (error) { showError(LoroDialog.readable(error.message)); }
  });

  function open() {
    snapshot();
    const changed = selectedProject !== activeWorkdir;
    selectedProject = activeWorkdir;
    if (changed) requestSerial++;
    render();
    if (selectedProject && (changed || !state().entries.length) && !state().active) browse();
    // The folders left open last time come back once per project and page load; the ones gone are dropped.
    if (selectedProject && state().restoring) {
      state().restoring = false;
      readOpenFolders().then(render);
    }
    diskTimer ||= setInterval(checkDisk, 3000);
  }

  function openReference(reference) {
    if (!activeWorkdir) return;
    const match = reference.match(/(:|#L)(\d+)$/);
    const raw = match ? reference.slice(0, match.index) : reference;
    const prefix = activeWorkdir.replace(/\/$/, '') + '/';
    const path = raw.startsWith(prefix) ? raw.slice(prefix.length) : raw;
    if (path.startsWith('/') || path.split('/').includes('..')) return;
    toggleRightPanel(true, 'workspace');
    openFile(path, match ? Number(match[2]) : null);
  }

  return { open, openReference };
})();
