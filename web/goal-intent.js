function goalIntent(phase, event) {
  if (typeof phase !== 'string' || typeof event !== 'string') return null;
  if (!['edit', 'checking', 'ready', 'saving'].includes(phase)) return null;
  if (phase !== 'saving' && (event === 'input' || event === 'cancel')) return 'edit';
  if (phase === 'edit' && event === 'preview') return 'checking';
  if (phase === 'checking' && event === 'ok') return 'ready';
  if (phase === 'ready' && event === 'confirm') return 'saving';
  if (phase === 'saving' && event === 'ok') return 'edit';
  if ((phase === 'checking' || phase === 'saving') && event === 'error') return 'edit';
  return null;
}
