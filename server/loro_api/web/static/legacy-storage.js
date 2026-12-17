/* Compat: what this browser remembered before VoxNode was renamed Loro: folds, widths, voice, theme, drafts…
   Loads before every other script. Each old key is copied to the new name when that one is missing, and the
   old key is removed, so nothing the owner left set is lost. */
(function () {
  const OLD = 'voxnode_'; // compat: prefix of the keys saved before the rename
  const NEW = 'loro_';
  const IDS = ['loro_palette', 'loro_font', 'loro_brand'];
  try {
    const old = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (key && key.startsWith(OLD)) old.push(key);
    }
    old.forEach((key) => {
      const renamed = NEW + key.slice(OLD.length);
      let value = localStorage.getItem(key);
      // compat: the palette, font and bot icon called «voxnode» are now «loro».
      if (IDS.includes(renamed) && value === 'voxnode') value = 'loro'; // compat
      if (localStorage.getItem(renamed) === null && value !== null) localStorage.setItem(renamed, value);
      localStorage.removeItem(key);
    });
  } catch (_) { /* storage blocked: nothing to bring over */ }
})();
