// Video Tools: options for cutting, converting and compressing videos.

import { request, started } from '../api.js';
import { button, checkbox, h, labelled, plural, select } from '../dom.js';
import { chooser, colourTile, cropTile, defaults, FILTERS, number, simpleText, sizeTile, slider, tabs } from '../edits.js';
import { state } from '../state.js';
import { avPage } from './av.js';

const FORMATS = [['mp4', 'MP4 (plays everywhere)'], ['mkv', 'MKV (holds everything)'], ['webm', 'WebM (for websites)'],
  ['mov', 'MOV (Apple)'], ['m4v', 'M4V'], ['ts', 'TS'], ['avi', 'AVI (old devices)'], ['wmv', 'WMV'], ['flv', 'FLV'], ['mpeg', 'MPEG-2']];
const CODECS = { mp4: ['h264', 'h265', 'av1'], mkv: ['h264', 'h265', 'av1', 'vp9'], webm: ['vp9', 'av1'], mov: ['h264', 'h265'],
  m4v: ['h264'], ts: ['h264', 'h265'], avi: ['mpeg4'], wmv: ['wmv2'], flv: ['h264'], mpeg: ['mpeg2'] };
const NAMES = { h264: 'H.264 (compatible)', h265: 'H.265 (smaller)', av1: 'AV1 (smallest, slower)', vp9: 'VP9', mpeg4: 'MPEG-4', wmv2: 'WMV', mpeg2: 'MPEG-2' };
const PLACES = [['top-left', 'Top left'], ['top-right', 'Top right'], ['center', 'Center'], ['bottom-left', 'Bottom left'], ['bottom-right', 'Bottom right']];
const WITH_TRACKS = ['mp4', 'mkv', 'webm', 'mov', 'm4v'];

const fresh = () => ({ ...defaults(), format: 'mp4', codec: 'h264', mode: 'quality', quality: 75, megabytes: 25, effort: 'balanced', fps: 0, speed: 100,
  reverse: false, deinterlace: false, fade_in: 0, fade_out: 0, audio: 'keep', audio_file: '', volume: 100, audio_bitrate: 160,
  subtitles: 'keep', subtitle_file: '', subtitle_shift: 0, burn: false, watermark: '', watermark_place: 'bottom-right', watermark_size: 15, watermark_opacity: 80,
  metadata: true, separate: false });

const shift = (options, key, set) => labelled('Move times (seconds, also −)', h('input', { type: 'number', step: 0.1, class: 'field tabular-nums', value: options[key] / 1000,
  oninput: (event) => set(key, Math.round(Number(event.target.value) * 1000)) }));

const hint = (text) => h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, text);

const sound = (options, set, facts, copy) => [[
  labelled('Sound', select([['keep', facts.audio.length ? 'Keep' : 'This video has no sound'], ['remove', 'Remove'], ['file', 'Replace by a file']], options.audio, (value) => set('audio', value, true))),
  options.audio === 'file' && chooser('audio', options, 'audio_file', set),
  options.audio !== 'remove' && !copy && slider('Volume', options, 'volume', [0, 400], set),
  options.audio !== 'remove' && !copy && labelled('Quality', select([[96, '96 kbit/s'], [128, '128 kbit/s'], [160, '160 kbit/s'], [192, '192 kbit/s'], [256, '256 kbit/s'], [320, '320 kbit/s']], options.audio_bitrate, (value) => set('audio_bitrate', Number(value))))]];

function subtitles(options, set, facts, copy) {
  const tracks = facts.subtitles.filter((track) => track.text);
  const hidden = facts.subtitles.length - tracks.length;
  const text = tracks.length ? `Keep ${plural(tracks.length, 'track')}${tracks.some((t) => t.language) ? ` (${tracks.map((t) => t.language || '?').join(', ')})` : ''}` : 'This video has no subtitles';
  return [[
    labelled('Subtitles', select([['keep', text], ['remove', 'Remove'], ['file', 'Add from a file']], options.subtitles, (value) => set('subtitles', value, true))),
    options.subtitles === 'file' && chooser('subtitle', options, 'subtitle_file', set),
    options.subtitles !== 'remove' && !copy && checkbox('Draw into the picture', options.burn, (value) => set('burn', value)),
    options.subtitles !== 'remove' && shift(options, 'subtitle_shift', set),
    hidden > 0 && h('p', { class: 'text-body-sm text-status-paused' }, `${plural(hidden, 'subtitle track')} made of pictures cannot be kept.`),
    !WITH_TRACKS.includes(options.format) && options.subtitles !== 'remove' && h('p', { class: 'text-body-sm text-status-paused' }, `${options.format.toUpperCase()} files can only have subtitles in the picture.`)]];
}

let onCard = []; // what the graphics card can make
let asked = false;
function askCard(redraw) {
  if (asked) return;
  asked = true;
  request('video_hardware').then((codecs) => { onCard = codecs ?? []; if (onCard.length) redraw(); });
}

