// File Conversion: one place for all kinds of files. Shows only what is possible for the chosen one.

import { call, request, started } from '../api.js';
import { KINDS, SECTIONS } from '../catalog.js';
import { actions, button, empty, h, heading, icon, plural, size } from '../dom.js';
import { tabs } from '../edits.js';
import { engineCard } from '../engine.js';
import { browseFiles, listen, removeFiles, state } from '../state.js';
import { fileRow, viewer, workplace } from '../viewer.js';

const QUALITY = {
  picture: ['Quality', [['small', 'Small file'], ['normal', 'Normal'], ['best', 'Best']]],
  video: ['Quality', [['small', 'Small file'], ['normal', 'Normal'], ['best', 'Best'], ['copy', 'Without conversion']]],
  sound: ['Quality', [['small', 'Small file'], ['normal', 'Normal'], ['best', 'Best']]],
  animation: ['Quality', [['small', 'Small file'], ['normal', 'Normal'], ['best', 'Best']]],
  archive: ['Compression', [['best', 'Fast'], ['normal', 'Normal'], ['small', 'Smallest file']]],
};
const SEEN = ['image', 'pdf', 'document', 'ebook']; // kinds with a preview
const UNSEEN = ['mp4', 'webm', 'mov', 'frames', 'epub', 'azw3', 'mobi', 'fb2']; // results without one, or only with much work
const PAGES = { image: 'image', pdf: 'pdf', document: 'document', ebook: 'ebook', video: 'video', audio: 'audio', archive: 'archive', subtitle: 'video' };

// Kept while the program runs.
let selected = null;
let quality = 'normal';
const wanted = {}; // kind of file -> target that was chosen last

const usable = () => state.files.filter((file) => file.targets.length);
const note = (text, style = 'text-dark-on-surface-variant') => h('p', { class: `text-body-sm ${style}` }, text);
const kindOf = (file) => (file.animated ? 'animation' : file.kind);

