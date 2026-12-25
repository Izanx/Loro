/* Settings page: the «Automation» section: what Loro does by itself, one card per switch. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    // `{ case_bank, stale_memories, loop_watch, loop_attempts, task_state, day_after… }`: all but the first are null on a server that has the record but not that
    // setting (its row is hidden). The whole thing is null once the server has not said it; null for a server that does not know it
    // (the section is hidden). `stale_memories` is null on a server that has the record but not that switch (its row is hidden).
    let automation = null;
    let caseProject = '';  // the project open in the chat: what the count and «Delete them» are about

    // A whole number inside its range, or null on a server that does not have the setting (its row is hidden).
    function inRange(value, low, high) {
      return Number.isInteger(value) && value >= low && value <= high ? value : null;
    }

    // The numbers of this section: input id, setting, lowest and highest. They share one handler and one message.
    const AUTOMATION_NUMBERS = [
      ['cfg-big-files', 'big_change_files', 1, 100], ['cfg-big-lines', 'big_change_lines', 10, 5000],
      ['cfg-quota-floor', 'quota_floor', 0, 50], ['cfg-night-from', 'night_from', 0, 23], ['cfg-night-to', 'night_to', 0, 23],
    ];

    function parseAutomation(config) {
      const found = config && typeof config === 'object' ? config.automation : null;
      if (!found || typeof found !== 'object' || typeof found.case_bank !== 'boolean') return null;
      const attempts = found.loop_attempts;
      return {
        case_bank: found.case_bank,
        stale_memories: typeof found.stale_memories === 'boolean' ? found.stale_memories : null,
        loop_watch: typeof found.loop_watch === 'boolean' ? found.loop_watch : null,
        loop_attempts: Number.isInteger(attempts) && attempts >= 2 && attempts <= 10 ? attempts : null,
        big_change_files: inRange(found.big_change_files, 1, 100),
        big_change_lines: inRange(found.big_change_lines, 10, 5000),
        quota_floor: inRange(found.quota_floor, 0, 50),
        night_from: inRange(found.night_from, 0, 23),
        night_to: inRange(found.night_to, 0, 23),
        task_state: typeof found.task_state === 'boolean' ? found.task_state : null,
        day_after: typeof found.day_after === 'boolean' ? found.day_after : null,
        cross_review: typeof found.cross_review === 'boolean' ? found.cross_review : null,
        learn_corrections: typeof found.learn_corrections === 'boolean' ? found.learn_corrections : null,
        engine_canary: typeof found.engine_canary === 'boolean' ? found.engine_canary : null,
        day_after_engine: typeof found.day_after_engine === 'string' ? found.day_after_engine : '',
        day_after_model: typeof found.day_after_model === 'string' ? found.day_after_model : '',
        // null on a server without the helper engine (its row is hidden)
        helper_engine: typeof found.helper_engine === 'string' ? found.helper_engine : null,
        helper_model: typeof found.helper_model === 'string' ? found.helper_model : '',
        status: config.automation_status && typeof config.automation_status === 'object' ? config.automation_status : {},
      };
    }

    function renderAutomation() {
      const card = $('automation-cases');
      card.classList.toggle('hidden', automation === null);
      if (automation === null) return;
      $('cfg-case-bank').checked = automation.case_bank;
      $('stale-memories-row').classList.toggle('hidden', automation.stale_memories === null);
      $('cfg-stale-memories').checked = automation.stale_memories === true;
      $('loop-watch-row').classList.toggle('hidden', automation.loop_watch === null);
      $('cfg-loop-watch').checked = automation.loop_watch === true;
      $('loop-attempts-row').classList.toggle('hidden', automation.loop_attempts === null);
      if (automation.loop_attempts !== null) $('cfg-loop-attempts').value = String(automation.loop_attempts);
      $('cfg-loop-attempts').disabled = automation.loop_watch === false;
      $('task-state-row').classList.toggle('hidden', automation.task_state === null);
      $('cfg-task-state').checked = automation.task_state === true;
      renderHelper();
      renderDayAfter();
      $('cross-review-row').classList.toggle('hidden', automation.cross_review === null);
      $('cfg-cross-review').checked = automation.cross_review === true;
      // Loro never turns «Final review» on for the owner: it says it is needed and where.
      $('cross-review-needs').classList.toggle('hidden', automation.status.cross_review_needs_final_review !== true);
      $('learn-corrections-row').classList.toggle('hidden', automation.learn_corrections === null);
      $('cfg-learn-corrections').checked = automation.learn_corrections === true;
      AUTOMATION_NUMBERS.forEach(([id, key]) => { if (automation[key] !== null) $(id).value = String(automation[key]); });
      $('quota-floor-row').classList.toggle('hidden', automation.quota_floor === null);
      $('night-row').classList.toggle('hidden', automation.night_from === null || automation.night_to === null);
      $('engine-canary-row').classList.toggle('hidden', automation.engine_canary === null);
      $('cfg-engine-canary').checked = automation.engine_canary === true;
    }

    // The compatibility check: one line per engine with its last result, and «Check now» (it runs in the background).
    let canaryPoll = null;
    const CANARY_VERDICTS = { ok: 'Understood', changed: 'Its output changed', broken: 'Loro does not understand it' };
    const CANARY_SKIPPED = {
      quota: 'Not checked: out of quota', auth: 'Not checked: not signed in', low_quota: 'Not checked: little quota left',
      busy: 'Not checked: it was working for you', network: 'Not checked: no connection to the engine',
    };

    function canaryLine(found) {
      const who = `${found.name || ''} ${found.version || ''}`.trim();
      const said = found.verdict && CANARY_VERDICTS[found.verdict]
        ? LoroI18n.t(CANARY_VERDICTS[found.verdict])
        : LoroI18n.t(CANARY_SKIPPED[found.refused] || 'Not checked');
      return `${who} · ${said}`;
    }

    function renderCanary(status) {
      const list = $('engine-canary-results');
      const engines = status && typeof status.engines === 'object' && status.engines ? Object.values(status.engines) : [];
      list.replaceChildren(...engines.map((found) => {
        const item = document.createElement('li');
        item.textContent = canaryLine(found);
        if (found.verdict === 'broken' || found.verdict === 'changed') item.classList.add('text-error');
        return item;
      }));
      const running = Boolean(status && status.running);
      $('engine-canary-running').classList.toggle('hidden', !running);
      $('engine-canary-run').disabled = running;
      clearTimeout(canaryPoll);
      if (running) canaryPoll = setTimeout(loadCanary, 5000);
    }

    async function loadCanary() {
      if (!automation || automation.engine_canary === null) return;
      try {
        renderCanary(await api('/engine-canary'));
      } catch (_) {
        renderCanary(null);  // an older server, or it is restarting: no lines
      }
    }

    // The helper engine: none, or an installed engine (its model shows only once one is chosen).
    function renderHelper() {
      $('helper-row').classList.toggle('hidden', automation.helper_engine === null);
      if (automation.helper_engine === null) return;
      const select = $('cfg-helper-engine');
      const engines = Array.isArray(automation.status.day_after_engines) ? automation.status.day_after_engines : [];
      const chosen = automation.helper_engine;
      select.replaceChildren(new Option(LoroI18n.t('No engine'), ''));
      engines.forEach((engine) => select.add(new Option(String(engine.name || engine.id), String(engine.id))));
      if (chosen && !engines.some((engine) => engine.id === chosen)) {  // chosen, now missing: each job uses its own engine
        select.add(new Option(`${chosen} · ${LoroI18n.t('not installed')}`, chosen));
      }
      select.value = chosen;
      $('helper-model-row').classList.toggle('hidden', !chosen);
      $('cfg-helper-model').value = automation.helper_model;
    }

    // The review of big changes: its engine and model show only while it is on.
    function renderDayAfter() {
      $('day-after-row').classList.toggle('hidden', automation.day_after === null);
      $('day-after-options').classList.toggle('hidden', automation.day_after !== true);
      $('cfg-day-after').checked = automation.day_after === true;
      if (automation.day_after === null) return;
      const select = $('cfg-day-after-engine');
      const engines = Array.isArray(automation.status.day_after_engines) ? automation.status.day_after_engines : [];
      const chosen = automation.day_after_engine;
      select.replaceChildren(new Option(LoroI18n.t('Automatic'), ''));
      engines.forEach((engine) => select.add(new Option(String(engine.name || engine.id), String(engine.id))));
      if (chosen && !engines.some((engine) => engine.id === chosen)) select.add(new Option(chosen, chosen));  // chosen, now missing
      select.value = chosen;
      $('cfg-day-after-model').value = automation.day_after_model;
      const today = Number(automation.status.day_after_today || 0);
      $('day-after-today').textContent = LoroI18n.t('Today: {} automatic reviews').replace('{}', String(today));
    }

    async function showCaseCount() {
      const kept = $('case-bank-kept');
      kept.classList.toggle('hidden', !caseProject);
      if (!caseProject) return;
      try {
        const summary = await api(`/cases/summary?project=${encodeURIComponent(caseProject)}`);
        $('case-bank-count').textContent = summary.count === 1 ? LoroI18n.t('1 task kept for this project')
          : LoroI18n.t('{} tasks kept for this project').replace('{}', String(summary.count || 0));
        $('case-bank-delete').disabled = !summary.count;
      } catch (err) {
        $('case-bank-count').textContent = '';
        banner(err.message, false);
      }
    }

    async function loadAutomation() {
      try {
        automation = parseAutomation(await api('/config'));
      } catch (err) {
        automation = null;
        reportFailure('setup-automation')(err);
      }
      renderAutomation();
      showSection();  // the section appears in the menu only when the server knows it
      if (automation === null) return;
      try {
        caseProject = String((await api('/status')).session?.workdir || '');
      } catch (_) {
        caseProject = '';  // without a project open there is nothing to count
      }
      showCaseCount();
      loadCanary();
    }

    $('cfg-case-bank').addEventListener('change', async (event) => {
      const wanted = event.target.checked;
      try {
        // Only the switch that changed: the server keeps the rest of the section as it is.
        automation = parseAutomation(await api('/config', { method: 'PUT', body: JSON.stringify({ automation: { case_bank: wanted } }) }));
        banner(wanted ? LoroI18n.t('Task record on.') : LoroI18n.t('Task record off.'));
      } catch (err) {
        event.target.checked = !wanted;
        banner(err.message, false);
      }
      renderAutomation();
    });

    $('cfg-stale-memories').addEventListener('change', async (event) => {
      const wanted = event.target.checked;
      try {
        // Only the switch that changed: the server keeps the rest of the section as it is.
        automation = parseAutomation(await api('/config', { method: 'PUT', body: JSON.stringify({ automation: { stale_memories: wanted } }) }));
        banner(wanted ? LoroI18n.t('Outdated memories flagged.') : LoroI18n.t('Outdated memories no longer flagged.'));
      } catch (err) {
        event.target.checked = !wanted;
        banner(err.message, false);
      }
      renderAutomation();
    });

    // Only what changed goes to the server (a partial patch); a failure puts the control back as it was.
    async function patchAutomation(patch, control, undo, message) {
      try {
        automation = parseAutomation(await api('/config', { method: 'PUT', body: JSON.stringify({ automation: patch }) }));
        banner(message);
      } catch (err) {
        undo(control);
        banner(err.message, false);
      }
      renderAutomation();
    }

    $('cfg-loop-watch').addEventListener('change', (event) => {
      const wanted = event.target.checked;
      patchAutomation({ loop_watch: wanted }, event.target, (box) => { box.checked = !wanted; },
        wanted ? LoroI18n.t('Loop watch on.') : LoroI18n.t('Loop watch off.'));
    });

    $('cfg-task-state').addEventListener('change', (event) => {
      const wanted = event.target.checked;
      patchAutomation({ task_state: wanted }, event.target, (box) => { box.checked = !wanted; },
        wanted ? LoroI18n.t('Task state on.') : LoroI18n.t('Task state off.'));
    });

    $('cfg-day-after').addEventListener('change', (event) => {
      const wanted = event.target.checked;
      patchAutomation({ day_after: wanted }, event.target, (box) => { box.checked = !wanted; },
        wanted ? LoroI18n.t('Review of big changes on.') : LoroI18n.t('Review of big changes off.'));
    });

    $('cfg-cross-review').addEventListener('change', (event) => {
      const wanted = event.target.checked;
      patchAutomation({ cross_review: wanted }, event.target, (box) => { box.checked = !wanted; },
        wanted ? LoroI18n.t('Adversarial cross review on.') : LoroI18n.t('Adversarial cross review off.'));
    });

    $('cfg-learn-corrections').addEventListener('change', (event) => {
      const wanted = event.target.checked;
      patchAutomation({ learn_corrections: wanted }, event.target, (box) => { box.checked = !wanted; },
        wanted ? LoroI18n.t('Rules from your corrections on.') : LoroI18n.t('Rules from your corrections off.'));
    });

    $('cfg-engine-canary').addEventListener('change', (event) => {
      const wanted = event.target.checked;
      patchAutomation({ engine_canary: wanted }, event.target, (box) => { box.checked = !wanted; },
        wanted ? LoroI18n.t('Nightly engine check on.') : LoroI18n.t('Nightly engine check off.'));
    });

    $('engine-canary-run').addEventListener('click', async () => {
      try {
        await api('/engine-canary/run', { method: 'POST' });
        banner(LoroI18n.t('Checking the engines. It takes a few minutes.'));
      } catch (err) {
        banner(err.message, false);
      }
      loadCanary();
    });

    $('cfg-day-after-engine').addEventListener('change', (event) => {
      const before = automation ? automation.day_after_engine : '';
      patchAutomation({ day_after_engine: event.target.value }, event.target, (select) => { select.value = before; },
        LoroI18n.t('Saved.'));
    });

    $('cfg-day-after-model').addEventListener('change', (event) => {
      const before = automation ? automation.day_after_model : '';
      const value = event.target.value.trim();
      patchAutomation({ day_after_model: value }, event.target, (field) => { field.value = before; }, LoroI18n.t('Saved.'));
    });

    $('cfg-helper-engine').addEventListener('change', (event) => {
      const before = automation ? automation.helper_engine || '' : '';
      // A new engine starts with its cheapest model: a model of the old one would not exist there.
      patchAutomation({ helper_engine: event.target.value, helper_model: '' }, event.target,
        (select) => { select.value = before; }, LoroI18n.t('Saved.'));
    });

    $('cfg-helper-model').addEventListener('change', (event) => {
      const before = automation ? automation.helper_model : '';
      const value = event.target.value.trim();
      patchAutomation({ helper_model: value }, event.target, (field) => { field.value = before; }, LoroI18n.t('Saved.'));
    });

    $('cfg-loop-attempts').addEventListener('change', (event) => {
      const input = event.target;
      const value = Number(input.value);
      const before = automation ? automation.loop_attempts : null;
      if (!Number.isInteger(value) || value < 2 || value > 10) {  // the server would refuse it: say it here and go back
        input.value = before === null ? '' : String(before);
        banner(LoroI18n.t('Choose a number from 2 to 10.'), false);
        return;
      }
      patchAutomation({ loop_attempts: value }, input, (field) => { field.value = before === null ? '' : String(before); },
        LoroI18n.t('Saved.'));
    });

    AUTOMATION_NUMBERS.forEach(([id, key, low, high]) => {
      $(id).addEventListener('change', (event) => {
        const input = event.target;
        const value = Number(input.value);
        const before = automation ? automation[key] : null;
        if (input.value === '' || !Number.isInteger(value) || value < low || value > high) {  // the server would refuse it
          input.value = before === null ? '' : String(before);
          banner(LoroI18n.t('Choose a number from {} to {}.').replace('{}', String(low)).replace('{}', String(high)), false);
          return;
        }
        patchAutomation({ [key]: value }, input, (field) => { field.value = before === null ? '' : String(before); },
          LoroI18n.t('Saved.'));
      });
    });

    $('case-bank-delete').addEventListener('click', async () => {
      if (!caseProject || !(await LoroDialog.confirm({
        title: LoroI18n.t('Delete the record of this project?'),
        message: LoroI18n.t('The tasks kept for this project and their references in its repository will be deleted. It cannot be undone.'),
        ok: LoroI18n.t('Delete them'), danger: true,
      }))) return;
      try {
        await api(`/cases?project=${encodeURIComponent(caseProject)}`, { method: 'DELETE' });
        banner(LoroI18n.t('Task record deleted.'));
      } catch (err) {
        banner(err.message, false);
      }
      showCaseCount();
    });
