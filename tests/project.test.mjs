// Run with: node --test "tests/*.mjs"
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

const durations = [10, 20, 30, 40, 50];
globalThis.window = { pywebview: { api: {
  boot() {},
  open_clip: async () => ({ ok: true, data: { durations, width: 4, height: 3, loops: 1, damaged: false } }),
  frame_pictures: async (clip, first, count) => ({ ok: true, data: durations.slice(first, first + count).map(String) }),
} } };
const { Project } = await import('../tempestedit/ui/js/project.js');

let project;
const order = () => project.frames.map((frame) => frame.ms / 10).join('');
const select = (...places) => { project.selected = new Set(places.map((place) => project.frames[place].id)); };

beforeEach(async () => {
  project = new Project();
  await project.add({ path: 'a.gif', name: 'a.gif', kind: 'image' });
});

test('opens a file', () => {
  assert.equal(order(), '12345');
  assert.equal(project.loops, 1);
  assert.deepEqual(project.recipe().frames[1], [0, 1, 20]);
});

test('moves frames', () => {
  select(0, 1); project.move(4); assert.equal(order(), '34125');
  select(0); project.shift(-1); assert.equal(order(), '34125');
  project.shift(1); assert.equal(order(), '43125');
  select(4); project.shift(1); assert.equal(order(), '43125');
  project.shift(-1); assert.equal(order(), '43152');
  assert.equal(project.frames.length, 5);
});

test('moves scattered frames together', () => {
  select(0, 2, 4); project.move(2); assert.equal(order(), '21354');
});

test('deletes, but never everything', () => {
  project.current = 3; select(0, 1); assert.ok(project.remove()); assert.equal(order(), '345');
  assert.equal(project.current, 1);
  select(0, 1, 2); assert.equal(project.remove(), false); assert.equal(order(), '345');
  project.selected.clear(); project.current = 2; project.remove(); assert.equal(order(), '34');
  assert.equal(project.current, 1);
});

test('duplicates behind the selection', () => {
  select(1, 2); project.duplicate(); assert.equal(order(), '1232345');
  assert.equal(new Set(project.frames.map((frame) => frame.id)).size, 7);
});

test('reverses all or only the selection', () => {
  project.reverse(); assert.equal(order(), '54321');
  select(0, 1, 4); project.reverse(); assert.equal(order(), '14325');
});

test('keeps and sets durations', () => {
  select(1, 3); project.duration(90); assert.equal(order(), '19395');
  project.keep(); assert.equal(order(), '99');
  project.duration(70); assert.equal(order(), '77');
});

test('undo goes back step by step', () => {
  select(0); project.remove(); project.duplicate(); project.reverse();
  project.undo(); project.undo(); project.undo(); assert.equal(order(), '12345');
  project.undo(); assert.equal(order(), '12345');
});

test('inserts another file behind the current frame', async () => {
  project.current = 1;
  await project.add({ path: 'b.gif', name: 'b.gif', kind: 'image' }, {}, 'behind');
  assert.equal(order(), '1212345345');
  assert.equal(project.recipe().frames[2][0], 1);
  project.undo(); assert.equal(order(), '12345');
});

test('pick selects a range and every nth frame in it', () => {
  project.pick(2, 5, 2);
  assert.deepEqual(project.frames.map((frame) => project.selected.has(frame.id)), [false, true, false, true, false]);
});

test('frames in a part of the time', () => {
  assert.deepEqual(project.between(0, 150), [1, 5]);
  assert.deepEqual(project.between(10, 60), [2, 3]); // they begin at 0, 10, 30, 60, 100
  assert.deepEqual(project.between(500, 900), [1, 0]);
});

test('shuffle keeps all frames and can be undone', () => {
  project.shuffle();
  assert.equal([...order()].sort().join(''), '12345');
  project.undo();
  assert.equal(order(), '12345');
  select(0, 1);
  project.shuffle();
  assert.equal(order().slice(2), '345');
});

test('a picture takes over the time of the selected frames', () => {
  const project = new Project();
  project.items = [1, 2, 3].map((id) => ({ id, clip: 0, index: id - 1, ms: id * 10 }));
  project.selected = new Set([2]);
  project.replace([{ id: 9, clip: 1, index: 0, ms: 100 }]);
  assert.deepEqual(project.items.map((item) => [item.clip, item.index, item.ms]), [[0, 0, 10], [1, 0, 20], [0, 2, 30]]);
});

test('an animation replaces the selected frames as a whole', () => {
  const project = new Project();
  project.items = [1, 2, 3].map((id) => ({ id, clip: 0, index: id - 1, ms: 10 }));
  project.selected = new Set([1, 2]);
  project.replace([7, 8, 9].map((id) => ({ id, clip: 1, index: id, ms: 5 })));
  assert.deepEqual(project.items.map((item) => item.id), [7, 8, 9, 3]);
});