export function show(root, section, open, wantedKind) {
  if (wantedKind) selected = usable().find((file) => kindOf(file) === wantedKind)?.path ?? selected;
  let leave = () => {};
  let needs = ''; // the helper program for what is chosen now
  const top = h('div', { class: 'contents' });
  const body = h('div', { class: 'contents' });
  const engines = {
    calibre: engineCard('calibre', 'This needs Calibre', 'The free ebook program reads and writes Kindle and FB2 files.', () => needs === 'calibre', () => draw()),
    office: engineCard('office', 'This needs LibreOffice', 'The free office suite converts Office documents.', () => needs === 'office', () => draw()),
  };

  function draw() {
    const files = usable();
    top.replaceChildren(heading(section.title, files.length ? `${plural(files.length, 'file')} · ${size(files.reduce((sum, file) => sum + file.size, 0))}` : 'Images, animations, video, audio, PDF, documents, ebooks and archives',
      files.length > 0 && button('Clear', () => removeFiles(files.map((file) => file.path))),
      button('Add Files', browseFiles, !files.length)));
    leave();
    leave = () => {};
    body.replaceChildren();
    needs = '';
    if (files.length) {
      if (!files.some((file) => file.path === selected)) selected = files[0].path;
      leave = view(files);
    } else body.append(empty('transform', state.files.length ? 'The files you added cannot be converted. Archive Tools can pack them.' : 'Drop any files here to see what they can become.'));
    Object.values(engines).forEach((engine) => engine.draw());
  }

  function view(files) {
    const file = files.find((entry) => entry.path === selected);
    const kind = kindOf(file);
    const panel = h('div', { class: 'card lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md' });
    let alive = true;
    let possible = file.targets;
    const current = () => {
      if (!possible.includes(wanted[kind])) wanted[kind] = possible[0];
      return wanted[kind];
    };

    const seen = SEEN.includes(file.kind) && file.kind !== 'archive';
    const preview = seen && viewer({ file, compare: true, program: 'the helper program', load: (side, page) => {
      if (side === 'result' && UNSEEN.includes(current())) throw new Error('There is no preview for this format.');
      return call('conversion_view', file.path, current(), quality, side, page);
    } });

    async function look() {
      const target = current();
      const found = target ? await request('conversion_program', file.path, target) : '';
      if (!alive || target !== current()) return;
      needs = found ?? '';
      Object.values(engines).forEach((engine) => engine.draw());
    }
    const changed = () => {
      drawPanel();
      look();
      if (preview && preview.side() === 'result') preview.later();
    };

    async function start(chosen) {
      if (await request('convert', chosen.map((entry) => entry.path), current(), quality) !== undefined) started(plural(chosen.length, 'file'));
    }

    function drawPanel() {
      const target = current();
      if (!target) { panel.replaceChildren(note('There is nothing in this file that could be converted.')); return; }
      const about = state.conversions[target];
      const groups = [...new Set(possible.map((name) => state.conversions[name].group))];
      const [title, choices] = QUALITY[about.quality] ?? [];
      const shown = choices && (choices.some(([key]) => key === quality) ? quality : (quality = 'normal'));
      const fitting = files.filter((entry) => entry.targets.includes(target));
      const page = SECTIONS.find((entry) => entry.id === (file.animated ? 'gif' : PAGES[file.kind]));
      panel.replaceChildren(...[
        h('h2', { class: 'font-title text-title-md truncate', title: file.path }, `Convert ${file.name} to`),
        ...groups.map((group) => h('div', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'caption' }, group),
          tabs(possible.filter((name) => state.conversions[name].group === group).map((name) => [name, state.conversions[name].label]), target, (name) => { wanted[kind] = name; changed(); }))),
        choices && h('div', { class: 'flex flex-col gap-gutter-xs border-t border-dark-outline-variant/40 pt-gutter-md' }, h('span', { class: 'caption' }, title),
          tabs(choices, shown, (value) => { quality = value; changed(); })),
        about.hint && note(about.hint),
        quality === 'copy' && about.quality === 'video' && note('Fast and without any loss, but it only works if the new format can hold the picture and sound of this video.'),
        file.kind === 'video' && about.group === 'Animation' && note('The whole video is used. To choose a part of it, open GIF & Animation.'),
        file.kind === 'pdf' && !['Image', 'Ebook'].includes(about.group) && target !== 'txt' && note('The text is put together again from the positions of the letters, so check the result.'),
        actions(h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: () => start([file]) }, `Convert to ${about.label}`),
        fitting.length > 1 && h('button', { type: 'button', class: 'btn w-full', onclick: () => start(fitting) }, `Convert All ${fitting.length} Files That Can Be ${about.label}`),
        page && h('button', { type: 'button', class: 'btn w-full', onclick: () => open(page.id, ['document', 'ebook', 'archive', 'pdf'].includes(page.id) ? 'convert' : undefined) }, `More Options in ${page.title}`)),
      ].filter(Boolean));
    }

    const rows = files.slice(0, 200).map((entry) => fileRow(entry, KINDS[entry.kind], entry.path === selected, () => { selected = entry.path; draw(); }));
    body.append(workplace(preview ? preview.element : h('div', { class: 'card p-gutter-xl flex flex-col items-center gap-gutter-md' },
      icon(KINDS[file.kind], 'text-display-lg status-accent-text'), h('p', { class: 'text-body-md text-center break-all' }, file.name),
      h('p', { class: 'caption' }, `${file.format.toUpperCase()} · ${size(file.size)}`)), rows, panel));
    drawPanel();
    look();
    if (['video', 'audio'].includes(file.kind)) { // not every video has sound or subtitles
      request('conversion_targets', file.path).then((found) => { if (alive && found) { possible = found; drawPanel(); } });
    }
    return () => { alive = false; if (preview) preview.stop(); };
  }

  root.append(top, engines.calibre.element, engines.office.element, body);
  draw();
  const stop = listen((what) => { if (what === 'files') draw(); });
  return () => { leave(); stop(); Object.values(engines).forEach((engine) => engine.stop()); call('document_stop'); };
}
