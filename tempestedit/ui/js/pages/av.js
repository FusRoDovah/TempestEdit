// The editor that Video Tools and Audio Tools share: choose files, cut them, see a sample, save.
//
// A tool is { title, subtitle, icon, operation, picture, accepts(file), fresh(), tiles(context), format(options) }.
// tiles() returns the topics of the options (see panel.js), format() the name of the format for the button.
// Its state stays while the program runs, so switching pages loses nothing.

import { call, request, started, toast } from '../api.js';
import { arrange } from '../arrange.js';
import { actions, button, change, checkbox, empty, h, heading, icon, iconButton, PHONE, plural, select, size } from '../dom.js';
import { cropTool, tabs } from '../edits.js';
import { tilePanel } from '../panel.js';
import { browseFiles, listen, state } from '../state.js';
import { clock, parseClock, Timeline } from '../timeline.js';

export function avPage(tool) {
  let line = null; // the Timeline that is being edited
  let options = tool.fresh();
  let tile = 'format'; // the topic of the options
  const stills = new Map();

  const usable = () => state.files.filter(tool.accepts);

  /** wanted: the kind of file to work on, or 'edit' for any. If there is only one, it is opened at once. */
  function show(root, _section, _open, wanted, topic) {
    if (topic) tile = topic;
    let leave = () => {};
    let here = true;
    const go = (view) => {
      if (!here) return; // reading a file took longer than the visit; the next one shows it
      leave();
      root.replaceChildren();
      leave = view(root, go) ?? (() => {});
    };
    go(line ? editor : start);
    const files = wanted && !line ? usable().filter((file) => wanted === 'edit' || file.kind === wanted) : [];
    if (files.length === 1) open(go, files);
    return () => { here = false; leave(); call('release_player').catch(() => {}); };
  }

  async function open(go, files) {
    const opened = new Timeline();
    const problems = [];
    for (const file of files) {
      try {
        const facts = await call('media_facts', file.path);
        const problem = tool.problem(facts);
        if (problem) throw new Error(problem);
        opened.add(file, facts);
      } catch (error) {
        problems.push(`${file.name}: ${error.message}`);
      }
    }
    if (problems.length) toast(problems.length > 1 ? `${problems.length} files were skipped. ${problems[0]}` : problems[0], true);
    if (!opened.items.length) return;
    opened.history = []; // adding the files is not a step to undo
    line = opened;
    options = tool.fresh();
    go(editor);
  }

  // Choosing files ------------------------------------------------------

  function start(root, go) {
    const extra = h('div', { class: 'contents' });
    function draw() {
      const files = usable();
      root.replaceChildren(
        heading(tool.title, tool.subtitle, button('Add Files', browseFiles, !files.length)),
        files.length > 1 ? h('section', { class: 'card p-gutter-lg flex items-center justify-between gap-gutter-md' },
          h('div', { class: 'flex items-center gap-gutter-md' }, icon('layers', 'text-headline-lg status-accent-text'),
            h('div', {}, h('h2', { class: 'font-title text-title-md' }, `Join ${files.length} files`),
              h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'One after another, in the order of the list. You can cut and reorder them afterwards.'))),
          button('Join', () => open(go, files), true)) : '',
        files.length ? h('section', { class: 'grid grid-cols-1 lg:grid-cols-2 gap-gutter-md' }, files.map((file) =>
          h('button', { type: 'button', class: 'card p-gutter-md flex items-center gap-gutter-md text-left hover:!border-status-downloading/60', title: file.path, onclick: () => open(go, [file]) },
            icon(file.kind === 'video' ? 'movie' : 'music_note', 'text-headline-lg status-accent-text'),
            h('span', { class: 'flex-1 min-w-0' }, h('span', { class: 'font-title text-title-md block truncate' }, file.name),
              h('span', { class: 'caption' }, `${file.format.toUpperCase()} · ${size(file.size)}`)),
            h('span', { class: 'caption' }, 'Open')))) : '',
        extra);
      extra.replaceChildren(...(tool.extra?.(usable()) ?? []));
      if (!files.length && !extra.children.length) extra.replaceChildren(empty(tool.icon, tool.hint));
    }
    draw();
    return listen((what) => { if (what === 'files') draw(); });
  }

  // The editor ----------------------------------------------------------

  function editor(root, go) {
    let alive = true;
    let view = 'edit';
    let playing = false;
    let frame = 0;
    let loaded = null; // the clip in the player
    let seekTo = null;
    let result = null; // { url, size } or { problem }
    let stale = true;
    let creating = false;

    // Player ------------------------------------------------------------

    const player = h('video', { class: 'max-w-full max-h-full', preload: 'auto', playsinline: true });
    const note = h('p', { class: 'absolute inset-0 flex items-center justify-center text-body-md text-dark-on-surface-variant pointer-events-none', hidden: true });
    const sample = h('div', { class: 'absolute inset-0 flex flex-col items-center justify-center bg-dark-surface-container-lowest', hidden: true });
    const speaker = !tool.picture && icon('music_note', 'text-[96px] text-dark-surface-container-highest absolute');
    const viewTabs = h('div');
    const facts = h('span', { class: 'font-mono text-mono-sm tabular-nums' });
    const position = h('span', { class: 'caption tabular-nums' });
    const playButton = h('button', { type: 'button', class: 'btn btn-icon', title: 'Play or pause (Space)', 'aria-label': 'Play or pause', onclick: () => play(!playing) });
    const crop = !tool.picture ? null : cropTool(player, () => options, (final) => {
      if (crop.active && view !== 'edit') setView('edit');
      if (crop.active && !likeFirst()) { // the box belongs to the joined picture, which has the shape of the first video
        play(false);
        line.current = 0;
        seek(line.item.start);
        drawStrip();
      }
      if (final) outdated();
      drawPanel();
    });
    const shape = (item) => { const { video } = line.clipOf(item).facts; return video.width / video.height; };
    const likeFirst = () => Math.abs(shape(line.item) - shape(line.items[0])) < 0.01;
    const now = () => seekTo ?? player.currentTime;

    /** Show a time of the current part, and load its file first if necessary. */
    function seek(time) {
      const clip = line.clipOf();
      const at = Math.min(Math.max(time, 0), clip.facts.duration);
      if (crop?.active && !likeFirst()) crop.toggle(false);
      if (loaded !== clip) {
        loaded = clip;
        seekTo = at;
        note.hidden = true;
        call('media_url', clip.path).then((url) => { if (alive && loaded === clip) player.src = clip.playable ?? url; });
        drawBar();
      } else if (player.readyState >= 1) player.currentTime = at;
      else seekTo = at;
      drawTime(at);
    }

    player.addEventListener('loadedmetadata', () => {
      if (tool.picture && loaded.facts.video && !player.videoWidth) { convert(); return; } // only the sound can be read
      note.hidden = true;
      if (seekTo !== null) player.currentTime = seekTo;
      seekTo = null;
      player.playbackRate = Math.min(16, Math.max(0.0625, options.speed / 100));
      crop?.draw();
      if (playing) player.play().catch(() => {});
    });
    player.addEventListener('seeked', () => drawTime());
    player.addEventListener('ended', () => { if (playing) next(); });
    player.addEventListener('error', () => { if (player.src) convert(); });

    /** The browser cannot play this format, so a small copy is made. */
    async function convert() {
      const clip = loaded;
      if (!clip || clip.playable || clip.converting) return;
      clip.converting = true;
      seekTo ??= 0;
      note.textContent = 'Preparing this file for the player…';
      note.hidden = false;
      try {
        clip.playable = await call('media_playable', clip.path);
        if (alive && loaded === clip) player.src = clip.playable;
      } catch (error) {
        if (alive && loaded === clip) note.textContent = error.message;
      }
      clip.converting = false;
    }

    function play(on) {
      playing = on;
      cancelAnimationFrame(frame);
      playButton.replaceChildren(icon(on ? 'pause' : 'play_arrow', 'text-title-md'));
      if (!on) { player.pause(); return; }
      if (view !== 'edit') setView('edit');
      const { start, end } = line.item;
      if (now() < start - 0.05 || now() >= end - 0.05) seek(start);
      if (seekTo === null) player.play().catch(() => {});
      frame = requestAnimationFrame(follow);
    }

    function follow() {
      if (!alive || !playing) return;
      if (seekTo === null && !player.seeking) {
        drawTime();
        if (player.currentTime >= line.item.end - 0.01) next();
      }
      if (playing) frame = requestAnimationFrame(follow);
    }

    /** Go on with the next part, like in the result. */
    function next() {
      if (line.current + 1 >= line.items.length) { play(false); return; }
      const before = line.item;
      line.current += 1;
      if (line.item.clip !== before.clip || Math.abs(line.item.start - before.end) > 0.05) seek(line.item.start);
      if (seekTo === null) player.play().catch(() => {});
      drawBar();
      drawStrip();
    }

    function drawTime(at = now()) {
      const before = line.items.slice(0, line.current).reduce((sum, item) => sum + item.end - item.start, 0);
      const inside = Math.min(Math.max(at - line.item.start, 0), line.item.end - line.item.start);
      position.textContent = `${clock(at)} in file · ${clock(before + inside)} / ${clock(line.length)} in result`;
      head.style.left = `${at / line.clipOf().facts.duration * 100}%`;
    }

    // Bar with the waveform of the file and the current part ------------

    const head = h('div', { class: 'absolute inset-y-0 w-0.5 -ml-px bg-dark-on-surface pointer-events-none' });
    const wave = h('img', { class: 'absolute inset-0 w-full h-full pointer-events-none', alt: '', hidden: true });
    const handle = (side, label) => h('div', { 'data-side': side, title: label, class: 'absolute inset-y-0 w-2.5 -ml-[5px] rounded bg-status-downloading cursor-ew-resize' });
    const handles = { start: handle('start', 'Beginning of this part'), end: handle('end', 'End of this part') };
    const outside = { start: h('div', { class: 'absolute inset-y-0 left-0 bg-dark-background/75 pointer-events-none' }), end: h('div', { class: 'absolute inset-y-0 right-0 bg-dark-background/75 pointer-events-none' }) };
    const bar = h('div', { class: 'cutbar relative h-16 rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/40 touch-none cursor-pointer' },
      wave, outside.start, outside.end, head, handles.start, handles.end);

    function drawBar() {
      const clip = line.clipOf();
      const { start, end } = line.item;
      const part = (time) => `${time / clip.facts.duration * 100}%`;
      handles.start.style.left = part(start);
      handles.end.style.left = part(end);
      outside.start.style.width = part(start);
      outside.end.style.width = part(clip.facts.duration - end);
      wave.hidden = !clip.wave;
      if (clip.wave) wave.src = clip.wave;
      else if (clip.facts.audio.length && !clip.waving) {
        clip.waving = true;
        call('media_wave', clip.path).then((url) => { clip.wave = url; if (alive) drawBar(); }, () => {});
      }
    }

    bar.addEventListener('pointerdown', (event) => {
      play(false);
      const area = bar.getBoundingClientRect();
      const { side } = event.target.dataset;
      const { duration } = line.clipOf().facts;
      let first = true;
      const move = (e) => {
        const time = Math.min(1, Math.max(0, (e.clientX - area.left) / area.width)) * duration;
        if (side) {
          if (!line.trim(side, time, first)) return;
          first = false;
          drawBar();
          seek(line.item[side]);
        } else seek(time);
      };
      if (!side) move(event);
      const end = () => {
        bar.removeEventListener('pointermove', move);
        if (side && !first) edited();
      };
      bar.setPointerCapture(event.pointerId);
      bar.addEventListener('pointermove', move);
      bar.addEventListener('pointerup', end, { once: true });
      bar.addEventListener('pointercancel', end, { once: true });
      event.preventDefault();
    });

    // Parts -------------------------------------------------------------

    const strip = h('div', { class: 'flex gap-gutter-xs overflow-x-auto pb-gutter-sm pt-0.5 px-0.5', tabindex: 0, role: 'listbox', 'aria-label': 'Parts', 'aria-multiselectable': 'true' });
    const tools = h('div', { class: 'flex flex-wrap items-center gap-gutter-xs' });

    /** A small picture of the beginning of a part. */
    function still(item, place) {
      const { path } = line.clipOf(item);
      const key = `${path}|${item.start.toFixed(1)}`;
      const draw = () => place.replaceChildren(h('img', { src: stills.get(key), alt: '', draggable: 'false', class: 'w-full h-full object-contain' }));
      if (stills.has(key)) { if (stills.get(key)) draw(); return; }
      stills.set(key, '');
      call('video_still', path, item.start).then((url) => { stills.set(key, url); if (alive) drawStrip(); }, () => {});
    }

    function card(item, index) {
      const place = h('span', { class: 'w-28 h-16 rounded bg-dark-surface-container-high flex items-center justify-center overflow-hidden' }, icon(tool.icon, 'text-headline-lg text-dark-outline'));
      if (tool.picture) still(item, place);
      return h('div', { class: 'frame', role: 'option', draggable: 'true', 'data-index': index, title: `${line.clipOf(item).name}, ${clock(item.start)} to ${clock(item.end)}`,
        'aria-selected': String(line.selected.has(item.id)), 'data-current': index === line.current },
      place, h('span', { class: 'font-mono text-mono-sm text-center tabular-nums' }, `${index + 1} · ${clock(item.end - item.start)}`));
    }

    function drawStrip() {
      const left = strip.scrollLeft;
      strip.replaceChildren(...line.items.map(card));
      strip.scrollLeft = left;
      drawTools();
    }

    /** After every change to the list of parts. */
    function edited() {
      outdated();
      if (now() < line.item.start || now() > line.item.end || loaded !== line.clipOf()) seek(line.item.start);
      drawBar();
      drawTime();
      drawStrip();
      drawPanel();
      strip.children[line.current]?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }

    const act = (action) => () => { play(false); action(); edited(); };
    const remove = () => { play(false); if (line.remove()) edited(); else toast('At least one part has to stay', true); };
    const cut = (side) => () => { play(false); if (line.trim(side, now())) edited(); };
    const split = () => { play(false); if (line.split(now())) edited(); else toast('Move the marker into the part to split it', true); };

    function drawTools() {
      const undo = iconButton('undo', 'Undo (Ctrl+Z)', act(() => line.undo()));
      undo.disabled = !line.history.length;
      const time = (side, label) => {
        const field = h('input', { type: 'text', class: 'field !w-24 tabular-nums', value: clock(line.item[side]), 'aria-label': label, title: label,
          onchange: () => {
            const value = parseClock(field.value);
            if (Number.isNaN(value)) toast('Enter a time like 1:23.5', true);
            else if (line.trim(side, value)) { seek(line.item[side]); edited(); return; }
            field.value = clock(line.item[side]);
          } });
        return field;
      };
      const count = line.selected.size;
      tools.replaceChildren(
        button('Start Here', cut('start')), button('Split', split), button('End Here', cut('end')),
        h('span', { class: 'flex items-center gap-gutter-xs mx-gutter-sm' }, time('start', 'Beginning of this part'), h('span', { class: 'caption' }, 'to'), time('end', 'End of this part')),
        h('span', { class: 'flex items-center gap-gutter-xs ml-auto' },
          undo,
          iconButton('delete', 'Delete part (Del)', remove),
          iconButton('content_copy', 'Duplicate (Ctrl+D)', act(() => line.duplicate())),
          iconButton('arrow_back', 'Move left', act(() => line.shift(-1))),
          iconButton('arrow_forward', 'Move right', act(() => line.shift(1))),
          count > 0 ? button('Keep Only These', act(() => line.keep())) : ''));
    }

    const stopKeys = arrange(strip, line, {
      touched: () => play(false),
      selected: () => { if (view !== 'edit') setView('edit'); seek(line.item.start); drawBar(); drawStrip(); },
      edited,
      remove,
      key: (event) => {
        if (event.ctrlKey || event.altKey) return false;
        const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
        if (event.key === ' ' && !['BUTTON', 'SUMMARY'].includes(event.target.tagName)) play(!playing);
        else if (step && event.target.type !== 'range') { play(false); seek(now() + step * (event.shiftKey ? 5 : tool.picture ? 1 / (line.clipOf().facts.video?.fps || 25) : 0.1)); }
        else if (event.key === 'i') cut('start')();
        else if (event.key === 'o') cut('end')();
        else if (event.key === 's') split();
        else return false;
        return true;
      },
    });

    // Sample of the result ----------------------------------------------

    function setView(name) {
      view = name;
      if (name === 'result') {
        play(false);
        if (crop?.active) crop.toggle(false);
        if (stale && !creating) create();
      }
      drawView();
    }

    function drawView() {
      viewTabs.replaceChildren(tabs([['edit', 'Edit'], ['result', 'Result']], view, setView));
      sample.hidden = view !== 'result';
      playButton.disabled = view === 'result';
      const before = line.clips.length === 1 && !line.changed ? line.clips[0].size : 0;
      facts.textContent = result?.size && !stale ? `about ${size(result.size)}${before ? ` · ${change(before, result.size)}` : ''}` : '';
      if (view !== 'result') { sample.replaceChildren(); return; } // also stops its sound
      const text = (words) => h('p', { class: 'text-body-md text-dark-on-surface-variant px-gutter-lg text-center' }, words);
      if (creating) sample.replaceChildren(text('Creating a sample of the result…'));
      else if (result?.problem) sample.replaceChildren(text(result.problem));
      else if (stale) sample.replaceChildren(button('Create Sample Again', create, true));
      else {
        const shown = h('video', { src: result.url, class: 'max-w-full max-h-[88%]', autoplay: true, loop: true, controls: true });
        const fallback = async () => {
          if (result.converted) return;
          result.converted = true;
          try { shown.src = await call('media_playable', result.path); } catch (error) { sample.replaceChildren(text(error.message)); }
        };
        shown.addEventListener('error', fallback);
        shown.addEventListener('loadedmetadata', () => { if (tool.picture && !shown.videoWidth) fallback(); });
        sample.replaceChildren(shown, h('p', { class: 'caption pt-gutter-sm' }, `A short sample from ${clock(sampled)}, made with your options`));
      }
    }

    function outdated() {
      if (stale) return;
      stale = true;
      drawView();
    }

    let sampled = 0;
    async function create() {
      if (creating) return;
      creating = true;
      stale = false; // a change from here on makes it stale again
      sampled = now();
      drawView();
      try {
        result = await call('media_sample', tool.operation, line.clips[line.items[0].clip].path, { ...options, ...line.recipe() }, line.clipOf().path, sampled);
      } catch (error) {
        result = { problem: error.message };
      }
      creating = false;
      if (alive) drawView();
    }

    // Options -----------------------------------------------------------

    const panel = h('div', { class: 'card lg:col-span-5 xl:col-span-4 p-gutter-lg flex flex-col gap-gutter-md' });

    function set(key, value, redraw = false) {
      options[key] = value;
      if (key === 'speed') player.playbackRate = Math.min(16, Math.max(0.0625, value / 100));
      outdated();
      if (redraw) drawPanel();
    }

    function drawPanel() {
      const others = usable().length;
      const scrolled = document.getElementById('main').scrollTop;
      panel.replaceChildren(...[
        tilePanel(tool.tiles({ options, set, crop, facts: line.clips[line.items[0].clip].facts }), { options, base: tool.fresh(), set, tile,
          show: (name) => {
            tile = name;
            if (crop?.active) crop.toggle(false);
            drawPanel();
          } }),
        line.items.length > 1 && checkbox(`Save the ${line.items.length} parts as separate files`, options.separate, (value) => set('separate', value, true)),
        actions(h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: save }, options.separate && line.items.length > 1 ? `Save ${line.items.length} Files` : tool.format(options) ? `Save as ${tool.format(options)}` : 'Save'),
        others > 1 && h('button', { type: 'button', class: 'btn w-full', title: 'Uses the options on this side for the whole files, without your cuts', onclick: saveAll }, `Same for All ${others} Files`)),
      ].filter(Boolean));
      document.getElementById('main').scrollTop = scrolled;
    }

    async function save() {
      if (await request('submit', tool.operation, [line.clips[line.items[0].clip].path], { ...options, ...line.recipe() }) !== undefined) started('your file');
    }

    async function saveAll() {
      const files = usable().map((file) => file.path);
      if (await request('submit', tool.operation, files, options) !== undefined) started(plural(files.length, 'file'));
    }

    // Other files and facts ---------------------------------------------

    const insert = h('div');
    function drawInsert() {
      const choices = usable();
      insert.replaceChildren(select([['', PHONE ? 'Insert…' : 'Insert a file here…'], ...choices.map((file) => [file.path, file.name])], '', async (path) => {
        const file = choices.find((entry) => entry.path === path);
        if (!file) return;
        try {
          const found = await call('media_facts', file.path);
          const problem = tool.problem(found);
          if (problem) throw new Error(problem);
          line.add(file, found, true);
          line.current += 1;
        } catch (error) {
          toast(`${file.name}: ${error.message}`, true);
        }
        if (!alive) return;
        drawInsert();
        edited();
      }));
    }

    const close = () => { line = null; go(start); };
    const { video, audio, duration, bitrate } = line.clips[0].facts;
    const about = [clock(duration), tool.picture && video && `${video.width} × ${video.height}`, tool.picture && video?.fps && `${Number(video.fps.toFixed(2))} FPS`,
      tool.picture && video?.codec.toUpperCase(), audio[0] && `${audio[0].codec.toUpperCase()} ${audio[0].rate / 1000} kHz`, audio[0] && ({ 1: 'mono', 2: 'stereo' }[audio[0].channels] ?? `${audio[0].channels} channels`),
      bitrate && `${Math.round(bitrate / 1000)} kbit/s`].filter(Boolean).join(' · ');
    root.append(
      heading(line.clips.length > 1 ? plural(line.clips.length, 'file') : line.clips[0].name, line.clips.length > 1 ? clock(line.length) : about, button('Add Files', browseFiles), button('Close', close)),
      h('section', { class: 'workspace grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
        h('div', { class: 'lg:col-span-7 xl:col-span-8 flex flex-col gap-gutter-md min-w-0' },
          h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' },
            h('div', { class: 'flex items-center justify-between gap-gutter-md' }, viewTabs, facts),
            h('div', { class: `relative ${tool.picture ? 'stage h-[400px]' : 'sound h-[180px]'} rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/40 flex items-center justify-center overflow-hidden` },
              speaker, player, ...(crop ? [crop.layer] : []), note, sample),
            bar,
            h('div', { class: 'flex items-center gap-gutter-md' }, playButton, position, h('span', { class: 'ml-auto w-56' }, insert))),
          h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-sm' }, tools, strip)),
        panel));
    play(false);
    seek(line.item.start);
    drawBar();
    drawView();
    drawStrip();
    drawPanel();
    drawInsert();
    const stop = listen((what) => { if (what === 'files') { drawInsert(); drawPanel(); } });
    return () => {
      alive = false;
      cancelAnimationFrame(frame);
      player.pause();
      player.removeAttribute('src');
      player.load(); // lets go of the file
      stopKeys();
      stop();
    };
  }

  return show;
}
