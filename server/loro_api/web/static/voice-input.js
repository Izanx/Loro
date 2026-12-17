/* Dictation on the Mac: records here and lets the server's Whisper write it down (VOZ-09).
   It has the same shape as the browser's SpeechRecognition, so dictation and Live use either one. */
(() => {
  const RATE = 16000;
  const MIN_LEVEL = 0.015; // quieter than this is never taken for speech
  const MAX_FLOOR = 0.06; // the room's noise level is never taken to be louder than this
  const DEFAULT_PAUSE_SECONDS = 4; // the same as the app
  /** How long a pause ends the sentence: chosen in Settings and in Live (1 to 8 s). */
  const pauseMs = () => {
    const seconds = parseFloat(localStorage.getItem('loro_pause_seconds'));
    return Math.min(8, Math.max(1, Number.isFinite(seconds) ? seconds : DEFAULT_PAUSE_SECONDS)) * 1000;
  };
  const NOTHING_HEARD_MS = 8000;
  const MAX_SECONDS = 600; // well under what the server accepts

  /** Microphone as a stream of loudness-measured blocks. */
  async function openMicrophone(onBlock, { echoCancellation = true } = {}) {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation, noiseSuppression: true } });
    const audio = new AudioContext();
    const source = audio.createMediaStreamSource(stream);
    const processor = audio.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = (event) => {
      const samples = new Float32Array(event.inputBuffer.getChannelData(0));
      let sum = 0;
      for (const value of samples) sum += value * value;
      onBlock(samples, Math.sqrt(sum / samples.length), (samples.length / audio.sampleRate) * 1000);
    };
    source.connect(processor);
    processor.connect(audio.destination);
    return {
      sampleRate: audio.sampleRate,
      close() {
        processor.onaudioprocess = null;
        stream.getTracks().forEach((track) => track.stop());
        audio.close().catch(() => {});
      },
    };
  }

  /** Follows the background noise, so speech is what stands out from it. */
  function speechDetector() {
    let floor = MIN_LEVEL / 3;
    let began = false;
    return (level) => {
      // Once the person has begun, soft words still count as speech and do not raise the noise level:
      // asking for the same loudness as to start made a quiet half sentence look like the end.
      const speech = began ? level > Math.max(MIN_LEVEL * 0.6, floor * 1.6) : level > Math.max(MIN_LEVEL, floor * 3);
      if (speech) began = true;
      else if (!began) floor = Math.min(MAX_FLOOR, floor * 0.9 + level * 0.1);
      else if (level < floor * 1.5) floor = floor * 0.99 + level * 0.01;
      return speech;
    };
  }

  function wav(blocks, fromRate) {
    const total = blocks.reduce((sum, block) => sum + block.length, 0);
    const joined = new Float32Array(total);
    blocks.reduce((at, block) => { joined.set(block, at); return at + block.length; }, 0);
    const ratio = fromRate / RATE;
    const length = Math.floor(total / ratio);
    const view = new DataView(new ArrayBuffer(44 + length * 2));
    const text = (at, value) => [...value].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)));
    text(0, 'RIFF'); view.setUint32(4, 36 + length * 2, true); text(8, 'WAVE'); text(12, 'fmt ');
    view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
    view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
    text(36, 'data'); view.setUint32(40, length * 2, true);
    for (let i = 0; i < length; i++) {
      const start = Math.floor(i * ratio);
      const end = Math.max(start + 1, Math.floor((i + 1) * ratio));
      let sum = 0;
      for (let j = start; j < end; j++) sum += joined[j];
      view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sum / (end - start))) * 32767, true);
    }
    return new Blob([view], { type: 'audio/wav' });
  }

  class MacRecognition {
    constructor() {
      this.blocks = [];
      this.microphone = null;
      this.done = false;
      this.heard = false;
      this.stopRequested = false;
    }

    async start() {
      const isSpeech = speechDetector();
      const endAfter = pauseMs();
      let quietMs = 0;
      let totalMs = 0;
      try {
        this.microphone = await openMicrophone((samples, level, ms) => {
          this.blocks.push(samples);
          totalMs += ms;
          if (isSpeech(level)) {
            if (!this.heard) { this.heard = true; this.onspeech?.(); }
            quietMs = 0;
          } else {
            quietMs += ms;
          }
          if ((this.heard && quietMs >= endAfter) || totalMs >= MAX_SECONDS * 1000) this.stop();
          else if (!this.heard && totalMs >= NOTHING_HEARD_MS) this.finish('no-speech');
        });
      } catch (_) {
        return this.finish('not-allowed');
      }
      if (this.done) this.microphone.close();
      else if (this.stopRequested) this.stop();
    }

    async stop() {
      if (this.done) return;
      if (!this.microphone) { this.stopRequested = true; return; }
      this.done = true;
      const { sampleRate } = this.microphone;
      this.microphone.close();
      if (!this.heard) return this.end('no-speech');
      this.ontranscribing?.();
      try {
        const res = await apiFetch('/speech/transcribe', { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: wav(this.blocks, sampleRate) });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          window.LoroToast?.show({ icon: 'error', message: data.detail || LoroI18n.t('Could not transcribe the audio') });
          return this.end('service-not-allowed');
        }
        if (!this.aborted && data.text) {
          const result = Object.assign([{ transcript: data.text }], { isFinal: true });
          this.onresult?.({ resultIndex: 0, results: [result] });
        }
        this.end();
      } catch (_) {
        this.end('network');
      }
    }

    abort() {
      this.aborted = true;
      this.finish();
    }

    finish(error) {
      if (this.done) return;
      this.done = true;
      this.microphone?.close();
      this.end(error);
    }

    end(error) {
      this.blocks = [];
      if (error && !this.aborted) this.onerror?.({ error });
      this.onend?.();
    }
  }

  window.LoroVoiceInput = {
    useMac: () => localStorage.getItem('loro_dictation') === 'mac' && Boolean(navigator.mediaDevices?.getUserMedia),
    create: () => new MacRecognition(),
    openMicrophone,
    speechDetector,
    pauseMs,
  };
})();
