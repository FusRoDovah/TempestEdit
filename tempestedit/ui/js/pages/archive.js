// Archive Tools: pack files and folders, look into archives and unpack them, convert.

import { call, request, toast } from '../api.js';
import { button, checkbox, empty, h, heading, icon, iconButton, labelled, plural, select, size } from '../dom.js';
import { number, tabs } from '../edits.js';
import { browseFiles, browseFolder, listen, removeFiles, state } from '../state.js';
import { children, matching } from '../tree.js';
import { fileRow } from '../viewer.js';
import { passwordField } from './pdf_files.js';

const TABS = [['create', 'Create'], ['extract', 'Open & Extract'], ['convert', 'Convert']];
const NAMES = { zip: 'ZIP (opens everywhere)', '7z': '7Z (smallest)', tar: 'TAR (without compression)', 'tar.gz': 'TAR.GZ', 'tar.bz2': 'TAR.BZ2',
  'tar.xz': 'TAR.XZ', gz: 'GZ (single files)', bz2: 'BZ2 (single files)', xz: 'XZ (single files)' };
const ONE_FILE = ['gz', 'bz2', 'xz'];
const PROTECTED = ['zip', '7z'];
const SHOWN = 500;

// Kept while the program runs, so switching pages loses nothing.
let tab = 'create';
let selected = null;
const create = { format: 'zip', level: 'normal', name: '', password: '', hide_names: false, part: '' };
const convert = { format: '7z', level: 'normal', new_password: '', hide_names: false };
const passwords = {}; // path -> password, only in memory
const left = new Set(); // entries that are not packed

const note = (text, style = 'text-dark-on-surface-variant') => h('p', { class: `text-body-sm ${style}` }, text);
const archives = () => state.files.filter((file) => file.operations.includes('archive.extract'));

/** What can be packed: added folders as a whole, and single files. */
function entries() {
  const found = new Map();
  for (const file of state.files) {
    const path = file.folder || file.path;
    if (!found.has(path)) found.set(path, { path, name: path.split(/[\\/]/).filter(Boolean).pop(), folder: Boolean(file.folder), files: [], size: 0 });
    const entry = found.get(path);
    entry.files.push(file);
    entry.size += file.size;
  }
  return [...found.values()];
}

async function start(operation, paths, options, done) {
  if (await request('submit', operation, paths, options) !== undefined) toast(done);
}

/** Archives whose password is known use their own, all others the one that was entered last. */
async function extractAll(files, password) {
  const groups = new Map();
  for (const { path } of files) {
    const key = passwords[path] ?? password;
    groups.set(key, [...(groups.get(key) ?? []), path]);
  }
  for (const [key, paths] of groups) await start('archive.extract', paths, { password: key }, `${plural(files.length, 'archive')} queued`);
}

