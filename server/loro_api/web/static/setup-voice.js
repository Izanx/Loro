/* Settings page: Browser voice and the speech models on the server. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    // ---------- voice (browser only) ----------
    let voiceList = [];
    const isMacVoice = (id) => String(id).startsWith('local');
    function fillVoices() {
      const saved = localStorage.getItem('loro_tts_voice') || 'es-ES-AlvaroNeural';
      const source = isMacVoice(saved) ? 'mac' : 'online';
      $('pref-voice-source').value = source;
      const shown = voiceList.filter((item) => isMacVoice(item.id) === (source === 'mac'));
      const current = shown.some((item) => item.id === saved) ? saved : (shown[0]?.id || '');
      $('pref-voice').innerHTML = shown.map((item) => `<option value="${esc(item.id)}" ${item.id === current ? 'selected' : ''}>${esc(item.name)}</option>`).join('');
      $('pref-voice').disabled = !shown.length;
      $('pref-voice-source-note').textContent = source === 'mac' && !shown.length ? LoroI18n.t('Download the voice below to use it.') : '';
      markOptions();
    }
    /** The description under each selector is the one of the option in use. */
    function markOptions() {
      const chosen = { 'dictation-compare': $('pref-dictation').value, 'voice-compare': $('pref-voice-source').value };
      for (const [list, value] of Object.entries(chosen)) {
        // Only the description of the option in use; the selector already names the others.
        for (const item of $(list).children) item.hidden = item.dataset.opt !== value;
      }
    }
    function loadVoice() {
      $('pref-auto-tts').checked = localStorage.getItem('loro_auto_tts') === 'true';
      $('pref-speech-detail').value = localStorage.getItem('loro_speech_detail') || 'all';
      $('pref-countdown').value = localStorage.getItem('loro_send_countdown') || '2';
      const pause = parseFloat(localStorage.getItem('loro_pause_seconds') || '4');
      $('pref-pause').value = pause;
      $('pref-pause-lbl').textContent = `${pause.toFixed(1)} s`;
      $('pref-dictation').value = localStorage.getItem('loro_dictation') || 'browser';
      $('pref-barge-in').checked = localStorage.getItem('loro_barge_in') === 'true';
      loadSpeechModels();
      markOptions();
      const rate = parseFloat(localStorage.getItem('loro_tts_rate') || '1.1');
      $('pref-rate').value = rate;
      $('pref-rate-lbl').textContent = `${rate.toFixed(2)}×`;
      refreshVoices();
    }
    function refreshVoices() {
      authed('/tts/voices').then((v) => { voiceList = v.voices || []; fillVoices(); }).catch(reportFailure('setup-voices'));
    }
    function saveVoice() {
      localStorage.setItem('loro_auto_tts', String($('pref-auto-tts').checked));
      if ($('pref-voice').value) localStorage.setItem('loro_tts_voice', $('pref-voice').value);
      localStorage.setItem('loro_speech_detail', $('pref-speech-detail').value);
      localStorage.setItem('loro_send_countdown', $('pref-countdown').value);
      localStorage.setItem('loro_pause_seconds', $('pref-pause').value);
      $('pref-pause-lbl').textContent = `${parseFloat($('pref-pause').value).toFixed(1)} s`;
      localStorage.setItem('loro_dictation', $('pref-dictation').value);
      markOptions();
      localStorage.setItem('loro_barge_in', String($('pref-barge-in').checked));
      const rate = parseFloat($('pref-rate').value);
      localStorage.setItem('loro_tts_rate', String(rate));
      $('pref-rate-lbl').textContent = `${rate.toFixed(2)}×`;
    }
    // Changing where the voice comes from picks that source's first voice.
    $('pref-voice-source').addEventListener('change', (event) => {
      const wantMac = event.target.value === 'mac';
      const first = voiceList.find((item) => isMacVoice(item.id) === wantMac);
      localStorage.setItem('loro_tts_voice', first ? first.id : (wantMac ? 'local:davefx' : 'es-ES-AlvaroNeural'));
      fillVoices();
    });

    // ---------- speech models on the server ----------
    let speechTimer = null;
    async function loadSpeechModels(request) {
      clearTimeout(speechTimer);
      let status;
      try {
        status = await (request ? api(request.path, { method: request.method }) : api('/speech'));
      } catch (error) {
        $('speech-dictation').textContent = error.message;
        return;
      }
      const names = { dictation: LoroI18n.t('Dictation with Whisper'), voice: LoroI18n.t('Natural voice without internet (Kokoro and DaveFX)') };
      const target = { dictation: 'speech-dictation', voice: 'speech-voice' };
      const button = 'btn btn-sm shrink-0';
      for (const [id, model] of Object.entries(status.models)) {
        const size = `${Math.round(model.size / 1e6)} MB`;
        const missingExtra = model.installed && model.complete === false;  // a voice that came after the model
        const detail = model.downloading ? `${LoroI18n.t('Downloading…')} ${Math.min(99, Math.round(model.received / model.size * 100))} %`
          : missingExtra ? LoroI18n.t('A new voice is available: update to get it.')
          : model.installed ? `${LoroI18n.t('Downloaded')} · ${size}`
            : model.error ? `${LoroI18n.t('The download failed')}: ${model.error}` : size;
        const update = missingExtra ? `<button type="button" data-speech="${id}" data-method="POST" class="${button} btn-primary">${esc(LoroI18n.t('Update'))}</button>` : '';
        const action = model.downloading ? ''
          : `${update}<button type="button" data-speech="${id}" data-method="${model.installed ? 'DELETE' : 'POST'}" class="${button}">${esc(LoroI18n.t(model.installed ? 'Remove' : 'Download'))}</button>`;
        $(target[id]).innerHTML = !status.available
          ? `<span class="text-[13px] text-on-surface-variant">${esc(LoroI18n.t('This installation cannot run speech models'))}</span>`
          : `<div class="flex flex-wrap items-center justify-between gap-3"><span class="min-w-0 flex-1 basis-48"><span class="block text-[14px] text-on-surface">${esc(names[id] || id)}</span><span class="block text-[12px] text-on-surface-variant">${esc(detail)}</span></span><span class="flex gap-2">${action}</span></div>`;
      }
      if (!Object.values(status.models).some((model) => model.downloading)) refreshVoices();
      if (Object.values(status.models).some((model) => model.downloading)) speechTimer = setTimeout(loadSpeechModels, 2000);
    }
    ['speech-dictation', 'speech-voice'].forEach((id) => $(id).addEventListener('click', (event) => {
      const pick = event.target.closest('[data-speech]');
      if (pick) loadSpeechModels({ path: `/speech/models/${pick.dataset.speech}`, method: pick.dataset.method });
    }));
