/* The final review's own steps (a read-only reviewer of another engine) fold into ONE line of the activity, and
   the generic «agent response» marker of an engine is never a step. Pure functions; `orchestrator.js` calls them. */
(function (root) {
  const normalize = (text) => String(text || '').trim().toLowerCase().replace(/[\s-]+/g, '_');

  /** The reviewer's events carry `review: true` (and an executor id that starts with «review-»). */
  function isReview(ev) {
    return Boolean(ev && (ev.review === true || String(ev.executor_id || '').startsWith('review-')));
  }

  /** An engine's step that is only the generic «agent response» label: no text, no tool, nothing to show. */
  function isGeneric(ev) {
    if (!ev) return false;
    const named = [ev.tool_name, ev.state, ev.label].some((name) => normalize(name) === 'agent_response');
    if (!named) return false;
    return !String(ev.detail || '').trim() && !String(ev.output || '').trim() && !String(ev.command || '').trim() && !(ev.paths || []).length;
  }

  /** Adds [row] (one inner step, with its `key`) to the folded review line of [steps]; creates the line on the first one. */
  function fold(steps, ev, row, title) {
    const key = `review-${ev.executor_id || ''}-${ev.round ?? 0}`;
    let group = steps.find((s) => s.kind === 'review' && s.key === key);
    if (!group) {
      group = { kind: 'review', key, label: title, icon: 'rate_review', running: true, children: [], expanded: false, toolName: 'review' };
      steps.push(group);
    }
    const at = group.children.findIndex((c) => c.key === row.key);
    if (at >= 0) Object.assign(group.children[at], row); else group.children.push(row);
    return group;
  }

  /** The review ended (verdict, failure or the end of the turn): its spinner stops. */
  function finish(steps) {
    (steps || []).forEach((s) => { if (s && s.kind === 'review') s.running = false; });
  }

  root.LoroReviewSteps = { isReview, isGeneric, fold, finish };
  if (typeof module !== 'undefined') module.exports = root.LoroReviewSteps;
})(typeof window !== 'undefined' ? window : globalThis);
