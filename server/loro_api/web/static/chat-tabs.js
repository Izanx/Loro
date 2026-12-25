// Conversation tabs under the header (ESC-20): the chats you have open in this project, one click apart.
// A tab only remembers which conversation it is; the page still shows one conversation at a time.
window.LoroTabs = (() => {
  const MAX_TABS = 12;
  let bar = null;
  let signature = '';
  let host = null; // what the page gives: { active(), workdir(), engine(), title(id), state(id), open(id, engine), engineMark(id), engineName(id) }
  let closing = false;

  // One list per project, whether its path came with a trailing slash or not (they used to be two lists).
  const project = () => String(host.workdir() || '').replace(/[\\/]+$/, '');
  const key = () => `loro_open_tabs@${project()}`;
  const read = (name) => { try { return JSON.parse(localStorage.getItem(name) || '[]') || []; } catch (_) { return []; } };
  function load() {
    const tabs = read(key());
    if (tabs.length || !project()) return tabs;
    const legacy = read(`${key()}/`);
    if (legacy.length) {
      save(legacy);
      try { localStorage.removeItem(`${key()}/`); } catch (_) { /* private mode */ }
    }
    return legacy;
  }
  const save = (tabs) => { try { localStorage.setItem(key(), JSON.stringify(tabs)); } catch (_) { /* private mode */ } };
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  async function close(id) {
    if (closing) return;
    const tabs = load();
    const index = tabs.findIndex((tab) => tab.id === id);
    if (index < 0) return;
    tabs.splice(index, 1);
    save(tabs);
    // While the next tab loads (including an engine switch), sync() must not re-add the closed tab.
    if (host.active() === id && tabs.length) {
      const next = tabs[Math.min(index, tabs.length - 1)];
      closing = true;
      try {
        await host.open(next.id, next.engine);
      } finally {
        closing = false;
      }
    }
    sync(true);
  }

  function closeOthers(id) {
    save(load().filter((tab) => tab.id === id));
    sync(true);
  }

  /** Move to the next (+1) or previous (-1) open conversation. */
  function step(direction) {
    const tabs = load();
    if (tabs.length < 2) return false;
    const index = tabs.findIndex((tab) => tab.id === host.active());
    const next = tabs[(index + direction + tabs.length) % tabs.length];
    host.open(next.id, next.engine);
    return true;
  }

  /** The tabs with `id` moved before `beforeId` (or to the end when it is empty); anything unknown leaves them as they are. */
  function reorder(tabs, id, beforeId) {
    const from = tabs.findIndex((tab) => tab.id === id);
    if (from < 0 || id === beforeId) return tabs;
    const rest = tabs.filter((tab) => tab.id !== id);
    const at = beforeId ? rest.findIndex((tab) => tab.id === beforeId) : rest.length;
    if (at < 0) return tabs;
    rest.splice(at, 0, tabs[from]);
    return rest;
  }

  /** Move a tab one place left (-1) or right (+1); the keyboard way of dragging. */
  function nudge(id, direction) {
    const tabs = load();
    const index = tabs.findIndex((tab) => tab.id === id);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= tabs.length) return;
    const moved = tabs.slice();
    [moved[index], moved[target]] = [moved[target], moved[index]];
    save(moved);
    sync(true);
    bar.querySelector(`[data-tab-id="${CSS.escape(id)}"] [data-open]`)?.focus();
  }

  function menu(event, id) {
    event.preventDefault();
    LoroMenu.open({
      point: { x: event.clientX, y: event.clientY },
      items: [
        { icon: 'close', label: LoroI18n.t('Close tab'), run: () => close(id) },
        load().length > 1 && { icon: 'tab_close', label: LoroI18n.t('Close the other tabs'), run: () => closeOthers(id) },
        window.LoroChatSplit?.available() && id !== host.active() && { icon: 'vertical_split', label: LoroI18n.t('Open in a second column'), run: () => window.LoroChatSplit.openIn({ id, engine: load().find((tab) => tab.id === id)?.engine }), divider: true },
      ],
    });
  }

  // A tab of another engine says so: opening it switches engine.
  const otherEngine = (tab) => Boolean(tab.engine && host.engine() && tab.engine !== host.engine());
  const tabTitle = (tab) => {
    const title = tab.title || LoroI18n.t('New conversation');
    return otherEngine(tab) ? `${title} · ${host.engineName ? host.engineName(tab.engine) : tab.engine}` : title;
  };

  function sync(force = false) {
    if (!host || !bar || closing) return;
    const active = host.active();
    let tabs = load();
    // The conversation on screen is always one of the tabs; the engine it belongs to travels with it, and is never
    // changed afterwards: «correcting» it from the engine on screen tied conversations to the wrong engine.
    // While an engine switch is under way the engine and the conversation on screen may not match yet: wait.
    const switching = host.switching ? host.switching() : false;
    if (active && !switching && !tabs.some((tab) => tab.id === active)) {
      tabs.push({ id: active, engine: host.engine() });
      if (tabs.length > MAX_TABS) tabs = tabs.slice(tabs.length - MAX_TABS);
      save(tabs);
    }
    const shown = tabs.map((tab) => ({ ...tab, title: host.title(tab.id) || tab.title || '', state: host.state(tab.id) }));
    const next = JSON.stringify([active, host.engine(), shown]);
    if (!force && next === signature) return;
    signature = next;
    // Titles travel with the tab, so a conversation of another engine keeps its name while that list is not loaded.
    save(shown.map(({ id, engine, title }) => ({ id, engine, title })));
    bar.classList.toggle('hidden', shown.length < 2);
    bar.innerHTML = shown.map((tab) => `<div role="tab" draggable="true" data-tab-id="${esc(tab.id)}" aria-selected="${tab.id === active}" class="tab h-auto min-h-8 min-w-28 max-w-52 flex-nowrap gap-1 px-1${tab.id === active ? ' tab-active' : ''}">
        <button type="button" data-open class="flex min-w-0 flex-1 items-center gap-1.5 px-2 text-left" title="${esc(tabTitle(tab))}">${tab.state ? host.mark(tab.state) : ''}${otherEngine(tab) ? `<span data-tab-engine="${esc(tab.engine)}" class="inline-flex shrink-0 opacity-80 [&>svg]:h-3.5 [&>svg]:w-3.5">${host.engineMark ? host.engineMark(tab.engine) : ''}</span>` : ''}<span class="truncate">${esc(tab.title || LoroI18n.t('New conversation'))}</span></button>
        <button type="button" data-close class="btn btn-ghost btn-xs btn-square shrink-0" aria-label="${esc(LoroI18n.t('Close tab'))}"><span class="material-symbols-outlined" aria-hidden="true">close</span></button>
      </div>`).join('');
  }

  function init(config) {
    host = config;
    bar = document.getElementById('chat-tabs');
    bar.addEventListener('click', (event) => {
      const tab = event.target.closest('[data-tab-id]');
      if (!tab) return;
      const id = tab.dataset.tabId;
      if (event.target.closest('[data-close]')) close(id);
      else if (id !== host.active()) host.open(id, load().find((item) => item.id === id)?.engine);
    });
    // Drag a tab to a new place; the order is remembered with the open tabs of the project.
    let dragged = null;
    bar.addEventListener('dragstart', (event) => {
      const tab = event.target.closest?.('[data-tab-id]');
      if (!tab) return;
      dragged = tab.dataset.tabId;
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', dragged);
    });
    bar.addEventListener('dragover', (event) => {
      if (dragged && event.target.closest('[data-tab-id]')) event.preventDefault();
    });
    bar.addEventListener('drop', (event) => {
      const over = event.target.closest('[data-tab-id]');
      if (!dragged || !over) return;
      event.preventDefault();
      const rect = over.getBoundingClientRect();
      const after = event.clientX > rect.left + rect.width / 2;
      const siblings = [...bar.querySelectorAll('[data-tab-id]')].map((el) => el.dataset.tabId);
      const next = siblings[siblings.indexOf(over.dataset.tabId) + 1] || '';
      save(reorder(load(), dragged, after ? next : over.dataset.tabId));
      dragged = null;
      sync(true);
    });
    bar.addEventListener('dragend', () => { dragged = null; });
    // Keyboard: arrows move between tabs, Alt+Shift+arrows move the tab itself.
    bar.addEventListener('keydown', (event) => {
      const tab = event.target.closest?.('[data-tab-id]');
      if (!tab || !event.target.matches('[data-open]')) return;
      const direction = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0;
      if (!direction) return;
      event.preventDefault();
      if (event.altKey && event.shiftKey) { nudge(tab.dataset.tabId, direction); return; }
      const titles = [...bar.querySelectorAll('[data-open]')];
      titles[(titles.indexOf(event.target) + direction + titles.length) % titles.length]?.focus();
    });
    bar.addEventListener('auxclick', (event) => {
      const tab = event.target.closest('[data-tab-id]');
      if (tab && event.button === 1) { event.preventDefault(); close(tab.dataset.tabId); }
    });
    bar.addEventListener('contextmenu', (event) => {
      const tab = event.target.closest('[data-tab-id]');
      if (tab) menu(event, tab.dataset.tabId);
    });
    sync(true);
  }

  /** A conversation that no longer exists leaves its tab. With `engine`, only when the tab is that engine's: an engine
   *  that does not know a conversation of another one says it does not exist, and that tab must stay. */
  function forget(id, engine = '') {
    save(load().filter((tab) => tab.id !== id || (engine && tab.engine && tab.engine !== engine)));
    sync(true);
  }

  /** The open tabs of this project, in order: { id, engine, title }. */
  const list = () => load();

  return { init, sync, step, close, forget, reorder, list };
})();
