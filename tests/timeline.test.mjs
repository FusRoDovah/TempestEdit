// Run with: node --test "tests/*.mjs"
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

const { Timeline, clock, parseClock } = await import('../tempestedit/ui/js/timeline.js');

let line;
const parts = () => line.items.map((item) => `${line.clips[item.clip].name}${item.start}-${item.end}`).join(' ');

beforeEach(() => {
  line = new Timeline();
  line.add({ path: 'a', name: 'a' }, { duration: 10 });
});

test('a whole file', () => {
  assert.equal(line.changed, false);
  assert.deepEqual(line.recipe(), { clips: ['a'], segments: [[0, 0, null]] });
  line.undo();
  assert.equal(parts(), 'a0-10');
});

test('cuts a part out of the middle', () => {
  assert.ok(line.split(4)); assert.ok(line.split(6));
  assert.equal(parts(), 'a0-4 a4-6 a6-10');
  line.current = 1; line.remove();
  assert.equal(parts(), 'a0-4 a6-10');
  assert.equal(line.length, 8);
  assert.deepEqual(line.recipe().segments, [[0, 0, 4], [0, 6, null]]);
  line.undo(); line.undo();
  assert.equal(parts(), 'a0-4 a4-10');
});

test('splits only inside of a part', () => {
  line.trim('start', 2);
  for (const time of [0, 1, 2, 10]) assert.equal(line.split(time), false);
});

test('trims within the file', () => {
  assert.ok(line.trim('end', 7)); assert.ok(line.trim('start', 3));
  line.trim('start', 9); assert.ok(line.item.start < line.item.end);
  line.trim('end', 99); assert.equal(line.item.end, 10);
  line.trim('start', -5); assert.equal(line.item.start, 0);
  assert.equal(line.trim('start', 0), false);
});

test('joins files and leaves out unused ones', () => {
  line.add({ path: 'b', name: 'b' }, { duration: 5 });
  line.split(3); line.add({ path: 'c', name: 'c' }, { duration: 1 }, true);
  assert.equal(parts(), 'a0-3 a3-10 c0-1 b0-5');
  line.selected = new Set([line.items[2].id, line.items[3].id]); line.keep();
  assert.deepEqual(line.recipe(), { clips: ['c', 'b'], segments: [[0, 0, null], [1, 0, null]] });
});

test('writes and reads times', () => {
  assert.equal(clock(7.256), '0:07.26');
  assert.equal(clock(59.999), '1:00.00');
  assert.equal(clock(3723.5), '1:02:03.50');
  assert.deepEqual(['75', '1:15', '1:02:03,5', '0:07.25'].map(parseClock), [75, 75, 3723.5, 7.25]);
  for (const bad of ['', 'x', '1:', '1.5:2', '1:2:3:4', '-3']) assert.ok(Number.isNaN(parseClock(bad)), bad);
});
