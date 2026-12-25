// Start, navigation and the regular look at what the jobs are doing.

import { call, request, toast } from './api.js';
import { SECTIONS } from './catalog.js';
import { h, icon, PHONE } from './dom.js';
import * as archive from './pages/archive.js';
import * as audio from './pages/audio.js';
import * as batch from './pages/batch.js';
import * as convert from './pages/convert.js';
import * as documentPage from './pages/document.js';
import * as ebook from './pages/ebook.js';
import * as historyPage from './pages/history.js';
import * as gif from './pages/gif.js';
import * as home from './pages/home.js';
import * as image from './pages/image.js';
import * as pdf from './pages/pdf.js';
import * as planned from './pages/planned.js';
import * as record from './pages/record.js';
import * as settings from './pages/settings.js';
import * as video from './pages/video.js';
import { lookQuietly } from './update.js';
import { tempestLook } from './tempest.js';
import { addFiles, changed, listen, state } from './state.js';

const PAGES = { home, image, gif, pdf, video, audio, document: documentPage, ebook, archive, record, convert, batch, history: historyPage, settings };
const $ = (id) => document.getElementById(id);
let current = null;
let leave = () => {};

/** Every page has show(root, section, open, part, topic) and may return a function that cleans up.
    `topic` is the topic of options to begin with, see catalog.js. */
export function open(id, part, topic) {
  if (id === current) return;
  current = id;
  state.page = id;
  leave();
  const page = $('page');
  page.replaceChildren();
  $('main').scrollTop = 0;
  const section = SECTIONS.find((entry) => entry.id === id);
  leave = (PAGES[id] ?? planned).show(page, section, open, part, topic) ?? (() => {});
  drawNavigation();
}

function drawNavigation() {
  const active = state.jobs.filter((job) => ['queued', 'running'].includes(job.state)).length;
  const focused = document.activeElement?.dataset?.page;
  // On the phone the tools are opened from Home.
  const shown = PHONE ? SECTIONS.filter((section) => section.id === 'home' || section.area === 'Activity') : SECTIONS;
  const here = shown.some((section) => section.id === current) ? current : 'home';
  $('nav').replaceChildren(...shown.flatMap((section, index) => [!PHONE && section.area && section.area !== SECTIONS[index - 1].area
    && h('span', { class: 'px-gutter-md pt-gutter-md pb-gutter-xs text-label-sm text-dark-outline' }, section.area), h('button', {
    type: 'button',
    'data-page': section.id,
    'aria-current': section.id === here ? 'page' : null,
    onclick: () => open(section.id),
    class: 'flex items-center gap-gutter-sm px-gutter-md py-1.5 rounded-pill text-left transition-colors duration-state-change '
      + (section.id === here ? 'bg-dark-secondary-container text-dark-on-secondary-container'
        : 'hover:bg-dark-surface-container hover:text-dark-on-surface '
          + (!PAGES[section.id] ? 'text-dark-outline' : 'text-dark-on-surface-variant')),
  }, icon(section.icon, 'text-headline-md'),
  h('span', { class: 'text-label-lg flex-1 truncate' }, section.label ?? section.title),
  !PAGES[section.id] && h('span', { class: 'font-mono text-mono-sm text-dark-outline' }, 'soon'),
  section.id === 'batch' && active > 0
    && h('span', { class: 'font-mono text-mono-sm status-accent-text' }, String(active)))]).filter(Boolean));
  if (focused) $('nav').querySelector(`[data-page="${focused}"]`)?.focus();
}

function drawOutput() {
  const beside = state.settings.output_mode === 'beside';
  const text = beside ? 'Next to the original' : state.settings.output_dir;
  $('output-path').textContent = text;
  $('output-path').title = text;
  $('output-card').disabled = beside;
}

// Redrawing between press and release of the mouse would swallow the click.
let pressed = false;
document.addEventListener('pointerdown', () => { pressed = true; }, true);
for (const name of ['pointerup', 'pointercancel']) {
  document.addEventListener(name, () => setTimeout(() => { pressed = false; }), true);
}

let previous = '';
async function poll() {
  try {
    const { jobs, events } = await call('snapshot');
    const text = JSON.stringify(jobs);
    if (text !== previous && !pressed) {
      previous = text;
      state.jobs = jobs;
      const busy = jobs.some((job) => ['queued', 'running'].includes(job.state));
      $('app-shell').dataset.busy = String(busy);
      changed('jobs');
    }
    for (const event of events) {
      if (event.kind === 'recorded') {
        addFiles(event);
        state.recording = event.files[0];
        if (current === 'record') { leave(); current = null; }
        open('record');
      } else if (event.kind === 'files') {
        addFiles(event);
        // Files dropped on a page that has no use for them are sorted on the start page.
        if (event.page && PAGES[event.page]) open(event.page);
        else if (!['home', 'image', 'gif', 'pdf', 'video', 'audio', 'document', 'ebook', 'archive', 'convert'].includes(current)) open('home');
      } else {
        toast(event.text, event.kind === 'error', event.job && (event.kind === 'success'
          ? { label: PHONE ? 'Open' : 'Show in Folder', run: () => request('show_output', event.job) }
          : current !== 'batch' && { label: 'See What Happened', run: () => open('batch') }));
      }
    }
  } finally {
    setTimeout(poll, 300);
  }
}

// The drop itself is handled by Python, which alone gets the full paths.
let depth = 0;
const dragging = (value) => { $('app-shell').dataset.drag = String(value); };
document.addEventListener('dragenter', (event) => {
  if (event.dataTransfer?.types.includes('Files')) { depth += 1; dragging(true); }
});
document.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) dragging(false); });
document.addEventListener('dragover', (event) => event.preventDefault());
document.addEventListener('drop', (event) => { event.preventDefault(); depth = 0; dragging(false); }, true);

$('output-card').addEventListener('click', () => request('open_output_dir'));
listen((what) => {
  if (what === 'settings') { drawOutput(); tempestLook(state.settings); }
  if (what === 'jobs') drawNavigation();
});

const boot = await call('boot');
Object.assign(state, { settings: boot.settings, choices: boot.choices, ranges: boot.ranges, defaults: boot.defaults, targets: boot.targets, bookTargets: boot.book_targets, archiveTargets: boot.archive_targets, conversions: boot.conversions, missing: boot.missing ?? [] });
tempestLook(state.settings);
/** The back key of the phone: from a tool to Home, and from there out of the app. */
window.appBack = () => { if (current === 'home') return false; open('home'); return true; };
$('version').textContent = `v${boot.version} · local`;
state.version = boot.version;
drawOutput();
open('home');
poll();
lookQuietly();
