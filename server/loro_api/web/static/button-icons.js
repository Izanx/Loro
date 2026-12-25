// Design rule: every action button carries an icon before its word, everywhere (chat, tools panel, settings, dialogs).
// Buttons drawn with LoroDialog.ui.button already have one; for the rest, this gives the icon from the button's label
// (English key or its Spanish translation), also for buttons drawn later. A button whose label is not in the list
// stays as it is: add the label here when you create a new button. `data-no-icon` opts a button out.
const LoroButtonIcons = (() => {
  const ICONS = {
    'Accept': 'check', 'Act now': 'play_arrow', 'Add': 'add', 'Add criterion': 'add', 'Add executor': 'person_add',
    'Add output to draft': 'note_add', 'All': 'select_all', 'Allow': 'check', 'Apply': 'done_all', 'Apply this one': 'done',
    'Approve': 'check_circle', 'Attach': 'attach_file', 'Back': 'arrow_back', 'Back to before this turn': 'undo',
    'Back to the previous copy': 'undo', 'Cancel': 'close', 'Change': 'swap_horiz', 'Change approach': 'alt_route',
    'Change model and effort': 'tune', 'Check again': 'refresh', 'Check now': 'refresh', 'Clear': 'clear_all',
    'Close': 'close', 'Code via Tailscale': 'qr_code_2', 'Commit': 'commit', 'Commit and push': 'upload',
    'Compact': 'compress', 'Compact now': 'compress', 'Compare': 'compare_arrows', 'Compare versions': 'compare',
    'Connect': 'link', 'Continue': 'arrow_forward', 'Continue in a new conversation': 'add_comment',
    'Continue with another agent': 'swap_horiz', 'Copy': 'content_copy', 'Create pull request': 'merge_type',
    'Delete': 'delete', 'Delete them': 'delete_sweep', 'Detect': 'search', 'Diff': 'difference', 'Disable': 'toggle_off',
    'Discard': 'delete', 'Discard all': 'delete_sweep', 'Done': 'check', 'Download': 'download', 'Duplicate': 'content_copy',
    'Edit': 'edit', 'Edit image': 'brush', 'Enable': 'toggle_on', 'Export': 'ios_share', 'Follow': 'visibility',
    'Forget this state': 'delete', 'Generate a new one': 'autorenew', 'Go': 'arrow_forward', 'Go ahead': 'play_arrow',
    'Got it': 'check', 'Hide tasks': 'visibility_off', 'History': 'history', 'Ignore': 'block', 'Import': 'file_open',
    'Install': 'download', 'Keep going': 'play_arrow', 'Keep the current file': 'description', 'Listen': 'volume_up',
    'Load more commits': 'expand_more', 'Mark «Yes»': 'check_box', 'Merge': 'merge', 'New': 'add',
    'Group into a skill': 'folder_special', 'New memory': 'add', 'New code (2 min)': 'qr_code_2', 'New copy on a branch': 'fork_right', 'New post': 'add', 'New prompt': 'add',
    'New task': 'add', 'Next': 'arrow_forward', 'No': 'close', 'Not now': 'close', 'OK': 'check',
    'Only this branch': 'alt_route', 'Open': 'open_in_new', 'Open the conversation': 'forum',
    'Open the live view': 'live_tv', 'Open the team': 'groups', 'Orchestrator': 'hub',
    'Orchestrator settings': 'settings', 'Orchestrator suggestions': 'lightbulb', 'Paste': 'content_paste',
    'Pause': 'pause', 'Read only': 'visibility', 'Refresh': 'refresh', 'Reject': 'close', 'Reject and send': 'send',
    'Remove': 'remove_circle_outline', 'Remove from the list': 'playlist_remove', 'Rename': 'drive_file_rename_outline',
    'Reply': 'reply', 'Restart server': 'restart_alt', 'Restore': 'restore', 'Restore defaults': 'restart_alt',
    'Resume': 'play_arrow', 'Retry': 'refresh', 'Review': 'rate_review', 'Revoke': 'block', 'Run now': 'play_arrow',
    'Save': 'save', 'Save as new profile': 'save_as', 'Save connection': 'save', 'Save diagnostic report': 'download', 'Save projects': 'save',
    'Search in this conversation': 'search', 'Send': 'send', 'Send to agent': 'send',
    'Set current changes aside': 'inventory_2', 'Share': 'share', 'Show all': 'unfold_more', 'Show fewer': 'unfold_less',
    'Show more': 'unfold_more', 'Show older': 'history', 'Sign out everywhere': 'logout', 'Skip': 'skip_next',
    'Start': 'play_arrow', 'Start with this contract': 'play_arrow', 'Stop': 'stop', 'Summarise here (free)': 'summarize',
    'Summarise with the agent': 'auto_awesome', 'Tell me': 'help', 'Test': 'science', 'Timeline': 'timeline',
    'Try again': 'refresh', 'Update': 'system_update_alt', 'Update now': 'system_update_alt',
    "Use a Let's Encrypt certificate": 'verified_user', 'Use backup engines': 'swap_horiz', 'Use this folder': 'folder_open',
    'View': 'visibility', 'View activity': 'list_alt', 'View and edit': 'edit', 'View detail': 'info',
    'View full screen': 'fullscreen', 'View image': 'image', 'View task': 'assignment', 'Whole diff': 'difference',
    'With another agent': 'swap_horiz', 'Wrap long lines': 'wrap_text', 'Yes': 'check',
  };
  const SKIP = '.tab, .btn-square, .btn-circle, [data-no-icon], .lo-bot-tile';
  const clean = (text) => (text || '').trim().replace(/\s+/g, ' ');
  let byLabel = null;

  function labels() {
    if (byLabel) return byLabel;
    byLabel = new Map(Object.entries(ICONS));
    if (typeof LoroI18n !== 'undefined') {
      for (const [en, icon] of Object.entries(ICONS)) {
        const es = clean(LoroI18n.t(en));
        if (es && !byLabel.has(es)) byLabel.set(es, icon);
      }
    }
    return byLabel;
  }

  function dress(button) {
    if (button.matches(SKIP) || button.querySelector('.material-symbols-outlined, img, svg')) return;
    const icon = labels().get(clean(button.textContent));
    if (!icon) return;
    const span = document.createElement('span');
    span.className = 'material-symbols-outlined text-[18px]';
    span.setAttribute('aria-hidden', 'true');
    span.textContent = icon;
    button.prepend(span);
    button.classList.add('gap-1.5');
  }

  function scan(root) {
    if (!root || root.nodeType !== Node.ELEMENT_NODE) return;
    const own = root.closest('button.btn, a.btn');
    if (own) return dress(own);
    root.querySelectorAll('button.btn, a.btn').forEach(dress);
  }

  let pending = new Set();
  let queued = false;
  function later(node) {
    if (!node) return;  // a text node already taken out of the page has no parent
    pending.add(node);
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      const nodes = pending;
      pending = new Set();
      nodes.forEach((n) => { if (n && n.isConnected) scan(n); });
    });
  }

  function start() {
    scan(document.body);
    new MutationObserver((changes) => {
      for (const change of changes) {
        if (change.type === 'childList') change.addedNodes.forEach((n) => later(n.nodeType === Node.TEXT_NODE ? n.parentElement : n));
        else if (change.target.parentElement) later(change.target.parentElement);
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();

  return { ICONS, scan };
})();
