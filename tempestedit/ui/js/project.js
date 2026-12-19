// The animation that is being edited: where its frames come from, their order and durations.
// It stays open while other pages are shown.

import { call } from './api.js';
import { newId, Sequence } from './sequence.js';

const CHUNK = 24;

export class Project extends Sequence {
  constructor() {
    super(); // items: { id, clip, index, ms }
    this.clips = []; // { path, name, kind, start, end, fps, grid, join, pictures }
    this.width = 0;
    this.height = 0;
    this.loops = 0; // 0 is forever
    this.damaged = false;
    this.closed = false;
    this.onpictures = () => {};
  }

  get frames() { return this.items; }

  /** Read a file and append its frames, or insert them behind the current one. */
  async add(file, part = {}, behind = false) {
    const clip = { path: file.path, name: file.name, kind: file.kind, start: 0, end: null, fps: 12, ...part, pictures: [] };
    const opened = await call('open_clip', this.source(clip));
    if (this.closed) return;
    if (!this.frames.length) {
      this.width = opened.width;
      this.height = opened.height;
      this.loops = opened.loops;
    } else {
      this.remember();
    }
    this.damaged ||= opened.damaged;
    this.clips.push(clip);
    const number = this.clips.length - 1;
    const fresh = opened.durations.map((ms, index) => ({ id: newId(), clip: number, index, ms }));
    this.insert(behind ? this.current + 1 : this.frames.length, fresh);
    this.load(clip, opened.durations.length);
  }

  source(clip) {
    return { path: clip.path, start: clip.start, end: clip.end, fps: clip.fps, grid: clip.grid ?? null, join: clip.join ?? null };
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

  /** The first and last frame (counted from 1) that begin in a part of the time. */
  between(from, to) {
    let now = 0;
    const inside = this.frames.flatMap((frame, index) => {
      now += frame.ms;
      return now - frame.ms >= from - 1 && now - frame.ms < to - 1 ? [index + 1] : [];
    });
    return inside.length ? [inside[0], inside.at(-1)] : [1, 0];
  }

  /** What Python needs to build exactly this animation. */
  recipe() {
    return { clips: this.clips.map((clip) => this.source(clip)),
      frames: this.frames.map((frame) => [frame.clip, frame.index, frame.ms]) };
  }

  /** Set the duration of the selected frames, or of all. */
  duration(ms) {
    this.change(this.selected.size ? this.selected : new Set(this.frames.map((frame) => frame.id)), () => ({ ms }));
  }
}
