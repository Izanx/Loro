// «Bots»: the faces of the posts. Each face is a robot of Loro's own family (static/avatars/<id>.svg, drawn by
// tools/avatar-build/loro-faces.mjs) inside a daisyUI avatar: the ring and the dot say how the post is —
// disabled, on standby, working, asking for you or after a failure.
// The server only keeps which face a post wears (team_posts.AVATARS); Android shows the same pictures.
const LoroAvatars = (() => {
  // id → name. The same order and ids as team_posts.AVATARS.
  const FACES = {
    scribe: 'Scribe', guard: 'Guard', linguist: 'Linguist', lock: 'Locksmith', rocket: 'Launcher', detective: 'Detective',
    builder: 'Builder', gardener: 'Gardener', doctor: 'Doctor', artist: 'Artist', analyst: 'Analyst', messenger: 'Messenger',
  };
  const IDS = Object.keys(FACES);

  /** The face a post wears: the one chosen, else one picked from its name (always the same for the same name). */
  function of(task) {
    if (FACES[task.avatar]) return task.avatar;
    let hash = 0;
    for (const ch of String(task.name || task.prompt || '')) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
    return IDS[hash % IDS.length];
  }

  // The ring of each state; «plain» (the picker) has none.
  const RING = { working: 'rgb(var(--lo-primary))', needs: 'rgb(var(--lo-warning, 232 163 61))', failed: 'rgb(var(--lo-error))',
    idle: 'rgb(var(--lo-outline-variant))', asleep: 'transparent', plain: 'transparent' };

  let styled = false;
  function style() {
    if (styled) return;
    styled = true;
    const css = document.createElement('style');
    css.textContent = `
      .lo-face { flex: none; }
      .lo-face > div { border-radius: 9999px; box-shadow: 0 0 0 2px rgb(var(--lo-surface-container)), 0 0 0 4px var(--lo-face-ring); }
      .lo-face img { user-select: none; }
      .lo-face.online:before { background: rgb(var(--lo-success)); outline-color: rgb(var(--lo-surface-container)); }
      .lo-face.offline:before { background: rgb(var(--lo-outline)); outline-color: rgb(var(--lo-surface-container)); }
      .lo-face--asleep img { filter: grayscale(.85); opacity: .6; }
      .lo-face--working > div { animation: lo-face-pulse 1.8s ease-in-out infinite; }
      .lo-face__flag { position: absolute; z-index: 11; left: -2%; top: -2%; width: 30%; height: 30%; min-width: 16px; min-height: 16px;
        display: grid; place-items: center; border-radius: 9999px; font-weight: 800; font-size: 11px; line-height: 1;
        background: rgb(var(--lo-warning, 232 163 61)); color: #1a1200; outline: 2px solid rgb(var(--lo-surface-container)); }
      .lo-face__flag--error { background: rgb(var(--lo-error)); color: rgb(var(--lo-on-error)); }
      @keyframes lo-face-pulse {
        0%, 100% { box-shadow: 0 0 0 2px rgb(var(--lo-surface-container)), 0 0 0 4px var(--lo-face-ring); }
        50% { box-shadow: 0 0 0 2px rgb(var(--lo-surface-container)), 0 0 0 7px rgb(var(--lo-primary) / .35); } }
      @media (prefers-reduced-motion: reduce) { .lo-face--working > div { animation: none; } }`;
    document.head.appendChild(css);
  }

  /** The portrait of `id` in a daisyUI avatar with the ring and dot of `state`, `size` px wide. */
  function avatar(id, state = 'idle', size = 56, label = '') {
    style();
    const face = FACES[id] ? id : IDS[0];
    const mood = RING[state] ? state : 'idle';
    const presence = mood === 'asleep' ? 'offline' : mood === 'idle' || mood === 'working' ? 'online' : '';
    const title = LoroSafe.esc(label || LoroI18n.t(FACES[face]));
    const flag = mood === 'needs' || mood === 'failed'
      ? `<span class="lo-face__flag${mood === 'failed' ? ' lo-face__flag--error' : ''}" aria-hidden="true">!</span>` : '';
    return `<span class="avatar ${presence} lo-face lo-face--${mood}" role="img" aria-label="${title}" data-face="${face}">
      <div style="width:${size}px;--lo-face-ring:${RING[mood]}"><img src="/static/avatars/${face}.svg" alt="" width="${size}" height="${size}" draggable="false"></div>${flag}</span>`;
  }

  /** Every face, for the picker: [id, name]. */
  const all = () => IDS.map(id => [id, LoroI18n.t(FACES[id])]);

  return { of, avatar, all, ids: IDS };
})();
