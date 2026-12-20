// The entries of an archive as folders. An entry is [path, folder, size, modified, encrypted]; paths use backslashes.

const clean = (path) => path.replaceAll('/', '\\').replace(/\\+$/, '');

/** What is directly in a folder ('' is the top). Folders that are only part of a path count as well. */
export function children(entries, place) {
  const start = place ? `${place}\\` : '';
  const found = new Map();
  for (const [given, isFolder, size, modified, encrypted] of entries) {
    const path = clean(given);
    if (!path.startsWith(start) || path === place) continue;
    const rest = path.slice(start.length);
    const end = rest.indexOf('\\');
    const name = end < 0 ? rest : rest.slice(0, end);
    const folder = end >= 0 || isFolder;
    const entry = found.get(name) ?? { path: start + name, name, folder, size: 0, files: 0, modified, encrypted: false };
    entry.folder ||= folder;
    if (!isFolder) {
      entry.size += size ?? 0;
      entry.files += 1;
      entry.encrypted ||= encrypted;
    }
    found.set(name, entry);
  }
  return [...found.values()].sort((a, b) => b.folder - a.folder || a.name.localeCompare(b.name, undefined, { numeric: true }));
}

/** All files whose path contains every word. */
export function matching(entries, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return entries.filter(([path, folder]) => !folder && words.every((word) => path.toLowerCase().includes(word)))
    .map(([path, , size, modified, encrypted]) => ({ path: clean(path), name: clean(path), folder: false, size, modified, encrypted }));
}