function tiles({ options, set, crop, facts }) {
  const { format } = options;
  askCard(() => set('effort', options.effort, true));
  const copy = options.codec === 'copy';
  const codecs = CODECS[format];
  const setFormat = (value) => {
    if (!copy && !CODECS[value].includes(options.codec)) [options.codec] = CODECS[value];
    set('format', value, true);
  };
  const save = () => [[
    labelled('Save as', select(FORMATS, format, setFormat)),
    checkbox('Only cut, without conversion (fast, no loss)', copy, (value) => set('codec', value ? 'copy' : codecs[0], true)),
    copy && hint('Takes seconds and keeps the quality, but the picture cannot be changed. The beginning can be off by a few seconds, because it has to be a complete picture.'),
    !copy && tabs([['quality', 'By quality'], ['size', 'By file size']], options.mode, (value) => set('mode', value, true)),
    !copy && options.mode === 'quality' && slider('Quality', options, 'quality', [20, 100], set),
    !copy && options.mode === 'size' && number('File size (MB)', options, 'megabytes', set)], [
    !copy && labelled('Compression', select(codecs.map((codec) => [codec, NAMES[codec]]), options.codec, (value) => set('codec', value, true))),
    !copy && labelled('Encoding speed', select([['fast', 'Fast'], ['balanced', 'Balanced'], ['small', 'Slow (smallest file)'],
      ...(onCard.includes(options.codec) || options.effort === 'hardware' ? [['hardware', 'Graphics card (very fast, larger file)']] : [])], options.effort, (value) => set('effort', value))),
    !copy && checkbox('Remove stripes of old TV recordings', options.deinterlace, (value) => set('deinterlace', value)),
    checkbox('Keep title, date and other metadata', options.metadata, (value) => set('metadata', value))]];
  const speed = () => [[
    slider('Speed', options, 'speed', [25, 400], set),
    checkbox('Play backwards', options.reverse, (value) => set('reverse', value)),
    labelled('Frames per second', select([[0, 'Keep'], [15, '15'], [24, '24'], [25, '25'], [30, '30'], [50, '50'], [60, '60']], options.fps, (value) => set('fps', Number(value)))),
    h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, number('Fade in (ms)', options, 'fade_in', set), number('Fade out (ms)', options, 'fade_out', set))]];
  const text = () => [[
    ...simpleText(options, set),
    h('div', { class: 'flex flex-col gap-gutter-xs' }, h('span', { class: 'caption' }, 'Logo or watermark'), chooser('image', options, 'watermark', set)),
    options.watermark && labelled('Place', select(PLACES, options.watermark_place, (value) => set('watermark_place', value))),
    options.watermark && slider('Width', options, 'watermark_size', [2, 100], set),
    options.watermark && slider('Opacity', options, 'watermark_opacity', [5, 100], set)]];
  const colours = colourTile(options, set, [], ['filter']);
  const plain = colours.content;
  colours.content = () => {
    const [main] = plain();
    return [[labelled('Filter', select(FILTERS, options.filter, (value) => set('filter', value))), ...main]];
  };
  return [
    { id: 'format', icon: 'transform', name: 'Format', content: save },
    ...(copy ? [] : [sizeTile(options, set), cropTile(options, set, crop),
      { id: 'speed', icon: 'speed', name: 'Speed', title: 'Speed & Fades', keys: ['speed', 'reverse', 'fps', 'fade_in', 'fade_out'], content: speed },
      colours,
      { id: 'text', icon: 'text_fields', name: 'Text & Logo', marks: ['text', 'watermark'], content: text,
        keys: ['text', 'text_place', 'text_size', 'text_color', 'watermark', 'watermark_place', 'watermark_size', 'watermark_opacity'] }]),
    { id: 'sound', icon: 'volume_up', name: 'Sound', keys: ['audio', 'audio_file', 'volume', 'audio_bitrate'], content: () => sound(options, set, facts, copy) },
    { id: 'subtitles', icon: 'subtitles', name: 'Subtitles', keys: ['subtitles', 'subtitle_file', 'subtitle_shift', 'burn'], content: () => subtitles(options, set, facts, copy) },
  ];
}

// Subtitle files and tracks ----------------------------------------------

const convert = { format: 'srt', shift: 0 };
function extra(videos) {
  const files = state.files.filter((file) => file.kind === 'subtitle');
  if (!files.length && !videos.length) return [];
  const start = (paths) => async () => {
    if (await request('submit', 'subtitles.convert', paths, convert) !== undefined) started(plural(paths.length, 'file'));
  };
  return [h('section', { class: 'card p-gutter-lg flex flex-wrap items-end gap-gutter-md' },
    h('div', { class: 'flex-1 min-w-[240px]' }, h('h2', { class: 'font-title text-title-md' }, 'Subtitle files'),
      h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Convert SRT, ASS, VTT and SUB files, correct their times, or take the subtitles out of videos.')),
    h('div', { class: 'w-40' }, labelled('Save as', select([['srt', 'SRT'], ['vtt', 'VTT'], ['ass', 'ASS']], convert.format, (value) => { convert.format = value; }))),
    h('div', { class: 'w-52' }, shift(convert, 'shift', (key, value) => { convert[key] = value; })),
    files.length > 0 && button(`Convert ${plural(files.length, 'File')}`, start(files.map((file) => file.path)), true),
    videos.length > 0 && button(`Take Out of ${plural(videos.length, 'Video')}`, start(videos.map((file) => file.path))))];
}

export const show = avPage({
  title: 'Video Tools', subtitle: 'Cut, join, convert, compress and change videos', hint: 'Drop videos here.', icon: 'movie', operation: 'video.convert', picture: true,
  accepts: (file) => file.kind === 'video', problem: (facts) => (facts.video ? '' : 'This file contains no video. Use it in Audio Tools'),
  fresh, tiles, extra, format: (options) => options.format.toUpperCase(),
});
