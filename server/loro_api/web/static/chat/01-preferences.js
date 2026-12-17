// chat.html, part 01: Interface preferences (per device and per project), theme and the visual viewport.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // Fallback light-dismiss for browsers without <dialog closedby="any">
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      const isOutside = (e, dlg) => {
        const r = dlg.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      for (const dlg of document.querySelectorAll('dialog[closedby="any"]')) {
        let downOut = false;
        dlg.addEventListener('pointerdown', (e) => { downOut = isOutside(e, dlg); });
        dlg.addEventListener('pointerup', (e) => { if (downOut && isOutside(e, dlg)) dlg.close(); });
      }
    }

    function getUiPreference(key, fallback) {
      try { return localStorage.getItem(`loro_${key}`) ?? fallback; }
      catch (_) { return fallback; }
    }

    function setUiPreference(key, value) {
      try { localStorage.setItem(`loro_${key}`, String(value)); }
      catch (_) {}
    }

    // The width and the tab of the tools panel are remembered for each project; a project never used keeps the last ones.
    function getProjectPreference(key, fallback) {
      return getUiPreference(`${key}@${activeWorkdir || ''}`, getUiPreference(key, fallback));
    }
    function setProjectPreference(key, value) {
      setUiPreference(key, value);
      if (activeWorkdir) setUiPreference(`${key}@${activeWorkdir}`, value);
    }

    function toggleTheme() {
      LoroPresentation.set('theme', document.documentElement.classList.contains('light') ? 'dark' : 'light');
      LoroPresentation.apply();
    }

    // «compact» one line per step, «summary» details on demand, «expanded» everything open.
    function activityDetail() {
      return LoroPresentation.get('activity_display');
    }

    function activityExpandedByDefault() {
      return activityDetail() === 'expanded';
    }

    function syncVisualViewport() {
      const viewport = window.visualViewport;
      const root = document.documentElement;
      if (innerWidth < 1200 && viewport?.scale === 1 && viewport.height < innerHeight - 80) {
        root.style.setProperty('--lo-viewport-height', `${viewport.height}px`);
      } else {
        root.style.removeProperty('--lo-viewport-height');
      }
    }

    window.visualViewport?.addEventListener('resize', syncVisualViewport);

    const _hashTok = window.LoroApi ? window.LoroApi.consumeHashToken() : '';
    try { localStorage.removeItem('loro_token'); } catch (_) {}
    let apiToken = _hashTok || '';
    let sessionReady = false;
    let ws = null;
    let wsClient = null;
    let isStreaming = false;
    let activeConversationId = null;
    let activeWorkdir = '';
    let openOrchestrationWorkdir = null; // C-79: { id, workdir } of the orchestration on screen
    let activeModel = '';
    let panelProject = null; // the project the tools panel last took its width and tab from
    let activeMode = 'auto';
    let activeEffort = 'medium';
    let activeEngine = 'agy';
    let isSwitchingEngine = false;
    let conversationsLoading = true;  // until the first list arrives: a skeleton, not «no conversations yet»
    let engineChange = 0;
    let usageRequest = 0;
    let remainingQuota = null;
    let lastQuotaWindows = [];

    let projectsList = [];
    let modelsList = [];
    let enginesList = [];
    // How the engines are called and drawn in the web (the server keeps its longer names for logs and settings).
    const ENGINE_SHORT_NAMES = { agy: 'Antigravity', codex: 'Codex', claude: 'Claude', opencode: 'OpenCode' };
    const engineIconMarkup = (id) => (window.LoroEngineIcons && LoroEngineIcons[id]) || '<span class="material-symbols-outlined text-[18px]" aria-hidden="true">extension</span>';
    let conversationsList = [];
    let projectsCollapsed = getUiPreference('projects_collapsed', 'true') !== 'false';
    let enginesCollapsed = getUiPreference('engines_collapsed', 'false') === 'true';  // open unless the user folded it

    let pendingAttachments = [];
