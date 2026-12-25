/* A model is shown with the name its engine gives it, never one made up by Loro. Pickers bring the list; cards,
   histories and notices only hold an id, so the server keeps the names it has seen (`/models/names`). */
window.LoroModels = (() => {
  let names = {};
  let aliases = {};

  function remember(models) {
    for (const m of models || []) {
      if (!m.id || m.id === 'default') continue;
      if (m.name) names[m.id] = m.name;
      if (m.alias) aliases[m.alias] = m.id;
    }
    return models;
  }

  async function load() {
    try {
      const known = await (await apiFetch('/models/names')).json();
      names = { ...known.names, ...names };
      aliases = { ...known.aliases, ...aliases };
    } catch (_) { /* an older server: the ids are shown */ }
  }

  /** What already ran: the exact model of that id. */
  const name = (id) => names[id] || id || '';
  /** A setting still in force: an alias («opus») is the model its engine points it at today. */
  const current = (id) => name(aliases[id] || id);
  /** The id of `models` that holds what was saved as `id`, which may be an alias. */
  const pinned = (models, id) => (models || []).find((m) => m.alias && m.alias === id)?.id || id;

  return { remember, load, name, current, pinned };
})();
