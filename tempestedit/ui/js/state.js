// What all pages share: settings, jobs and the files that were added.

import { request, toast } from './api.js';
import { PHONE, plural } from './dom.js';

export const state = { settings: {}, choices: {}, ranges: {}, defaults: {}, targets: {}, bookTargets: {}, archiveTargets: [], conversions: {}, jobs: [], files: [],
  without: new Set(), recording: null, page: 'home', missing: [] };

const listeners = new Set();
export function listen(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
export const changed = (what) => listeners.forEach((listener) => listener(what));

export async function setting(key, value) {
  const settings = await request('set_setting', key, value);
  if (settings) state.settings = settings;
  changed('settings');
}

/** Take over what Python found out about new files. */
export function addFiles(result) {
  if (!result) return;
  const known = new Set(state.files.map((file) => file.path));
  const fresh = result.files.filter((file) => !known.has(file.path));
  state.files = [...state.files, ...fresh];
  fresh.forEach((file) => state.without.delete(file.path));
  if (result.problems.length) toast(result.problems[0], true);
  else if (fresh.length) toast(`${plural(fresh.length, 'file')} added`);
  else toast(result.files.length ? 'Already in the list' : 'No files found', !result.files.length);
  changed('files');
}

export function removeFiles(paths) {
  const gone = new Set(paths);
  const removed = state.files.filter((file) => gone.has(file.path));
  state.files = state.files.filter((file) => !gone.has(file.path));
  // Folders are packed as a whole, so files that were taken out of them are remembered.
  const folders = new Set(state.files.map((file) => file.folder).filter(Boolean));
  removed.forEach((file) => { if (folders.has(file.folder)) state.without.add(file.path); });
  changed('files');
}

/** The phone's file chooser offers what fits to the page. */
export const browseFiles = async () => addFiles(await request('choose_files', ...(PHONE ? [state.page] : [])));
export const browseFolder = async () => addFiles(await request('choose_folder'));