export function show(root, section, open, wanted) {
  if (wanted) tab = wanted;
  let leave = () => {};
  const top = h('div', { class: 'contents' });
  const body = h('div', { class: 'contents' });

  function draw() {
    const count = state.files.length;
    top.replaceChildren(
      heading('Archive Tools', count ? `${plural(count, 'file')} · ${size(state.files.reduce((sum, file) => sum + file.size, 0))}` : 'ZIP, 7Z, TAR, GZ, BZ2, XZ, and opens RAR, ZST, CAB, ISO and more',
        count > 0 && button('Clear', () => removeFiles(state.files.map((file) => file.path))),
        button('Add Folder', browseFolder), button('Add Files', browseFiles, !count)),
      tabs(TABS, tab, (chosen) => { tab = chosen; draw(); }));
    leave();
    leave = () => {};
    body.replaceChildren();
    if (tab === 'create' ? !count : !archives().length) {
      body.append(empty('folder_zip', tab === 'create' ? 'Drop files and folders here to pack them.' : 'Drop archives here.'));
      return;
    }
    leave = { create: drawCreate, extract: drawExtract, convert: drawConvert }[tab]() ?? (() => {});
  }

  const columns = (leftSide, panel) => body.append(h('section', { class: 'grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start' },
    h('div', { class: 'lg:col-span-7 flex flex-col gap-gutter-md min-w-0' }, leftSide), panel));
  const panelCard = () => h('div', { class: 'card lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md' });

  /** Format, strength and password are the same for new and converted archives. */
  const packing = (options, secret, redraw) => [
    labelled('FORMAT', select(state.archiveTargets.map((name) => [name, NAMES[name]]), options.format, (value) => { options.format = value; redraw(); })),
    options.format !== 'tar' && h('div', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'caption' }, 'COMPRESSION'),
      tabs([...(PROTECTED.includes(options.format) ? [['store', 'None']] : []), ['fast', 'Fast'], ['normal', 'Normal'], ['best', 'Best']], options.level, (value) => { options.level = value; redraw(); })),
    PROTECTED.includes(options.format) && passwordField(secret === 'password' ? 'PASSWORD (OPTIONAL)' : 'NEW PASSWORD (OPTIONAL)', options, secret),
    options.format === '7z' && checkbox('Also hide the file names (with a password)', options.hide_names, (value) => { options.hide_names = value; }),
    options.format === 'zip' && note('With a password, the content is encrypted with AES-256. Windows Explorer may not open such ZIP files; 7-Zip, WinRAR and TempestEdit do.'),
  ];
  const tidy = (options) => ({ ...options, level: options.level === 'store' && !PROTECTED.includes(options.format) ? 'normal' : options.level });

  function drawCreate() {
    const all = entries();
    const chosen = () => all.filter((entry) => !left.has(entry.path));
    const panel = panelCard();
    const without = [...state.without];
    function drawPanel() {
      const given = chosen();
      const one = ONE_FILE.includes(create.format);
      const files = given.filter((entry) => !entry.folder);
      const each = one ? files : given;
      const options = () => ({ ...tidy(create), part: PROTECTED.includes(create.format) ? create.part : '', without });
      panel.replaceChildren(...[
        ...packing(create, 'password', drawPanel),
        !one && labelled('NAME', h('input', { type: 'text', class: 'field', value: create.name, placeholder: given.length === 1 ? 'Like the file or folder' : 'Like the folder of the files', oninput: (event) => { create.name = event.target.value; } })),
        PROTECTED.includes(create.format) && number('SPLIT INTO PARTS OF (MB)', create, 'part', (key, value) => { create[key] = value; }, 'Do not split'),
        one && note(`${create.format.toUpperCase()} contains one file, without a folder. For folders and several files there is TAR.${create.format.toUpperCase()}.`),
        !one && h('button', { type: 'button', class: 'btn btn-primary w-full', disabled: !given.length,
          onclick: () => start('archive.create', [given[0].path], { ...options(), sources: given.map((entry) => entry.path) }, 'Archive queued') }, given.length > 1 ? `Pack ${given.length} Entries into One Archive` : 'Create Archive'),
        (one || each.length > 1) && h('button', { type: 'button', class: `btn w-full ${one ? 'btn-primary' : ''}`, disabled: !each.length,
          onclick: () => start('archive.create', each.map((entry) => entry.path), { ...options(), name: '' }, `${plural(each.length, 'archive')} queued`) }, one ? `Compress ${plural(each.length, 'File')}` : 'One Archive for Each'),
      ].filter(Boolean));
    }
    columns(h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-xs max-h-[640px] overflow-y-auto' },
      all.slice(0, SHOWN).map((entry) => h('div', { class: 'flex items-center gap-gutter-sm p-gutter-sm rounded-lg bg-dark-surface-container-low' },
        h('input', { type: 'checkbox', class: 'check', checked: !left.has(entry.path), 'aria-label': `Pack ${entry.name}`,
          onchange: (event) => { if (event.target.checked) left.delete(entry.path); else left.add(entry.path); drawPanel(); } }),
        icon(entry.folder ? 'folder_open' : 'draft', `text-headline-md ${entry.folder ? 'status-accent-text' : 'text-dark-outline'}`),
        h('span', { class: 'flex-1 min-w-0 truncate text-body-sm', title: entry.path }, entry.name),
        h('span', { class: 'caption tabular-nums' }, `${entry.folder ? `${plural(entry.files.length, 'file')} · ` : ''}${size(entry.size)}`),
        iconButton('close', `Remove ${entry.name}`, () => removeFiles(entry.files.map((file) => file.path))))),
      all.length > SHOWN && h('p', { class: 'caption p-gutter-sm' }, `and ${all.length - SHOWN} more`)), panel);
    drawPanel();
  }

  /** The list of archives; choosing another one draws the page again. */
  function archiveList(files) {
    if (!files.some((file) => file.path === selected)) selected = files[0].path;
    return h('div', { class: 'card p-gutter-md flex flex-col gap-gutter-xs max-h-64 overflow-y-auto' },
      files.map((entry) => fileRow(entry, 'folder_zip', entry.path === selected, () => { selected = entry.path; draw(); })));
  }

  function drawExtract() {
    const files = archives();
    const list = archiveList(files);
    const file = files.find((entry) => entry.path === selected);
    const panel = panelCard();
    const browser = h('div', { class: 'card p-gutter-lg flex flex-col gap-gutter-md' });
    const picked = new Set();
    let alive = true;
    let found = null; // what is in the archive, { locked } or { problem }
    let place = ''; // the folder that is shown
    let query = '';
    let checking = false;

    async function load() {
      try {
        found = await call('archive_list', file.path, passwords[file.path] ?? '');
      } catch (error) {
        found = { problem: error.message };
      }
      if (alive) { drawBrowser(); drawPanel(); }
    }

    const rows = h('div', { class: 'flex flex-col gap-gutter-xs h-[440px] overflow-y-auto pr-gutter-xs' });
    function drawRows() {
      const shown = query ? matching(found.entries, query) : children(found.entries, place);
      const inside = (path) => [...picked].some((entry) => path.startsWith(`${entry}\\`));
      rows.replaceChildren(...[...shown.slice(0, SHOWN).map((entry) => h('div', { class: 'flex items-center gap-gutter-sm px-gutter-sm rounded-lg bg-dark-surface-container-low' },
        h('input', { type: 'checkbox', class: 'check', checked: picked.has(entry.path) || inside(entry.path), disabled: inside(entry.path), 'aria-label': `Choose ${entry.name}`,
          onchange: (event) => {
            if (event.target.checked) {
              for (const path of picked) if (path.startsWith(`${entry.path}\\`)) picked.delete(path);
              picked.add(entry.path);
            } else picked.delete(entry.path);
            drawPanel();
          } }),
        h('button', { type: 'button', class: 'flex-1 min-w-0 flex items-center gap-gutter-sm py-gutter-sm text-left', title: entry.path, onclick: (event) => {
          if (!entry.folder) { event.currentTarget.previousElementSibling.click(); return; }
          place = entry.path; query = ''; drawBrowser();
        } },
          icon(entry.folder ? 'folder_open' : 'draft', `text-headline-md ${entry.folder ? 'status-accent-text' : 'text-dark-outline'}`),
          h('span', { class: 'flex-1 truncate text-body-sm' }, query ? entry.path : entry.name),
          entry.encrypted && icon('lock', 'text-title-md text-status-paused'),
          h('span', { class: 'caption tabular-nums' }, entry.folder ? `${plural(entry.files, 'file')} · ${size(entry.size)}` : `${entry.modified} · ${size(entry.size)}`)))),
      shown.length > SHOWN && h('p', { class: 'caption p-gutter-sm' }, `and ${shown.length - SHOWN} more. Search to find them`),
      !shown.length && note(query ? 'Nothing found' : 'This archive is empty.')].filter(Boolean));
    }

    function drawBrowser() {
      if (!found) { browser.replaceChildren(note('Reading…')); return; }
      if (found.problem) { browser.replaceChildren(note(found.problem, 'text-status-error')); return; }
      if (found.locked) {
        browser.replaceChildren(h('div', { class: 'flex items-center gap-gutter-md' }, icon('lock', 'text-headline-lg text-status-paused'), note('The names of the files are hidden. Enter the password to see them.')));
        return;
      }
      const steps = place ? place.split('\\') : [];
      const go = (target) => () => { place = target; query = ''; drawBrowser(); };
      browser.replaceChildren(
        h('div', { class: 'flex items-center gap-gutter-md' },
          h('div', { class: 'flex-1 min-w-0 flex flex-wrap items-center gap-gutter-xs text-body-sm' },
            h('button', { type: 'button', class: 'tab', 'aria-pressed': String(!place), onclick: go('') }, file.name),
            steps.map((name, index) => h('button', { type: 'button', class: 'tab', 'aria-pressed': String(index === steps.length - 1), onclick: go(steps.slice(0, index + 1).join('\\')) }, name))),
          h('input', { type: 'search', class: 'field !w-48', placeholder: 'Search', 'aria-label': 'Search in the archive', value: query, oninput: (event) => { query = event.target.value; drawRows(); } })),
        rows);
      drawRows();
    }

    function drawPanel() {
      const password = passwords[file.path] ?? '';
      const ready = found && !found.problem && !found.locked;
      const holder = { password };
      const closed = found?.locked || found?.encrypted;
      const others = files.filter((entry) => entry.path !== file.path);
      panel.replaceChildren(...[
        ready && h('p', { class: 'caption' }, [file.format.toUpperCase(), plural(found.files, 'file'), found.folders > 0 && plural(found.folders, 'folder'), `unpacked ${size(found.size)}`, found.method].filter(Boolean).join(' · ')),
        ready && found.comment && note(found.comment),
        ready && found.links > 0 && note(`${plural(found.links, 'link')} inside. Links to files in the archive become copies, others are left out.`),
        ready && found.more > 0 && note(`Only the first ${found.entries.length} entries are shown.`),
        closed && h('form', { class: 'flex flex-col gap-gutter-sm', onsubmit: (event) => { event.preventDefault(); passwords[file.path] = holder.password; load(); } },
          passwordField('PASSWORD', holder, 'password'), found.locked && note(found.locked, password ? 'text-status-error' : 'text-status-paused'),
          h('button', { type: 'submit', class: 'btn' }, found.locked ? 'Open' : 'Use Password')),
        ready && h('button', { type: 'button', class: 'btn btn-primary w-full',
          onclick: () => start('archive.extract', [file.path], { password: holder.password, wanted: [...picked] }, 'Archive queued') }, picked.size ? `Extract ${picked.size} Chosen` : 'Extract All'),
        others.length > 0 && h('button', { type: 'button', class: 'btn w-full',
          onclick: () => extractAll(files, holder.password) }, `Extract All ${files.length} Archives`),
        ready && h('button', { type: 'button', class: 'btn w-full', disabled: checking, onclick: async () => {
          checking = true; drawPanel();
          const path = file.path;
          if (await request('archive_check', path, holder.password) !== undefined) toast(`${file.name} has no errors`);
          checking = false; if (alive) drawPanel();
        } }, checking ? 'Checking…' : 'Check for Errors'),
        note('Every archive gets its own folder. Existing files are never overwritten.'),
      ].filter(Boolean));
    }

    columns([browser, list], panel);
    drawBrowser();
    drawPanel();
    load();
    return () => { alive = false; };
  }

  function drawConvert() {
    const files = archives();
    const list = archiveList(files);
    const file = files.find((entry) => entry.path === selected);
    const panel = panelCard();
    const holder = { password: passwords[file.path] ?? '' };
    const go = (chosen) => start('archive.convert', chosen.map((entry) => entry.path), { ...tidy(convert), password: holder.password }, `${plural(chosen.length, 'archive')} queued`);
    function drawPanel() {
      panel.replaceChildren(...[
        passwordField('PASSWORD OF THE ARCHIVE (IF IT HAS ONE)', holder, 'password'),
        ...packing(convert, 'new_password', drawPanel),
        ONE_FILE.includes(convert.format) && note('Only works for archives with a single file.'),
        convert.format.startsWith('tar.') || convert.format === 'tar' ? null : note('From TAR files, links become copies, and permissions of Linux and macOS are lost.'),
        h('button', { type: 'button', class: 'btn btn-primary w-full', onclick: () => go([file]) }, 'Convert'),
        files.length > 1 && h('button', { type: 'button', class: 'btn w-full', onclick: () => go(files) }, `Same for All ${files.length} Archives`),
      ].filter(Boolean));
    }
    columns(list, panel);
    drawPanel();
  }

  root.append(top, body);
  draw();
  const stop = listen((what) => { if (what === 'files') draw(); });
  return () => { leave(); stop(); };
}
