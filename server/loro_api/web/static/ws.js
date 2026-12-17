/** Loro WebSocket auto-reconnect helper with exponential backoff */
window.LoroWs = (() => {
  function createReconnectingSocket({ getUrl, onOpen, onClose, onMessage, baseDelayMs = 1500, maxDelayMs = 15000 }) {
    let ws = null;
    let attempt = 0;
    let timer = null;
    let closedByCaller = false;
    let probe = null;  // a ping waiting for any answer (UX-4)

    function clearTimer() {
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
    }

    function connect() {
      clearTimer();
      clearProbe();
      const url = getUrl();
      if (!url) return null;
      const prev = ws;
      const socket = new WebSocket(url);
      ws = socket;
      if (prev) {
        try { prev.close(); } catch (_) {}
      }
      closedByCaller = false;
      socket.onopen = (ev) => {
        if (socket !== ws) return;
        attempt = 0;
        if (onOpen) onOpen(ev, socket);
      };
      socket.onmessage = (ev) => {
        if (socket !== ws) return;
        clearProbe();
        if (onMessage) onMessage(ev);
      };
      socket.onclose = (ev) => {
        if (socket !== ws) return;
        ws = null;
        if (onClose) onClose(ev);
        if (!closedByCaller) {
          // AVI-11: ±20 % of random spread, so many tabs or phones do not all knock at once after a restart.
          const base = Math.min(maxDelayMs, Math.round(baseDelayMs * Math.pow(1.5, attempt)));
          const delay = Math.round(base * (0.8 + Math.random() * 0.4));
          attempt += 1;
          timer = setTimeout(connect, delay);
        }
      };
      return socket;
    }

    function forceReconnect() {
      attempt = 0;
      connect();
    }

    function clearProbe() {
      if (probe !== null) {
        clearTimeout(probe);
        probe = null;
      }
    }

    /**
     * UX-4: back on screen, make sure the socket still works instead of waiting for the next try. One that
     * looks open after a sleep may be dead: a ping without any answer in `timeoutMs` reconnects at once.
     */
    function check(timeoutMs = 2500) {
      const socket = ws;
      if (closedByCaller || (socket && socket.readyState === WebSocket.CONNECTING)) return;
      if (!socket || socket.readyState !== WebSocket.OPEN) { forceReconnect(); return; }
      if (probe !== null) return;
      try {
        socket.send(JSON.stringify({ type: 'ping' }));
      } catch (_) {
        forceReconnect();
        return;
      }
      probe = setTimeout(() => {
        probe = null;
        if (socket === ws) forceReconnect();
      }, timeoutMs);
    }

    function close() {
      closedByCaller = true;
      clearTimer();
      const prev = ws;
      ws = null;
      if (prev) {
        try { prev.close(); } catch (_) {}
      }
    }

    function getSocket() {
      return ws;
    }

    return { connect, forceReconnect, check, close, getSocket };
  }

  return { createReconnectingSocket };
})();
