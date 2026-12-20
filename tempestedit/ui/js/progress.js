// The small window for work that was started in the menu of Explorer. Closes by itself if all went well.

import { call } from './api.js';
import { button, h, plural, size } from './dom.js';

const $ = (id) => document.getElementById(id);
const STAY = 4000; // ms
let finished = 0; // when everything was done
let drawn = '';

function buttons(active, jobs) {
  const done = jobs.find((job) => job.done > 0);
  return active ? [button('Open TempestEdit', () => call('open_app')), button('Cancel', () => call('cancel'))]
    : [done && button('Show in Explorer', async () => { await call('show', done.id); call('close'); }, true), button('Close', () => call('close'))].filter(Boolean);
}

async function poll() {
  try {
    const { jobs, problems, installing } = await call('progress');
    const active = jobs.some((job) => ['queued', 'running'].includes(job.state));
    const items = jobs.flatMap((job) => job.items);
    const errors = [...problems, ...items.filter((item) => item.state === 'failed').map((item) => `${item.name}: ${item.error}`)];
    const done = items.filter((item) => item.state === 'done').length;
    const progress = jobs.length ? jobs.reduce((sum, job) => sum + job.progress, 0) / jobs.length : 1;
    const latest = jobs.find((job) => job.state === 'running') ?? jobs[0];
    $('bar').style.width = `${Math.round(progress * 100)}%`;
    $('title').textContent = active ? `${latest.title} · ${latest.summary}` : errors.length ? (done ? `${done} of ${plural(items.length + problems.length, 'file')} finished` : 'This did not work')
      : items.some((item) => item.state === 'cancelled') ? 'Cancelled' : `${plural(done, 'file')} finished`;
    const text = installing ? `${installing.phase} ${installing.name}, ${Math.round(installing.progress * 100)}%. This only happens once (${size(installing.download)}).`
      : active ? (latest.items.length === 1 ? latest.items[0].name : `${latest.items.filter((item) => !['queued', 'running'].includes(item.state)).length} of ${latest.items.length} files`) : '';
    $('text').replaceChildren(...[text && h('p', {}, text), ...errors.map((error) => h('p', { class: 'text-status-error' }, error))].filter(Boolean));
    const shown = `${active} ${jobs.map((job) => job.id)} ${done > 0}`;
    if (shown !== drawn) { drawn = shown; $('actions').replaceChildren(...buttons(active, jobs)); }
    finished = active || errors.length ? 0 : finished || Date.now();
    if (finished && Date.now() - finished > STAY && !document.querySelector('main:hover')) { await call('close'); return; }
  } finally {
    setTimeout(poll, 300);
  }
}
poll();
