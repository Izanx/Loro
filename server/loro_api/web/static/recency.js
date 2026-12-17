// Last use as a few characters («5m», «4h», «1d», «2me») and the sort of the conversation and project lists.
window.LoroRecency = (() => {
  const MODES = [
    ['recent', 'schedule', 'Most recently used first'],
    ['oldest', 'history', 'Least recently used first'],
    ['name-asc', 'sort_by_alpha', 'Name, A to Z'],
    ['name-desc', 'sort_by_alpha', 'Name, Z to A'],
  ];

  /** At most four characters: 0m … 59m, 1h … 23h, 1d … 6d, 1s … 4s (weeks), 1me … 12me (months; «mo» in English). */
  function age(epochSeconds, now = Date.now() / 1000) {
    if (!epochSeconds) return '';
    const seconds = Math.max(0, now - epochSeconds);
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes}m`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours}h`;
    const days = Math.floor(hours / 24);
    if (days < 7) return `${days}d`;
    if (days < 30) return `${Math.floor(days / 7)}${LoroI18n.lang() === 'es' ? 's' : 'w'}`;
    return `${Math.min(12, Math.floor(days / 30))}${LoroI18n.lang() === 'es' ? 'me' : 'mo'}`;
  }

  /** «Hace 5 minutos» in full, for the tooltip. */
  function fullDate(epochSeconds) {
    return epochSeconds ? new Date(epochSeconds * 1000).toLocaleString(LoroI18n.locale(), { dateStyle: 'medium', timeStyle: 'short' }) : '';
  }

  const modeOf = (list) => {
    try { const saved = localStorage.getItem(`loro_sort_${list}`); return MODES.some(([id]) => id === saved) ? saved : 'recent'; } catch (_) { return 'recent'; }
  };

  /** A new array: pinned ones stay first (`pinnedOf`), the rest follow the chosen order. */
  function sorted(items, list, nameOf, timeOf, pinnedOf = () => false) {
    const mode = modeOf(list);
    const collator = new Intl.Collator(LoroI18n.locale(), { sensitivity: 'base', numeric: true });
    const order = (a, b) => {
      if (mode === 'name-asc') return collator.compare(nameOf(a), nameOf(b));
      if (mode === 'name-desc') return collator.compare(nameOf(b), nameOf(a));
      const [ta, tb] = [timeOf(a) || 0, timeOf(b) || 0];
      if (!ta || !tb) return (tb ? 1 : 0) - (ta ? 1 : 0); // no date: last
      return mode === 'oldest' ? ta - tb : tb - ta;
    };
    return items.map((item, index) => ({ item, index }))
      .sort((a, b) => (Number(pinnedOf(b.item)) - Number(pinnedOf(a.item))) || order(a.item, b.item) || a.index - b.index)
      .map(({ item }) => item);
  }

  /** The menu of the sort button; `onChange` redraws the list. */
  function menu(anchor, list, onChange, extras = []) {
    const current = modeOf(list);
    LoroMenu.open({
      anchor, key: `sort:${list}`, label: LoroI18n.t('Sort by'),
      items: MODES.map(([id, icon, label]) => ({
        icon: id === current ? 'check' : icon, label: LoroI18n.t(label),
        run: () => { try { localStorage.setItem(`loro_sort_${list}`, id); } catch (_) { /* private mode */ } onChange(); },
      })).concat(extras),
    });
  }

  return { age, fullDate, sorted, menu, modeOf };
})();
