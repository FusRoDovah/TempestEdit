// The animation that is being edited: where its frames come from, their order and durations.
// It stays open while other pages are shown.

import { call } from './api.js';

const CHUNK = 24;
const UNDO_STEPS = 50;
let nextId = 1;

export class Project {
  constructor() {
    this.clips = []; // { path, name, kind, start, end, fps, pictures }
    this.frames = []; // { id, clip, index, ms }
    this.width = 0;
    this.height = 0;
    this.forever = true;
    this.selected = new Set();
    this.current = 0;
    this.closed = false;
    this.history = [];
    this.onpictures = () => {};
  }

  /** Read a file and append its frames, or insert them behind the current one. */
  async add(file, part = {}, behind = false) {
    const clip = { path: file.path, name: file.name, kind: file.kind, start: 0, end: null, fps: 12, ...part, pictures: [] };
    const opened = await call('open_clip', this.source(clip));
    if (this.closed) return;
    if (!this.frames.length) {
      this.width = opened.width;
      this.height = opened.height;
      this.forever = opened.forever;
    } else {
      this.remember();
    }
    this.clips.push(clip);
    const number = this.clips.length - 1;
    const fresh = opened.durations.map((ms, index) => ({ id: nextId++, clip: number, index, ms }));
    this.frames.splice(behind ? this.current + 1 : this.frames.length, 0, ...fresh);
    this.load(clip, opened.durations.length);
  }

  source(clip) {
    return { path: clip.path, start: clip.start, end: clip.end, fps: clip.fps };
  }

  /** Small pictures arrive in portions, so long animations can be used right away. */
  async load(clip, count) {
    try {
      for (let first = 0; first < count && !this.closed; first += CHUNK) {
        clip.pictures.push(...await call('frame_pictures', this.source(clip), first, CHUNK));
        this.onpictures(clip);
      }
    } catch (error) {
      clip.problem = error.message;
      this.onpictures(clip);
    }
  }

  picture(frame) {
    return frame && this.clips[frame.clip].pictures[frame.index];
  }

  get length() {
    return this.frames.reduce((sum, frame) => sum + frame.ms, 0);
  }

  /** What Python needs to build exactly this animation. */
  recipe() {
    return { clips: this.clips.map((clip) => this.source(clip)),
      frames: this.frames.map((frame) => [frame.clip, frame.index, frame.ms]) };
  }

  // Editing. Frames are replaced instead of changed, so undo only needs the old lists.

  remember() {
    this.history.push(this.frames.slice());
    if (this.history.length > UNDO_STEPS) this.history.shift();
  }

  undo() {
    if (this.history.length) this.frames = this.history.pop();
    this.tidy();
  }

  tidy() {
    const ids = new Set(this.frames.map((frame) => frame.id));
    this.selected = new Set([...this.selected].filter((id) => ids.has(id)));
    this.current = Math.max(0, Math.min(this.current, this.frames.length - 1));
  }

  /** The selected frames, or the current one if nothing is selected. */
  get targets() {
    return this.selected.size ? this.selected : new Set(this.frames[this.current] ? [this.frames[this.current].id] : []);
  }

  remove() {
    const gone = this.targets;
    if (gone.size >= this.frames.length) return false;
    this.remember();
    this.current -= this.frames.slice(0, this.current).filter((frame) => gone.has(frame.id)).length;
    this.frames = this.frames.filter((frame) => !gone.has(frame.id));
    this.tidy();
    return true;
  }

  keep() {
    if (!this.selected.size) return;
    this.remember();
    this.frames = this.frames.filter((frame) => this.selected.has(frame.id));
    this.selected.clear();
    this.current = 0;
  }

  duplicate() {
    const wanted = this.targets;
    const last = this.frames.findLastIndex((frame) => wanted.has(frame.id));
    const copies = this.frames.filter((frame) => wanted.has(frame.id)).map((frame) => ({ ...frame, id: nextId++ }));
    this.remember();
    this.frames = this.frames.toSpliced(last + 1, 0, ...copies);
    this.selected = new Set(copies.map((frame) => frame.id));
    this.current = last + 1;
  }

  /** Reverse the selection, or everything without one. */
  reverse() {
    this.remember();
    const picked = (frame) => this.selected.size < 2 || this.selected.has(frame.id);
    const turned = this.frames.filter(picked).reverse();
    this.frames = this.frames.map((frame) => (picked(frame) ? turned.shift() : frame));
  }

  duration(ms) {
    const wanted = this.selected.size ? this.selected : new Set(this.frames.map((frame) => frame.id));
    this.remember();
    this.frames = this.frames.map((frame) => (wanted.has(frame.id) ? { ...frame, ms } : frame));
  }

  /** Move the selected frames in front of the frame that is at `position` now. */
  move(position) {
    const wanted = this.targets;
    const moving = this.frames.filter((frame) => wanted.has(frame.id));
    const rest = this.frames.filter((frame) => !wanted.has(frame.id));
    const before = this.frames.slice(0, position).filter((frame) => !wanted.has(frame.id)).length;
    this.remember();
    this.frames = rest.toSpliced(before, 0, ...moving);
    this.current = before;
  }

  shift(direction) {
    const wanted = this.targets;
    const places = this.frames.flatMap((frame, index) => (wanted.has(frame.id) ? [index] : []));
    const position = direction < 0 ? places[0] - 1 : places.at(-1) + 2;
    if (position >= 0 && position <= this.frames.length) this.move(position);
  }
}
