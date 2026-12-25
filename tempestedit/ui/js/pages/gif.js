// GIF & Animation: choose a source, edit its frames, export to any animated format.

import { call, request, started, toast } from '../api.js';
import { arrange } from '../arrange.js';
import { brushTool } from '../brush.js';
import { actions, button, change, h, heading, icon, iconButton, PHONE, plural, select, size } from '../dom.js';
import { cropTool, defaults, tabs } from '../edits.js';
import { keeper } from '../effects.js';
import { engineCard } from '../engine.js';
import { isLayers, layerTool, tileOf } from '../overlay.js';
import { Project } from '../project.js';
import { browseFiles, listen, state } from '../state.js';
import { optionPanel, saveText } from './gif_options.js';
import { join, moving, start, still, videoPart } from './gif_sources.js';

const OPERATION = 'animation';
const VIEWS = { editor, start, join, still, videoPart };
const THUMBNAIL = 480; // longest side of the small pictures, see core/previews.py
// These change when or how frames are written, not what a single frame looks like.
const NOT_VISIBLE = ['format', 'quality', 'colors', 'dither', 'palette', 'lossy', 'full', 'dedupe', 'dedupe_fuzz', 'speed', 'total_ms', 'every',
  'reverse', 'boomerang', 'boomerang_ends', 'repeat', 'hold', 'loops', 'fade_in', 'fade_out', 'crossfade', 'crossfade_steps', 'crossfade_loop',
  'sheet_columns', 'sheet_gap', 'sheet_edge', 'bitmap', 'bit_order', 'threshold', 'motion_amount', 'motion_rounds', 'motion_frames', 'motion_ms'];
const fresh = () => ({ ...state.defaults[OPERATION], ...defaults(), layers: [] });
const look = (options) => JSON.stringify(Object.entries(options).filter(([key]) => !NOT_VISIBLE.includes(key)));

// Kept while the program runs, so switching pages loses nothing.
let options = null;
let project = null;
let source = null; // the video or image whose use is being chosen
let tile = 'format'; // the topic of the options
let wish = 'format'; // the options to begin with, chosen on the start page
const seconds = (ms) => `${(ms / 1000).toFixed(2)} s`;

/** Offer this file on the next visit, unless an animation is being edited. */
export function use(file) {
  if (!project) source = file;
}

export function show(root, _section, _open, wanted) {
  // wanted: 'video' to make a GIF from one, or the options to begin with
  const only = (files) => (!project && files.length === 1 ? files[0] : null);
  const direct = wanted && wanted !== 'video' ? only(state.files.filter((file) => file.animated)) : null;
  if (wanted === 'video') source = only(state.files.filter((file) => file.kind === 'video')) ?? source;
  else if (wanted) tile = wanted;
  wish = wanted && wanted !== 'video' ? wanted : 'format';
  let leave = () => {};
  let here = true;
  const go = (name) => {
    if (!here) return; // reading a file took longer than the visit; the next one shows it
    if (name === 'start') source = null;
    leave();
    root.replaceChildren();
    leave = VIEWS[name](root, { go, source, pick, open: (...args) => open(go, ...args) }) ?? (() => {});
  };
  const pick = (file) => {
    if (file.animated) { open(go, [file]); return; }
    source = file;
    go(origin());
  };
  go(project ? 'editor' : direct ? 'start' : origin());
  if (direct) pick(direct); // there is nothing to choose
  return () => { here = false; leave(); };
}

const origin = () => (!source ? 'start' : source.kind === 'video' ? 'videoPart' : 'still');

async function open(go, files, part, more = {}) {
  toast(files.length > 1 ? `Reading ${files.length} files…` : `Reading ${files[0].name}…`);
  const opened = new Project();
  const problems = [];
  for (const file of files) {
    try {
      await opened.add(file, part);
    } catch (error) {
      problems.push(`${file.name}: ${error.message}`);
    }
  }
  if (problems.length) toast(problems.length > 1 ? `${problems.length} files were skipped. ${problems[0]}` : problems[0], true);
  if (!opened.frames.length) return;
  if (opened.damaged) toast(`This file is damaged. ${plural(opened.frames.length, 'frame')} could be read; save them to repair it`, true);
  opened.history = []; // adding the files is not a step to undo
  project = opened;
  options = { ...fresh(), loops: opened.loops, ...more };
  tile = more.motion ? 'motion' : wish;
  go('editor');
}

