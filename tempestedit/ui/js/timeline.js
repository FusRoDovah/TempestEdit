// Parts of videos or sound files in a row. Trimming, cutting and joining all change this list.

import { newId, Sequence } from './sequence.js';

export const SHORTEST = 0.04; // seconds

/** 0:07.25 or 1:02:03.50 */
export function clock(seconds) {
  const hundredths = Math.max(0, Math.round(seconds * 100));
  const minutes = Math.floor(hundredths / 6000);
  const rest = `${String(Math.floor(hundredths / 100) % 60).padStart(2, '0')}.${String(hundredths % 100).padStart(2, '0')}`;
  return minutes < 60 ? `${minutes}:${rest}` : `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}:${rest}`;
}

/** "75", "1:15" or "1:02:03.5" in seconds; NaN if it is something else. */
export function parseClock(text) {
  const parts = String(text).trim().replace(',', '.').split(':');
  if (parts.length > 3 || parts.some((part, index) => !/^\d+(\.\d*)?$/.test(part) || (index < parts.length - 1 && part.includes('.')))) return NaN;
  return parts.reduce((sum, part) => sum * 60 + Number(part), 0);
}

export class Timeline extends Sequence {
  constructor() {
    super(); // items: { id, clip, start, end }
    this.clips = []; // { path, name, size, facts }
  }

  /** Append a whole file, or insert it behind the current part. */
  add(file, facts, behind = false) {
    if (this.items.length) this.remember();
    const clip = this.clips.push({ path: file.path, name: file.name, size: file.size, facts }) - 1;
    this.insert(behind ? this.current + 1 : this.items.length, [{ id: newId(), clip, start: 0, end: facts.duration }]);
  }

  get item() { return this.items[this.current]; }

  clipOf(item = this.item) { return this.clips[item.clip]; }

  get length() { return this.items.reduce((sum, item) => sum + item.end - item.start, 0); }

  get changed() {
    return this.items.length > 1 || this.item.start > 0 || this.item.end < this.clipOf().facts.duration;
  }

  /** Change the beginning or end of the current part. Returns whether that was possible. */
  trim(side, time, remember = true) {
    const { start, end, id } = this.item;
    const { duration } = this.clipOf().facts;
    const value = side === 'start' ? Math.max(0, Math.min(time, end - SHORTEST)) : Math.min(duration, Math.max(time, start + SHORTEST));
    if (value === this.item[side]) return false;
    if (remember) this.remember();
    this.items = this.items.map((item) => (item.id === id ? { ...item, [side]: value } : item));
    return true;
  }

  /** Cut the current part in two at a time of its file. */
  split(time) {
    const { item } = this;
    if (time < item.start + SHORTEST || time > item.end - SHORTEST) return false;
    this.remember();
    const second = { ...item, id: newId(), start: time };
    this.items = this.items.toSpliced(this.current, 1, { ...item, end: time }, second);
    this.current += 1;
    this.selected.clear();
    return true;
  }

  /** What Python needs to build exactly this. */
  recipe() {
    const used = [...new Set(this.items.map((item) => item.clip))];
    return { clips: used.map((clip) => this.clips[clip].path),
      segments: this.items.map((item) => [used.indexOf(item.clip), item.start, item.end >= this.clips[item.clip].facts.duration ? null : item.end]) };
  }
}
