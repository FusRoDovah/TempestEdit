// Screen Recorder: what to record, and what to do with the recording.

import { call, request, toast } from '../api.js';
import { button, checkbox, h, heading, icon, labelled, select, size } from '../dom.js';
import { cropTool, tabs } from '../edits.js';
import { state } from '../state.js';
import { use } from './gif.js';

const WAIT = 3; // seconds until it begins
const LENGTHS = [[5, '5 seconds'], [10, '10 seconds'], [30, '30 seconds'], [60, '1 minute'], [300, '5 minutes'], [900, '15 minutes'], [0, 'Until I stop it']];
const hint = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);

const options = { what: 'screen', screen: 0, window: 0, crop: [0.25, 0.25, 0.75, 0.75], fps: 30, seconds: 0, mouse: true, system: true, microphone: false };

export function show(root, section, open) {
  let alive = true;
  let sources = { screens: [], windows: [], sound: {} };
  let picture = null; // what was on the monitor: { url, width, height }
  let timer = 0;
  let left = 0;
  const image = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Monitor', hidden: true, onload: () => drawView() });
  const area = cropTool(image, () => options, () => drawView());
  const note = h('div', { class: 'flex flex-col items-center gap-gutter-md text-center px-gutter-lg' });
  const caption = h('span', { class: 'caption tabular-nums' });
  const panel = h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });
  const finished = h('div', { class: 'contents' });

  async function refresh() {
    sources = await request('record_sources') ?? sources;
    if (options.screen >= sources.screens.length) options.screen = 0;
    if (!sources.windows.some((entry) => entry.id === options.window)) options.window = sources.windows[0]?.id ?? 0;
    if (alive) draw();
  }

  async function look() {
    picture = await request('record_look', options.screen) ?? picture;
    if (!alive || !picture) return;
    image.src = picture.url;
    draw();
  }

  function drawView() {
    const choosing = options.what === 'area' && picture;
    image.hidden = !choosing;
    note.hidden = Boolean(choosing);
    area.active = Boolean(choosing);
    area.draw();
    const screen = sources.screens[options.screen];
    const shown = options.what === 'window' ? sources.windows.find((entry) => entry.id === options.window) : screen;
    const [l, t, r, b] = options.crop;
    caption.textContent = !shown ? '' : options.what === 'area' ? `${Math.round((r - l) * screen.width)} × ${Math.round((b - t) * screen.height)} px` : `${shown.width} × ${shown.height} px`;
    const texts = { screen: ['desktop_windows', 'Everything on this monitor is recorded.'],
      window: ['select_window', 'The place where the window is at the beginning is recorded. Do not move it, and keep it in front.'],
      area: ['crop', 'Take a picture of the monitor, then draw the area on it. TempestEdit hides itself for a moment.'] };
    const [name, text] = texts[options.what];
    note.replaceChildren(icon(name, 'text-display-lg text-dark-outline'), hint(text), ...(options.what === 'area' ? [button('Choose the Area', look, true)] : []));
  }

  function draw() {
    const set = (key, value, redraw = false) => { options[key] = value; if (redraw) draw(); };
    const waiting = left > 0;
    const monitors = sources.screens.map((entry, index) => [index, `Monitor ${index + 1} (${entry.width} × ${entry.height})${index ? '' : ', main'}`]);
    const start = button(waiting ? `Starts in ${left}… (click to cancel)` : 'Start Recording', waiting ? cancel : begin, true);
    start.disabled = !waiting && ((options.what === 'area' && !picture) || (options.what === 'window' && !options.window));
    panel.replaceChildren(...[
      tabs([['screen', 'Monitor'], ['window', 'Window'], ['area', 'Area']], options.what, (key) => { set('what', key, true); if (key === 'window') refresh(); }),
      options.what !== 'window' && monitors.length > 1 && labelled('Monitor', select(monitors, options.screen, (value) => { picture = null; set('screen', Number(value), true); })),
      options.what === 'window' && (sources.windows.length ? labelled('Window', select(sources.windows.map((entry) => [entry.id, entry.title.slice(0, 80)]), options.window, (value) => set('window', Number(value), true)))
        : hint('No other window is open.')),
      options.what === 'window' && button('Look for Windows Again', refresh),
      options.what === 'area' && picture && button('New Picture of the Monitor', look),
      labelled('Frames per second', select([[10, '10 (for GIFs)'], [15, '15 (for GIFs)'], [20, '20'], [25, '25'], [30, '30 (normal)'], [60, '60 (very smooth)']], options.fps, (value) => set('fps', Number(value)))),
      labelled('Length', select(LENGTHS, options.seconds, (value) => set('seconds', Number(value)))),
      checkbox('Show the mouse', options.mouse, (value) => set('mouse', value)),
      sources.sound.system && checkbox('Record what the computer plays', options.system, (value) => set('system', value)),
      sources.sound.microphone && checkbox('Record the microphone', options.microphone, (value) => set('microphone', value)),
      start,
      hint('TempestEdit hides itself while it records. To stop, press Ctrl + Alt + R or open it again from the taskbar. A recording can be up to 60 minutes long.'),
      sources.sound.microphone && hint('The microphone is the one chosen in the sound settings of Windows.'),
    ].filter(Boolean));
    drawView();
  }

  function cancel() {
    clearInterval(timer);
    left = 0;
    draw();
  }

  function begin() {
    left = WAIT;
    draw();
    timer = setInterval(async () => {
      left -= 1;
      if (left > 0) { draw(); return; }
      cancel();
      const { crop, ...wanted } = options;
      await request('record_start', { ...wanted, area: crop, microphone: wanted.microphone && Boolean(sources.sound.microphone) });
    }, 1000);
  }

  async function drawFinished() {
    const file = state.recording;
    if (!file) return;
    let url;
    try { url = await call('media_url', file.path); } catch (error) { toast(error.message, true); return; }
    if (!alive) return;
    finished.replaceChildren(h('section', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
      h('div', { class: 'flex flex-wrap items-center gap-gutter-sm' },
        h('div', { class: 'flex-1 min-w-0' }, h('h2', { class: 'font-title text-title-md truncate' }, file.name), h('span', { class: 'caption' }, `Saved · ${size(file.size)}`)),
        button('Make a GIF', () => { use(file); open('gif'); }, true),
        button('Edit Video', () => open('video')),
        button('Show in Folder', () => request('show_file', file.path))),
      h('video', { src: url, class: 'w-full max-h-[420px] rounded-lg bg-black', controls: true })));
  }

  root.append(heading('Screen Recorder', 'Record a monitor, a window or a part of the screen, as a video or GIF'), finished,
    h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
      h('div', { class: 'card lg:col-span-8 p-gutter-lg flex flex-col gap-gutter-md' },
        h('div', { class: 'flex justify-end' }, caption),
        h('div', { class: 'relative h-[420px] rounded-lg border border-dark-outline-variant/40 bg-dark-surface-container-low flex items-center justify-center overflow-hidden' }, image, area.layer, note)),
      panel));
  draw();
  refresh();
  drawFinished();
  return () => { alive = false; clearInterval(timer); call('release_player').catch(() => {}); };
}