// The editor ------------------------------------------------------------

function editor(root, { go }) {
  let alive = true;
  let view = 'frames';
  let playing = false;
  let timer = 0;
  let result = null; // { url, mime, size }
  let stale = true;
  let creating = false;
  let live = null; // the current frame with all changes: { id, url, width, boxes }
  let rendering = false;
  let again = false;
  const unchanged = look(fresh());
  const layers = { layers: options.layers, selected: options.layers.length - 1, frames: 1,
    selection: () => {
      const places = project.frames.flatMap((frame, index) => (project.selected.has(frame.id) ? [index + 1] : []));
      return places.length ? [places[0], places.at(-1)] : null;
    } };

  const set = (key, value, redraw = false) => {
    options[key] = value;
    outdated();
    showFrame();
    render();
    if (redraw) drawPanel();
  };
  const painted = (strokes) => {
    layers.layers[layers.selected].strokes = strokes;
    layersChanged(true);
  };
  const layersChanged = (redraw) => {
    outdated();
    render();
    if (redraw) {
      drawPanel();
      handles.draw();
      brush.draw();
    }
    engine.draw();
  };

  // Player

  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Frame', onload: () => fit() });
  const note = h('p', { class: 'absolute inset-x-0 bottom-0 p-gutter-sm text-center text-body-sm text-status-error bg-dark-surface-container-low/90', hidden: true });
  const film = h('div', { class: 'absolute inset-0 flex items-center justify-center', hidden: true });
  const crop = cropTool(picture, () => options, (final) => {
    if (crop.active) protect.active = false;
    if (crop.active && view !== 'frames') setView('frames');
    if (final) outdated();
    drawPanel();
    showFrame();
    render();
  });
  const handles = layerTool(picture, layers, (redraw) => {
    if (redraw) tile = tileOf(layers.layers[layers.selected]);
    layersChanged(redraw);
  });
  const protect = keeper(() => options, () => brush, (final) => {
    if (protect.active && crop.active) crop.toggle(false);
    if (protect.active && view !== 'frames') setView('frames');
    if (protect.active) play(false);
    if (final) outdated();
    drawPanel();
    showFrame();
    render();
    brush.draw();
  });
  const brush = brushTool(picture, () => {
    if (view !== 'frames' || playing || crop.active) return null;
    if (protect.active) return protect.target();
    const layer = isLayers(tile) && layers.layers[layers.selected];
    return layer?.kind === 'paint' ? { strokes: layer.strokes, set: painted } : null;
  });
  layers.brush = brush;
  const engine = engineCard('lama', 'Removing objects needs an AI model', 'Until it is there, the preview only continues the colours around the object.',
    () => options.layers.some((layer) => layer.method === 'remove'), () => { outdated(); render(); });
  const playButton = h('button', { type: 'button', class: 'btn btn-icon', title: 'Play or pause (Space)', 'aria-label': 'Play or pause', onclick: () => play(!playing) });
  const position = h('span', { class: 'caption tabular-nums' });
  const viewTabs = h('div');
  const facts = h('span', { class: 'font-mono text-mono-sm tabular-nums' });

  const changed = () => look(options) !== unchanged || ['sticker', 'doorbell'].includes(options.format);
  /** A single picture with a motion becomes several frames. */
  const fullLength = () => (project.frames.length === 1 && options.motion !== 'none' ? options.motion_frames * options.motion_ms : project.length);
  /** How long a frame is shown with the speed or total length that is set. */
  const pace = (frame) => (Number(options.total_ms) ? frame.ms * Number(options.total_ms) / project.length : frame.ms * 100 / options.speed);

  /** The picture keeps its size on the screen, whether it is a thumbnail or the changed frame. */
  function fit() {
    const area = picture.parentElement;
    if (!area || !picture.naturalWidth) return;
    const { naturalWidth: width, naturalHeight: height } = picture;
    const real = live?.url === picture.src ? live.width / width : Math.max(1, Math.max(project.width, project.height) / THUMBNAIL);
    const scale = Math.min(real, area.clientWidth / width, area.clientHeight / height);
    Object.assign(picture.style, { width: `${width * scale}px`, height: `${height * scale}px` });
  }

  const still = () => !playing && !crop.active && !protect.active && view === 'frames';

  /** Draw the current frame with all changes. Only one at a time; the last change wins. */
  async function render() {
    if (!still() || !changed()) {
      live = null;
      note.hidden = true;
      handles.draw([]);
      showFrame();
      brush.draw();
      return;
    }
    again = true;
    if (rendering) return;
    rendering = true;
    while (again && alive && still() && changed()) {
      again = false;
      const frame = project.frames[project.current];
      // Layers are arranged on the picture itself, without borders and the like around it.
      const around = !isLayers(tile) || !options.layers.length;
      try {
        const made = await call('animation_frame', project.clips[0].path, { ...options, ...project.recipe() }, project.current, around);
        if (!alive || !still() || !changed() || project.frames[project.current]?.id !== frame.id) continue;
        live = { ...made, id: frame.id };
        note.hidden = true;
        showFrame();
        handles.draw(made.boxes);
        if (!again) brush.settled();
      } catch (error) {
        note.textContent = error.message;
        note.hidden = false;
      }
    }
    rendering = false;
  }

  function play(on) {
    const turned = playing !== on;
    playing = on;
    if (turned) render();
    clearTimeout(timer);
    playButton.replaceChildren(icon(on ? 'pause' : 'play_arrow', 'text-title-md'));
    if (on) timer = setTimeout(tick, pace(project.frames[project.current]));
  }

  function tick() {
    if (!alive || !playing) return;
    project.current = (project.current + (options.reverse ? project.frames.length - 1 : 1)) % project.frames.length;
    showFrame();
    timer = setTimeout(tick, Math.max(16, pace(project.frames[project.current])));
  }

  function showFrame(scroll = false) {
    const frame = project.frames[project.current];
    const url = live?.id === frame.id ? live.url : project.picture(frame);
    picture.hidden = !url;
    if (url && picture.src !== url) picture.src = url;
    position.textContent = `${project.current + 1} / ${project.frames.length} · ${Math.round(frame.ms)} ms · ${seconds(Number(options.total_ms) || fullLength() * 100 / options.speed)} in total${playing && changed() ? ' · the result shows all changes' : ''}`;
    strip.querySelector('[data-current]')?.removeAttribute('data-current');
    const card = strip.children[project.current];
    card?.setAttribute('data-current', '');
    if (scroll) card?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  function setView(name) {
    view = name;
    if (name === 'result') {
      play(false);
      if (crop.active) crop.toggle(false);
      protect.active = false;
      if (stale && !creating) create();
    }
    if (name === 'facts') {
      play(false);
      if (crop.active) crop.toggle(false);
      protect.active = false;
      showFacts();
    }
    drawView();
    render();
  }

  function drawView() {
    viewTabs.replaceChildren(tabs([['frames', 'Frames'], ['result', 'Result'], ...(singleSource()?.format === 'gif' ? [['facts', 'File Details']] : [])], view, setView));
    film.hidden = view === 'frames';
    picture.classList.toggle('invisible', view !== 'frames');
    playButton.disabled = view !== 'frames';
    facts.textContent = result && !stale ? (singleSource() ? `${size(singleSource().size)} → ${size(result.size)} · ${change(singleSource().size, result.size)}` : size(result.size)) : '';
    if (view !== 'result') return;
    const message = (text) => h('p', { class: 'text-body-md text-dark-on-surface-variant px-gutter-lg text-center' }, text);
    if (creating) film.replaceChildren(message('Creating result…'));
    else if (result?.problem) film.replaceChildren(message(result.problem));
    else if (stale) film.replaceChildren(button('Create Result Again', create, true));
    else if (result.mime.startsWith('video')) film.replaceChildren(h('video', { src: result.url, class: 'max-w-full max-h-full', autoplay: true, loop: true, controls: true }));
    else if (result.url) film.replaceChildren(h('img', { src: result.url, class: 'max-w-full max-h-full object-contain', alt: 'Result' }));
    else film.replaceChildren(message(options.format.endsWith('-zip') ? 'The frames will be saved in a ZIP file.' : options.format === 'c-array' ? 'The result is a text file with source code.' : 'The result is too large to be shown here.'));
  }

  const singleSource = () => (project.clips.length === 1 && project.clips[0].kind === 'image' && !project.clips[0].join && !project.clips[0].grid
    ? state.files.find((file) => file.path === project.clips[0].path && file.animated) : null);

  async function showFacts() {
    const message = (text) => h('p', { class: 'text-body-md text-dark-on-surface-variant' }, text);
    film.replaceChildren(message('Reading…'));
    let content;
    try {
      content = factsTable(await call('gif_facts', singleSource().path));
    } catch (error) {
      content = message(error.message);
    }
    if (alive && view === 'facts') film.replaceChildren(content);
  }

  function outdated() {
    if (stale) return;
    stale = true;
    drawView();
  }

  async function create() {
    if (creating) return;
    creating = true;
    stale = false; // a change from here on makes it stale again
    drawView();
    try {
      result = await call('animation_result', project.clips[0].path, { ...options, ...project.recipe() });
    } catch (error) {
      result = { problem: error.message, url: '', mime: '', size: 0 };
    }
    creating = false;
    if (alive) drawView();
  }

  // Timeline

  const strip = h('div', { class: 'flex gap-gutter-xs overflow-x-auto pb-gutter-sm pt-0.5 px-0.5', tabindex: 0, role: 'listbox', 'aria-label': 'Frames', 'aria-multiselectable': 'true' });
  const tools = h('div', { class: 'flex flex-wrap items-center gap-gutter-xs' });

  function card(frame, index) {
    const url = project.picture(frame);
    return h('div', { class: 'frame', role: 'option', draggable: 'true', 'data-index': index, 'aria-selected': String(project.selected.has(frame.id)) },
      url ? h('img', { src: url, alt: '', draggable: 'false', class: 'w-20 h-16 object-contain checkered rounded' })
        : h('span', { class: 'w-20 h-16 rounded bg-dark-surface-container-high block' }),
      h('span', { class: 'font-mono text-mono-sm text-center tabular-nums' }, `${index + 1} · ${Math.round(frame.ms)}`));
  }

  function drawStrip() {
    const left = strip.scrollLeft;
    strip.replaceChildren(...project.frames.map(card));
    strip.scrollLeft = left;
    showFrame();
    drawTools();
  }

  /** After every change to the list of frames. */
  function edited() {
    outdated();
    drawStrip();
    render();
    drawPanel();
    strip.children[project.current]?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (playing) play(true);
  }

  const act = (action) => () => { action(); edited(); };
  const remove = () => { if (project.remove()) edited(); else toast('At least one frame has to stay', true); };

  function drawTools() {
    const count = project.selected.size;
    const duration = h('input', { type: 'number', min: 10, max: 60000, step: 10, class: 'field !w-24 tabular-nums', 'aria-label': 'Duration in milliseconds',
      value: Math.round(project.frames[project.current].ms) });
    const apply = () => {
      const ms = Number(duration.value);
      if (ms >= 10 && ms <= 60000) act(() => project.duration(ms))();
      else toast('Enter 10 to 60000 milliseconds', true);
    };
    duration.addEventListener('keydown', (event) => { if (event.key === 'Enter') apply(); });
    const undo = iconButton('undo', 'Undo (Ctrl+Z)', act(() => project.undo()));
    undo.disabled = !project.history.length;
    tools.replaceChildren(
      undo,
      iconButton('delete', 'Delete (Del)', remove),
      iconButton('content_copy', 'Duplicate (Ctrl+D)', act(() => project.duplicate())),
      iconButton('arrow_back', 'Move left', act(() => project.shift(-1))),
      iconButton('arrow_forward', 'Move right', act(() => project.shift(1))),
      button(count > 1 ? 'Reverse Selection' : 'Reverse', act(() => project.reverse())),
      button(count > 1 ? 'Shuffle Selection' : 'Shuffle', act(() => project.shuffle())),
      button('Select…', chooseRange),
      count > 0 ? button('Keep Only These', act(() => project.keep())) : '',
      h('span', { class: 'flex items-center gap-gutter-xs ml-auto' }, duration, h('span', { class: 'caption' }, 'ms'),
        button(count ? `Set for ${count}` : 'Set for All', apply)));
  }

  // Selecting by number or time, to cut long animations without scrolling

  const range = h('div', { class: 'flex flex-wrap items-center gap-gutter-sm', hidden: true });
  function chooseRange() {
    range.hidden = !range.hidden;
    const values = { time: false, from: 1, to: project.frames.length, every: 1 };
    const field = (text, key, step) => h('label', { class: 'flex items-center gap-gutter-xs' }, h('span', { class: 'caption' }, text),
      h('input', { type: 'number', min: 0, step, class: 'field !w-24 tabular-nums', value: values[key], oninput: (event) => { values[key] = Number(event.target.value); } }));
    const draw = () => range.replaceChildren(
      tabs([[false, 'Frames'], [true, 'Seconds']], values.time, (time) => {
        Object.assign(values, time ? { time, from: 0, to: Math.ceil(project.length / 10) / 100 } : { time, from: 1, to: project.frames.length });
        draw();
      }),
      field('From', 'from', values.time ? 0.01 : 1), field('To', 'to', values.time ? 0.01 : 1), field('Every', 'every', 1),
      button('Select', () => {
        const [from, to] = values.time ? project.between(values.from * 1000, values.to * 1000) : [values.from, values.to];
        project.pick(Math.max(1, Math.round(from)), to, Math.max(1, Math.round(values.every)));
        if (!project.selected.size) { toast('There are no frames in this range', true); return; }
        project.current = project.frames.findIndex((frame) => project.selected.has(frame.id));
        drawStrip();
        showFrame(true);
        render();
      }, true));
    draw();
  }

  const stopKeys = arrange(strip, project, {
    touched: () => play(false),
    selected: () => {
      if (view !== 'frames') setView('frames');
      drawStrip();
      render();
      if (isLayers(tile)) drawPanel();
    },
    edited,
    remove,
    key: (event) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (event.key === ' ' && event.target.tagName !== 'BUTTON' && event.target.tagName !== 'SUMMARY') play(!playing);
      else if (step && event.target.type !== 'range') {
        play(false);
        project.current = (project.current + step + project.frames.length) % project.frames.length;
        showFrame(true);
        drawTools();
        render();
      } else return false;
      return true;
    },
  });

  // Pictures arrive in portions; only the affected cards are filled in.
  project.onpictures = (clip) => {
    if (clip.problem) { toast(clip.problem, true); return; }
    project.frames.forEach((frame, index) => {
      const place = strip.children[index]?.firstChild;
      if (place?.tagName === 'SPAN' && project.picture(frame)) strip.children[index].replaceWith(card(frame, index));
    });
    showFrame();
  };

  // Options

  const panel = h('div', { class: 'card lg:col-span-5 xl:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });

  function drawPanel() {
    const others = moving().filter((file) => file.animated).length;
    layers.frames = project.frames.length;
    const page = document.getElementById('main');
    const scrolled = page.scrollTop;
    panel.replaceChildren(
      optionPanel({ options, set, crop, protect, still: project.frames.length === 1, layers, layersChanged, tile,
        show: (name) => {
          tile = name;
          if (crop.active) crop.toggle(false);
          protect.active = false;
          drawPanel();
          render();
          brush.draw();
        } }),
      actions(h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: save }, saveText(options)),
      others > 1 && singleSource() ? h('button', { type: 'button', class: 'btn w-full', title: 'Uses the options on this side, without your changes to single frames', onclick: () => saveAll() }, `Save All ${others} Animations Like This`) : ''));
    page.scrollTop = scrolled;
  }

  async function save() {
    if (await request('submit', OPERATION, [project.clips[0].path], { ...options, ...project.recipe() }) !== undefined) started('your file');
  }

  async function saveAll() {
    const files = moving().filter((file) => file.animated).map((file) => file.path);
    if (await request('submit', OPERATION, files, options) !== undefined) started(plural(files.length, 'animation'));
  }

  // Inserting other files

  const others = () => state.files.filter((file) => file.operations.includes(OPERATION) && file.kind === 'image');
  const insert = h('div');
  function drawInsert() {
    const choices = others();
    insert.replaceChildren(select([['', choices.length ? (PHONE ? 'Insert…' : 'Insert or replace…') : 'Add images to insert them'],
      ...choices.map((file, index) => [`behind:${index}`, `Insert ${file.name}`]), ...choices.map((file, index) => [`replace:${index}`, `Replace frames by ${file.name}`])], '', async (value) => {
      const [place, index] = value.split(':');
      const file = choices[index];
      if (!file) return;
      try { await project.add(file, {}, place); } catch (error) { toast(error.message, true); }
      if (!alive) return;
      drawInsert();
      drawPanel();
      edited();
    }));
  }

  const close = () => {
    project.closed = true;
    project = null;
    go(origin());
  };
  const name = project.clips.length > 1 ? plural(project.clips.length, 'file') : project.clips[0].name;
  root.append(
    heading(name, `${project.width} × ${project.height} px`, button('Add Files', browseFiles), button('Close', close)),
    engine.element,
    h('section', { class: 'workspace grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
      h('div', { class: 'lg:col-span-7 xl:col-span-8 flex flex-col gap-gutter-md min-w-0 lg:sticky lg:top-0' },
        h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
          h('div', { class: 'flex items-center justify-between gap-gutter-md' }, viewTabs, facts),
          h('div', { class: 'stage relative checkered h-[400px] rounded-lg border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden' }, picture, handles.layer, crop.layer, brush.layer, note, film),
          h('div', { class: 'flex items-center gap-gutter-md' }, playButton, position, h('span', { class: 'ml-auto w-56' }, insert))),
        h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' }, tools, range, strip)),
      panel));
  play(false);
  drawView();
  drawPanel();
  drawInsert();
  drawStrip();
  render();
  const resized = new ResizeObserver(fit);
  resized.observe(picture.parentElement);
  const stop = listen((what) => { if (what === 'files') { drawInsert(); drawPanel(); } });
  return () => {
    alive = false;
    clearTimeout(timer);
    stopKeys();
    resized.disconnect();
    engine.stop();
    stop();
    if (project) project.onpictures = () => {};
  };
}

/** How a GIF file is built. */
function factsTable(facts) {
  const line = (name, value) => h('div', { class: 'flex justify-between gap-gutter-md' }, h('span', { class: 'caption' }, name),
    h('span', { class: 'font-mono text-mono-sm tabular-nums text-right' }, value));
  const columns = ['#', 'ms', 'Size', 'Position', 'Bytes', 'Own colours', 'Transparent', 'Afterwards'];
  const cells = (frame, index) => [index + 1, frame.ms, `${frame.width} × ${frame.height}`, `${frame.x}, ${frame.y}`, size(frame.size),
    frame.colors || '–', frame.transparent ? 'yes' : '–', frame.disposal];
  return h('div', { class: 'w-full h-full overflow-y-auto bg-dark-surface-container-low p-gutter-lg flex flex-col gap-gutter-md' },
    facts.damaged && h('p', { class: 'text-status-error text-body-sm' }, 'The file is damaged or ends too early. Saving it here repairs it.'),
    h('div', { class: 'grid grid-cols-2 gap-gutter-sm' },
      line('Version', `GIF${facts.version}`), line('Size', `${facts.width} × ${facts.height} px`),
      line('File', size(facts.size)), line('Frames', facts.count),
      line('Length', seconds(facts.length)), line('Average', facts.length ? `${(facts.count * 1000 / facts.length).toFixed(1)} fps` : '–'),
      line('Plays', facts.plays === 0 ? 'forever' : `${facts.plays} ×`), line('Shared colours', facts.colors.length || 'none')),
    facts.comments.length > 0 && h('p', { class: 'text-body-sm' }, `Comment: ${facts.comments.join(' · ')}`),
    facts.colors.length > 0 && h('div', { class: 'flex flex-wrap' }, facts.colors.map((color) => h('span', { class: 'w-4 h-4', title: color, style: `background:${color}` }))),
    h('table', { class: 'w-full font-mono text-mono-sm tabular-nums text-left' },
      h('thead', {}, h('tr', {}, columns.map((name) => h('th', { class: 'caption' }, name)))),
      h('tbody', {}, facts.frames.map((frame, index) => h('tr', { class: 'border-t border-dark-outline-variant/40' }, cells(frame, index).map((value) => h('td', {}, String(value))))))));
}
