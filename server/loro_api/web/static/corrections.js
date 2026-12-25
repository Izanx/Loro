/* «Why?»: the optional reason the owner gives when discarding an agent's changes or going back to an earlier point. Asked only
   with Settings › Automation › «Propose rules from my corrections» on; the action itself never depends on it.
   Uses chat.html globals: apiFetch; and LoroDialog. */
window.LoroCorrections = (() => {
  const t = (text) => LoroI18n.t(text);
  let learning = null;  // the switch, read again after a minute: the owner may turn it on or off meanwhile
  let readAt = 0;

  function on() {
    if (learning && Date.now() - readAt > 60000) learning = null;
    if (!learning) readAt = Date.now();
    learning ||= apiFetch('/config').then((res) => (res.ok ? res.json() : {}))
      .then((config) => Boolean(config && config.automation && config.automation.learn_corrections === true))
      .catch(() => false);
    return learning;
  }

  /** The reason ('' when none or the switch is off), or null when the owner cancelled the question. */
  async function ask(title, ok) {
    if (!(await on())) return '';
    const value = await LoroDialog.ask({ title, label: t('Why? (optional, helps Loro not repeat it)'), allowEmpty: true, ok });
    return value === null ? null : String(value).trim().slice(0, 300);
  }

  return { on, ask };
})();
