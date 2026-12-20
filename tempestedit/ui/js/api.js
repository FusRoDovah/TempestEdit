// Calls into Python, and the message in the lower right corner.

const $ = (id) => document.getElementById(id);
let timer = 0;

export function toast(text, failed = false) {
  $('toast-text').textContent = text;
  $('toast-icon').textContent = failed ? 'error' : 'check_circle';
  $('toast-icon').classList.toggle('text-status-error', failed);
  $('toast-icon').classList.toggle('text-status-complete', !failed);
  $('toast').classList.toggle('border-status-error', failed);
  $('toast').classList.toggle('border-status-complete', !failed);
  $('toast').hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => { $('toast').hidden = true; }, failed ? 8000 : 4000);
}

const ready = new Promise((resolve) => {
  if (window.pywebview?.api?.boot) resolve();
  else window.addEventListener('pywebviewready', () => resolve(), { once: true });
});

export async function call(name, ...args) {
  await ready;
  const reply = await window.pywebview.api[name](...args);
  if (!reply.ok) throw new Error(reply.error);
  return reply.data;
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch { // the window did not have the focus
    const field = document.createElement('textarea');
    field.value = text;
    document.body.append(field);
    field.select();
    document.execCommand('copy');
    field.remove();
  }
  toast('Copied');
}

/** Like call(), but shows the problem to the user and returns undefined. */
export async function request(name, ...args) {
  try {
    return await call(name, ...args);
  } catch (error) {
    toast(error.message, true);
    return undefined;
  }
}
