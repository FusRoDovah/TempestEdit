// GIF & Animation: choose a source, edit its frames, export to any animated format.

import { call, request, toast } from '../api.js';
import { button, change, checkbox, empty, h, heading, icon, iconButton, labelled, plural, select, size } from '../dom.js';
import { colorField, cropTool, defaults, editGroups, group, number, slider, tabs } from '../edits.js';
import { Project } from '../project.js';
import { browseFiles, listen, state } from '../state.js';

const OPERATION = 'animation';
const FORMATS = [['gif', 'GIF (works everywhere)'], ['webp', 'WebP (small, modern)'], ['apng', 'APNG (lossless)'],
  ['avif', 'AVIF (smallest, slower)'], ['mp4', 'MP4 video'], ['webm', 'WebM video'],
  ['png-zip', 'All frames as PNG (ZIP)'], ['jpg-zip', 'All frames as JPG (ZIP)']];
const WITH_QUALITY = ['webp', 'avif', 'mp4', 'webm', 'jpg-zip'];
const WITH_LOOP = ['gif', 'webp', 'apng'];
const fresh = () => ({ ...defaults(), format: 'gif', quality: 80, colors: 255, dither: true, lossy: 0, speed: 100,
  every: 1, reverse: false, boomerang: false, forever: true, fade_in: 0, fade_out: 0, background: '#ffffff' });

// Kept while the program runs, so switching pages loses nothing.
let options = fresh();
let project = null;
let video = null; // the video whose part is being chosen
const seconds = (ms) => `${(ms / 1000).toFixed(2)} s`;
const usable = () => state.files.filter((file) => file.animated || file.kind === 'video');
const stills = () => state.files.filter((file) => file.operations.includes('image.convert'));

export function show(root) {
  let leave = () => {};
  let here = true;
  const go = (view, ...args) => {
    if (!here) return; // reading a file took longer than the visit; the next one shows it
    leave();
    root.replaceChildren();
    leave = view(root, go, ...args) ?? (() => {});
  };
  go(project ? editor : video ? videoPart : start);
  return () => { here = false; leave(); };
}

async function open(go, files, part) {
  const opened = new Project();
  toast(files.length > 1 ? `Reading ${files.length} files…` : `Reading ${files[0].name}…`);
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
  opened.history = []; // adding the files is not a step to undo
  project = opened;
  options = { ...fresh(), forever: opened.forever };
  go(editor);
}

// Choosing a source -----------------------------------------------------

