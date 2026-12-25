// Big helper programs (LibreOffice, Calibre) that are downloaded when they are needed.

import { request, toast } from './api.js';
import { button, h, icon, PHONE, size } from './dom.js';

/**
 * A card that offers the download and shows how far it is.
 * needed(): whether the files on the page need the program. ready(): called when it arrived.
 * Returns { element, draw(), stop() }.
 */
export function engineCard(name, title, text, needed, ready) {
  const element = h('div', { class: 'contents' });
  if (PHONE) return { element, draw() {}, stop() {} };
  let status = null;
  let timer = 0;
  let alive = true;

  async function look() {
    clearTimeout(timer);
    const before = status;
    status = await request('engine_status', name) ?? status;
    if (!alive || !status) return;
    draw();
    if (before && !before.ready && status.ready) { toast(`${status.name} is ready`); ready(); }
    if (before?.running && !status.running && status.error) toast(status.error, true);
    if (!status.ready) timer = setTimeout(look, status.running ? 500 : 3000);
  }

  function draw() {
    element.replaceChildren();
    if (!status || status.ready || !needed()) return;
    const percent = Math.round(status.progress * 100);
    element.append(h('section', { class: 'card p-gutter-md flex flex-wrap items-center gap-gutter-md' },
      icon('download', 'text-headline-lg text-status-paused'),
      h('div', { class: 'flex-1 min-w-64 flex flex-col gap-gutter-xs' },
        h('span', { class: 'font-title text-title-md' }, status.running ? `${status.phase || 'Preparing'} ${status.name}… ${percent}%` : title),
        status.running ? h('div', { class: 'h-1.5 rounded-full bg-dark-surface-container-high overflow-hidden' }, h('div', { class: 'h-full bg-status-downloading', style: `width:${percent}%` }))
          : h('p', { class: `text-body-sm ${status.error ? 'text-status-error' : 'text-dark-on-surface-variant'}` }, status.error || `${text} It is downloaded once (${size(status.download)}) and takes ${size(status.disk)}. Nothing is installed in Windows, and your files never leave this computer. Without this button it is loaded when you save.`)),
      status.running ? button('Cancel', async () => { await request('engine_cancel', name); look(); })
        : button('Download Now', async () => { await request('engine_install', name); look(); }, true)));
  }

  look();
  return { element, draw, stop() { alive = false; clearTimeout(timer); } };
}

/** For the settings: what is there, and a way to remove it. */
export function engineLine(name, use) {
  const text = h('p', { class: 'flex-1 text-body-sm text-dark-on-surface-variant' }, '…');
  const action = h('div');
  async function look() {
    const status = await request('engine_status', name);
    if (!status) return;
    text.textContent = `${status.name} (${use}): ${status.running ? `is being prepared, ${Math.round(status.progress * 100)}%`
      : !status.ready ? `not there. It is downloaded when it is needed for the first time (${size(status.download)}).`
        : status.own ? `version ${status.version}, downloaded by TempestEdit. Uses about ${size(status.disk)}.`
          : 'the one installed on this computer is used.'}`;
    action.replaceChildren(...(status.own ? [button('Remove', async () => {
      if (await request('engine_remove', name) !== undefined) toast(`${status.name} removed`);
      look();
    })] : []));
  }
  look();
  return h('div', { class: 'flex items-center gap-gutter-md' }, text, action);
}
