// Audio Tools: options for cutting, converting and improving sound, and its tags.

import { checkbox, h, labelled, select } from '../dom.js';
import { chooser, group, number, slider } from '../edits.js';
import { avPage } from './av.js';

const FORMATS = [['mp3', 'MP3 (plays everywhere)'], ['m4a', 'M4A / AAC'], ['ogg', 'OGG Vorbis'], ['opus', 'Opus (smallest)'], ['flac', 'FLAC (no loss)'],
  ['wav', 'WAV (uncompressed)'], ['alac', 'ALAC / Apple Lossless'], ['aiff', 'AIFF (uncompressed)'], ['aac', 'AAC'], ['wma', 'WMA'], ['copy', 'No conversion (only cut, take out, tags)']];
const LOSSLESS = ['flac', 'wav', 'alac', 'aiff'];
const WITH_COVER = ['mp3', 'm4a', 'flac', 'alac', 'aiff', 'copy'];
const TAGS = [['title', 'Title'], ['artist', 'Artist'], ['album', 'Album'], ['album_artist', 'Album artist'], ['genre', 'Genre'], ['date', 'Year'], ['track', 'Track']];

const fresh = () => ({ format: 'mp3', bitrate: 192, rate: 0, bits: 0, channels: 0, speed: 100, volume: 0, fade_in: 0, fade_out: 0, denoise: 0, bass: 0, treble: 0,
  silence: false, compress: false, normalize: false, reverse: false, metadata: true, tags: {}, cover: 'keep', cover_file: '', separate: false });

function panel({ options, set, facts }) {
  const { format } = options;
  const copy = format === 'copy';
  const field = (key, text) => labelled(text, h('input', { type: 'text', class: 'field', value: options.tags[key] ?? '', placeholder: options.metadata ? facts.tags[key] ?? '' : '',
    oninput: (event) => set('tags', { ...options.tags, [key]: event.target.value }) }));
  return [
    labelled('Save as', select(FORMATS, format, (value) => set('format', value, true))),
    !copy && !LOSSLESS.includes(format) && labelled('Quality', select([[64, '64 kbit/s (speech)'], [96, '96 kbit/s'], [128, '128 kbit/s'], [160, '160 kbit/s'], [192, '192 kbit/s'], [256, '256 kbit/s'], [320, '320 kbit/s (best)']], options.bitrate, (value) => set('bitrate', Number(value)))),
    !copy && group('Volume & Sound', options.volume !== 0 || options.normalize || options.compress || options.bass !== 0 || options.treble !== 0 || options.denoise > 0,
      checkbox('Normalize (same loudness for all files)', options.normalize, (value) => set('normalize', value)),
      slider('Volume', options, 'volume', [-40, 40], set, ' dB'),
      slider('Bass', options, 'bass', [-20, 20], set, ' dB'),
      slider('Treble', options, 'treble', [-20, 20], set, ' dB'),
      checkbox('Even out loud and quiet parts', options.compress, (value) => set('compress', value)),
      slider('Remove noise', options, 'denoise', [0, 100], set)),
    !copy && group('Speed & Time', options.speed !== 100 || options.reverse || options.silence || options.fade_in > 0 || options.fade_out > 0,
      slider('Speed', options, 'speed', [25, 400], set),
      checkbox('Shorten silent pauses', options.silence, (value) => set('silence', value)),
      checkbox('Play backwards', options.reverse, (value) => set('reverse', value)),
      h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, number('Fade in (ms)', options, 'fade_in', set), number('Fade out (ms)', options, 'fade_out', set))),
    !copy && group('Channels & Sample Rate', options.channels > 0 || options.rate > 0 || options.bits > 0,
      labelled('Channels', select([[0, 'Keep'], [1, 'Mono'], [2, 'Stereo']], options.channels, (value) => set('channels', Number(value)))),
      labelled('Sample rate', select([[0, 'Keep'], [22050, '22.05 kHz'], [32000, '32 kHz'], [44100, '44.1 kHz'], [48000, '48 kHz'], [96000, '96 kHz']], options.rate, (value) => set('rate', Number(value)))),
      LOSSLESS.includes(format) && labelled('Bit depth', select([[0, 'Keep'], [16, '16 bit'], [24, '24 bit']], options.bits, (value) => set('bits', Number(value))))),
    group('Tags & Cover', Object.values(options.tags).some(Boolean) || options.cover !== 'keep' || !options.metadata,
      checkbox('Keep the tags of the file', options.metadata, (value) => set('metadata', value, true)),
      h('div', { class: 'grid grid-cols-2 gap-gutter-sm' }, TAGS.map(([key, text]) => field(key, text))),
      h('p', { class: 'text-body-sm text-dark-on-surface-variant' }, 'Empty fields stay as they are. With "Same for All", what you enter is written into every file.'),
      WITH_COVER.includes(format) && labelled('Cover', select([['keep', facts.cover ? 'Keep' : 'This file has no cover'], ['remove', 'Remove'], ['file', 'Choose an image']], options.cover, (value) => set('cover', value, true))),
      WITH_COVER.includes(format) && options.cover === 'file' && chooser('image', options, 'cover_file', set)),
  ].filter(Boolean);
}

export const show = avPage({
  title: 'Audio Tools', subtitle: 'Cut, join, convert and improve sound, also from videos', hint: 'Drop sound files or videos here.', icon: 'music_note', operation: 'audio.convert', picture: false,
  accepts: (file) => ['audio', 'video'].includes(file.kind), problem: (facts) => (facts.audio.length ? '' : 'This file contains no sound'),
  fresh, panel,
});