function start(root, go) {
  const pick = (file) => {
    if (file.kind !== 'video') return open(go, [file]);
    video = file;
    return go(videoPart);
  };
  function draw() {
    const files = usable();
    const pictures = stills();
    root.replaceChildren(
      heading('GIF & Animation', 'Edit, optimize and convert GIF, WebP, APNG, AVIF and video', button('Add Files', browseFiles, !files.length && !pictures.length)),
      pictures.length > 1 ? h('section', { class: 'card p-gutter-lg flex items-center justify-between gap-gutter-md' },
        h('div', { class: 'flex items-center gap-gutter-md' }, icon('animated_images', 'text-headline-lg status-accent-text'),
          h('div', {}, h('h2', { class: 'font-title text-title-md' }, `Animation from ${pictures.length} images`),
            h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Every added image becomes one frame, in the order of the list.'))),
        button('Create', () => open(go, pictures), true)) : '',
      files.length ? h('section', { class: 'grid grid-cols-1 lg:grid-cols-2 gap-gutter-md' }, files.map((file) =>
        h('button', { type: 'button', class: 'card p-gutter-md flex items-center gap-gutter-md text-left hover:!border-status-downloading/60', title: file.path, onclick: () => pick(file) },
          icon(file.kind === 'video' ? 'movie' : 'gif_box', 'text-headline-lg status-accent-text'),
          h('span', { class: 'flex-1 min-w-0' }, h('span', { class: 'font-title text-title-md block truncate' }, file.name),
            h('span', { class: 'caption' }, `${file.format.toUpperCase()} · ${size(file.size)}`)),
          h('span', { class: 'caption' }, file.kind === 'video' ? 'Choose part' : 'Edit')))) : '',
      !files.length && pictures.length < 2 ? empty('gif_box', 'Drop an animation, a video, or several images here.') : '');
  }
  draw();
  return listen((what) => { if (what === 'files') draw(); });
}

// Choosing a part of a video --------------------------------------------

function videoPart(root, go) {
  const file = video;
  const part = { start: 0, end: 5, fps: 12 };
  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Video frame', hidden: true });
  const facts = h('p', { class: 'caption tabular-nums' });
  const controls = h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' }, h('p', { class: 'caption' }, 'Reading video…'));
  let alive = true;
  let wanted = null;
  let busy = false;

  async function still(position) {
    wanted = position;
    if (busy) return;
    busy = true;
    while (wanted !== null && alive) {
      const at = wanted;
      wanted = null;
      try {
        picture.src = await call('video_still', file.path, at);
        picture.hidden = false;
      } catch { /* there may be no picture at the very end */ }
    }
    busy = false;
  }

  function describe() {
    const length = part.end - part.start;
    facts.textContent = `${length.toFixed(2)} s · about ${Math.max(0, Math.round(length * part.fps))} frames`;
    facts.classList.toggle('text-status-paused', length * part.fps > 400);
  }

  function ready(info) {
    const end = Math.max(0.1, Math.floor(info.duration * 100) / 100);
    part.end = Math.min(5, end);
    const line = (text, key) => {
      const field = h('input', { type: 'number', step: 0.01, min: 0, max: end, class: 'field !w-28 tabular-nums', value: part[key], 'aria-label': `${text} in seconds`,
        onchange: () => update(Number(field.value)) });
      const range = h('input', { type: 'range', step: 0.01, min: 0, max: end, class: 'flex-1 accent-status-downloading', value: part[key], 'aria-label': text,
        oninput: () => update(Number(range.value)) });
      const update = (value) => {
        part[key] = Math.min(end, Math.max(0, value || 0));
        field.value = part[key];
        range.value = part[key];
        describe();
        still(key === 'end' ? Math.max(0, part.end - 0.05) : part.start);
      };
      return h('div', { class: 'flex items-center gap-gutter-md' }, h('span', { class: 'caption w-12' }, text), range, field);
    };
    controls.replaceChildren(line('START', 'start'), line('END', 'end'),
      h('div', { class: 'flex flex-wrap items-center justify-between gap-gutter-md' },
        h('div', { class: 'flex items-center gap-gutter-md' }, h('span', { class: 'caption' }, 'FRAMES PER SECOND'),
          tabs([[8, '8'], [12, '12'], [15, '15'], [24, '24'], [30, '30']], part.fps, (fps) => {
            part.fps = fps;
            controls.querySelectorAll('.tab').forEach((tab) => tab.setAttribute('aria-pressed', String(tab.textContent === String(fps))));
            describe();
          })), facts),
      h('div', { class: 'flex justify-end' }, button('Load Frames', () => open(go, [file], part), true)));
    describe();
    still(0);
  }

  root.append(heading(file.name, 'Choose the part to use', button('Back', () => { video = null; go(start); })),
    h('div', { class: 'card p-gutter-lg' }, h('div', { class: 'checkered h-[440px] rounded-lg flex items-center justify-center overflow-hidden' }, picture)), controls);
  call('video_info', file.path).then((info) => alive && ready(info), (error) => {
    if (alive) controls.replaceChildren(h('p', { class: 'text-status-error' }, error.message));
  });
  return () => { alive = false; };
}

// The editor ------------------------------------------------------------

function editor(root, go) {
  let alive = true;
  let view = 'frames';
  let playing = false;
  let timer = 0;
  let result = null; // { url, mime, size }
  let stale = true;
  let creating = false;

  const set = (key, value, redraw = false) => {
    options[key] = value;
    outdated();
    if (redraw) drawPanel();
  };

  // Player

  const picture = h('img', { class: 'max-w-full max-h-full object-contain', alt: 'Frame' });
  const film = h('div', { class: 'absolute inset-0 flex items-center justify-center', hidden: true });
  const crop = cropTool(picture, () => options, (final) => {
    if (crop.active && view !== 'frames') setView('frames');
    if (final) outdated();
    drawPanel();
  });
  const playButton = h('button', { type: 'button', class: 'btn btn-icon', title: 'Play or pause (Space)', 'aria-label': 'Play or pause', onclick: () => play(!playing) });
  const position = h('span', { class: 'caption tabular-nums' });
  const viewTabs = h('div');
  const facts = h('span', { class: 'font-mono text-mono-sm tabular-nums' });

  function play(on) {
    playing = on;
    clearTimeout(timer);
    playButton.replaceChildren(icon(on ? 'pause' : 'play_arrow', 'text-title-md'));
    if (on) timer = setTimeout(tick, project.frames[project.current].ms * 100 / options.speed);
  }

  function tick() {
    if (!alive || !playing) return;
    project.current = (project.current + 1) % project.frames.length;
    showFrame();
    timer = setTimeout(tick, Math.max(16, project.frames[project.current].ms * 100 / options.speed));
  }

  function showFrame(scroll = false) {
    const frame = project.frames[project.current];
    const url = project.picture(frame);
    picture.hidden = !url;
    if (url && picture.src !== url) picture.src = url;
    position.textContent = `${project.current + 1} / ${project.frames.length} · ${Math.round(frame.ms)} ms · ${seconds(project.length * 100 / options.speed)} in total`;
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
      if (stale && !creating) create();
    }
    drawView();
  }

  function drawView() {
    viewTabs.replaceChildren(tabs([['frames', 'Frames'], ['result', 'Result']], view, setView));
    film.hidden = view !== 'result';
    picture.classList.toggle('invisible', view === 'result');
    playButton.disabled = view === 'result';
    facts.textContent = result && !stale ? (singleSource() ? `${size(singleSource().size)} → ${size(result.size)} · ${change(singleSource().size, result.size)}` : size(result.size)) : '';
    if (view !== 'result') return;
    const note = (text) => h('p', { class: 'text-body-md text-dark-on-surface-variant px-gutter-lg text-center' }, text);
    if (creating) film.replaceChildren(note('Creating result…'));
    else if (result?.problem) film.replaceChildren(note(result.problem));
    else if (stale) film.replaceChildren(button('Create Result Again', create, true));
    else if (result.mime.startsWith('video')) film.replaceChildren(h('video', { src: result.url, class: 'max-w-full max-h-full', autoplay: true, loop: true, controls: true }));
    else if (result.url) film.replaceChildren(h('img', { src: result.url, class: 'max-w-full max-h-full object-contain', alt: 'Result' }));
    else film.replaceChildren(note(options.format.endsWith('-zip') ? 'The frames will be saved in a ZIP file.' : 'The result is too large to be shown here.'));
  }

  const singleSource = () => (project.clips.length === 1 && project.clips[0].kind === 'image'
    ? state.files.find((file) => file.path === project.clips[0].path && file.animated) : null);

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
  let anchor = 0;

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
      iconButton('swap_horiz', count > 1 ? 'Reverse selection' : 'Reverse all', act(() => project.reverse())),
      count > 0 ? button('Keep Only These', act(() => project.keep())) : '',
      h('span', { class: 'flex items-center gap-gutter-xs ml-auto' }, duration, h('span', { class: 'caption' }, 'ms'),
        button(count ? `Set for ${count}` : 'Set for All', apply)));
  }

  strip.addEventListener('click', (event) => {
    const index = Number(event.target.closest('[data-index]')?.dataset.index ?? -1);
    if (index < 0) return;
    play(false);
    const { id } = project.frames[index];
    if (event.shiftKey) {
      const [from, to] = [Math.min(anchor, index), Math.max(anchor, index)];
      project.selected = new Set(project.frames.slice(from, to + 1).map((frame) => frame.id));
    } else if (event.ctrlKey) {
      if (!project.selected.delete(id)) project.selected.add(id);
      anchor = index;
    } else {
      project.selected = new Set(project.selected.size === 1 && project.selected.has(id) ? [] : [id]);
      anchor = index;
    }
    project.current = index;
    if (view !== 'frames') setView('frames');
    drawStrip();
  });

  let target = -1;
  strip.addEventListener('dragstart', (event) => {
    const index = Number(event.target.closest?.('[data-index]')?.dataset.index);
    play(false);
    if (!project.selected.has(project.frames[index].id)) project.selected = new Set([project.frames[index].id]);
    project.current = index;
    event.dataTransfer.setData('text/plain', 'frames');
    event.dataTransfer.effectAllowed = 'move';
  });
  strip.addEventListener('dragover', (event) => {
    const over = event.target.closest('[data-index]');
    if (!over || event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    const area = over.getBoundingClientRect();
    const after = event.clientX > area.left + area.width / 2;
    target = Number(over.dataset.index) + (after ? 1 : 0);
    strip.querySelectorAll('[data-drop]').forEach((e) => e.removeAttribute('data-drop'));
    over.dataset.drop = after ? 'after' : 'before';
  });
  strip.addEventListener('dragend', () => {
    if (target >= 0) project.move(target);
    target = -1;
    edited();
  });

  function keys(event) {
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) && event.target.type !== 'range') return;
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (event.key === ' ' && event.target.tagName !== 'BUTTON' && event.target.tagName !== 'SUMMARY') play(!playing);
    else if (step && event.target.type !== 'range') {
      play(false);
      project.current = (project.current + step + project.frames.length) % project.frames.length;
      showFrame(true);
      drawTools();
    } else if (event.key === 'Delete') remove();
    else if (event.ctrlKey && event.key === 'z') act(() => project.undo())();
    else if (event.ctrlKey && event.key === 'd') act(() => project.duplicate())();
    else if (event.ctrlKey && event.key === 'a') { project.selected = new Set(project.frames.map((frame) => frame.id)); drawStrip(); }
    else if (event.key === 'Escape') { project.selected.clear(); drawStrip(); }
    else return;
    event.preventDefault();
  }
  document.addEventListener('keydown', keys);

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

  const panel = h('div', { class: 'card lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });

  function drawPanel() {
    const { format } = options;
    const others = usable().filter((file) => file.animated).length;
    const batch = others > 1 && project.clips.length === 1 && project.clips[0].kind === 'image';
    panel.replaceChildren(...[
      labelled('SAVE AS', select(FORMATS, format, (value) => set('format', value, true))),
      WITH_QUALITY.includes(format) && slider('QUALITY', options, 'quality', [10, 100], set),
      format === 'gif' && slider('COLOURS', options, 'colors', [4, 255], set, ''),
      format === 'gif' && slider('LOSSY COMPRESSION', options, 'lossy', [0, 100], set),
      format === 'gif' && checkbox('Smooth colour gradients (dithering)', options.dither, (value) => set('dither', value)),
      WITH_LOOP.includes(format) && checkbox('Repeat forever', options.forever, (value) => set('forever', value)),
      group('Speed & Order', options.speed !== 100 || options.every > 1 || options.reverse || options.boomerang,
        slider('SPEED', options, 'speed', [10, 400], (key, value) => { set(key, value); showFrame(); }),
        labelled('FRAMES', select([[1, 'Keep all'], [2, 'Every 2nd (smaller file)'], [3, 'Every 3rd'], [4, 'Every 4th']], options.every, (value) => set('every', Number(value)))),
        checkbox('Play backwards', options.reverse, (value) => set('reverse', value)),
        checkbox('Forwards, then backwards', options.boomerang, (value) => set('boomerang', value))),
      ...editGroups(options, set, crop),
      group('Fade', options.fade_in > 0 || options.fade_out > 0,
        h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, number('FADE IN (MS)', options, 'fade_in', set), number('FADE OUT (MS)', options, 'fade_out', set))),
      colorField('Background colour', options, 'background', set),
      h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: save }, 'Save'),
      batch && h('button', { type: 'button', class: 'btn w-full', title: 'Uses the options on this side, without your changes to single frames', onclick: () => saveAll() }, `Save All ${others} Animations Like This`),
    ].filter(Boolean));
  }

  async function save() {
    if (await request('submit', OPERATION, [project.clips[0].path], { ...options, ...project.recipe() }) !== undefined) toast('Queued');
  }

  async function saveAll() {
    const files = usable().filter((file) => file.animated).map((file) => file.path);
    if (await request('submit', OPERATION, files, options) !== undefined) toast(`${plural(files.length, 'animation')} queued`);
  }

  // Inserting other files

  const others = () => state.files.filter((file) => file.operations.includes(OPERATION) && file.kind === 'image');
  const insert = h('div');
  function drawInsert() {
    const choices = others();
    insert.replaceChildren(select([['', choices.length ? 'Insert a file here…' : 'Add images to insert them'], ...choices.map((file) => [file.path, file.name])], '', async (path) => {
      const file = choices.find((entry) => entry.path === path);
      if (!file) return;
      try { await project.add(file, {}, true); } catch (error) { toast(error.message, true); }
      if (!alive) return;
      drawInsert();
      drawPanel();
      edited();
    }));
  }

  const close = () => {
    project.closed = true;
    project = null;
    go(video ? videoPart : start);
  };
  const name = project.clips.length > 1 ? plural(project.clips.length, 'file') : project.clips[0].name;
  root.append(
    heading(name, `${project.width} × ${project.height} px`, button('Add Files', browseFiles), button('Close', close)),
    h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
      h('div', { class: 'lg:col-span-8 flex flex-col gap-gutter-md min-w-0' },
        h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
          h('div', { class: 'flex items-center justify-between gap-gutter-md' }, viewTabs, facts),
          h('div', { class: 'relative checkered h-[400px] rounded-lg border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden' }, picture, crop.layer, film),
          h('div', { class: 'flex items-center gap-gutter-md' }, playButton, position, h('span', { class: 'ml-auto w-56' }, insert))),
        h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' }, tools, strip)),
      panel));
  play(false);
  drawView();
  drawPanel();
  drawInsert();
  drawStrip();
  const stop = listen((what) => { if (what === 'files') { drawInsert(); drawPanel(); } });
  return () => {
    alive = false;
    clearTimeout(timer);
    document.removeEventListener('keydown', keys);
    stop();
    if (project) project.onpictures = () => {};
  };
}
