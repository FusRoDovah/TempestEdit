// The navigation and everything the search on the start page can find.
// Sections without tools are shown as planned. `label` is the short name in the navigation, `area` its heading there.
// A tool is [title, text, icon, part of the page, topic of options (see panel.js)].

import { PHONE } from './dom.js';

const ALL = [
  { id: 'home', title: 'Home', icon: 'apps' },
  { id: 'convert', title: 'Convert Files', icon: 'transform', tools: [
    ['Convert Any File', 'Shows every format that is possible', 'transform'],
  ] },
  { id: 'image', title: 'Image Tools', label: 'Images', area: 'Tools', icon: 'image', tools: [
    ['Resize Image', 'Exact pixels, percent or maximum size', 'photo_size_select_large', 'edit', 'size'],
    ['Convert Image', 'PNG, JPG, WebP, AVIF, HEIC, JPEG XL, TIFF, ICO', 'transform', 'edit', 'format'],
    ['Open RAW, HEIC & SVG', 'Photos of cameras and iPhones, and drawings', 'image', 'edit', 'format'],
    ['Crop & Rotate Image', 'Free or fixed shape, flip and turn', 'crop', 'edit', 'crop'],
    ['Compress Image', 'Quality, colours and metadata', 'compress', 'edit', 'format'],
    ['Remove Image Background', 'Transparent or another colour', 'layers', 'edit', 'background'],
    ['Image Effects', 'Filters, art, distortion, frames, captions', 'auto_fix_high', 'edit', 'effects'],
    ['Watermark & Text on Image', 'Logos, texts and pictures on top, or hide areas', 'branding_watermark', 'edit', 'text'],
    ['Remove Object from Image', 'Paint over it, and AI fills in what is behind', 'brush', 'edit', 'hide'],
    ['Photo Collage', 'Arranges pictures without cutting them', 'apps', 'combine'],
    ['Combine Images', 'Side by side, below each other or as a grid', 'view_column', 'combine'],
    ['Split Image', 'Into equal parts or tiles of a fixed size', 'content_cut', 'split'],
    ['Image Metadata', 'See, change or remove camera, date and location', 'info', 'info'],
    ['Colour Picker', 'Exact colours of a picture as HEX, RGB and HSL', 'auto_fix_high', 'info'],
  ] },
  { id: 'gif', title: 'GIF & Animation', area: 'Tools', icon: 'gif_box', tools: [
    ['GIF Maker', 'From images, videos or other animations', 'animated_images'],
    ['GIF Editor', 'Order, duration and look of every frame', 'gif_box'],
    ['Reverse GIF', 'Backwards, there and back, shuffle, repeat', 'swap_horiz', 'speed'],
    ['Cut & Speed Up GIF', 'Range, speed, total length, loops', 'content_cut', 'speed'],
    ['GIF Optimizer', 'Colours, lossy compression, fewer frames', 'compress', 'format'],
    ['Text & Images on GIF', 'Captions, counters, watermarks, moving text', 'text_fields', 'text'],
    ['GIF Effects', 'Filters, pixel art, distortion, frames, reflection', 'auto_fix_high', 'effects'],
    ['Remove GIF Background', 'Transparent or another colour', 'layers', 'background'],
    ['Remove Object from GIF', 'Paint over it, and AI fills in what is behind', 'brush', 'hide'],
    ['Censor GIF', 'Blur, pixelate, cover or erase an area', 'visibility_off', 'hide'],
    ['Animate Image', 'Wave, zoom, spin, shake, glitch and more', 'animated_images'],
    ['Combine GIFs', 'Side by side, below each other or as a grid', 'view_column'],
    ['Sprite Sheets', 'Cut sheets into frames, or make them', 'apps'],
    ['GIF Analyzer & Repair', 'Frames, colours, structure, damaged files', 'info'],
    ['Video to GIF', 'Choose a part, size and frame rate', 'movie'],
    ['Convert Animation', 'GIF, WebP, APNG, AVIF, MP4, WebM, MOV', 'transform', 'format'],
    ['Extract Frames', 'PNG, JPG, WebP, AVIF, GIF or BMP', 'folder_zip', 'format'],
  ] },
  { id: 'pdf', title: 'PDF Tools', label: 'PDF', area: 'Tools', icon: 'picture_as_pdf', tools: [
    ['Merge & Organize PDF', 'Order, turn, delete and combine pages', 'picture_as_pdf', 'organize'],
    ['Images to PDF', 'Photos and scans as pages', 'note_add', 'organize'],
    ['Edit PDF', 'Text, pictures, shapes, marks and comments', 'edit_note', 'edit'],
    ['Change Text in PDF', 'Replace or delete single lines', 'text_fields', 'edit'],
    ['Sign PDF', 'Draw your signature or use a photo of it', 'signature', 'edit'],
    ['PDF Page Numbers & Watermark', 'Headers, footers, text or picture on all pages', 'branding_watermark', 'stamp'],
    ['Fill In PDF Form', 'Directly on the page', 'checklist', 'forms'],
    ['Split PDF', 'Extract, remove or separate pages', 'content_cut', 'split'],
    ['Compress PDF', 'Image resolution, quality, metadata', 'compress', 'compress'],
    ['Protect & Unlock PDF', 'Passwords and permissions, AES-256', 'lock', 'protect'],
    ['Export PDF', 'Pages as PNG, JPG, TIFF or text', 'image', 'convert'],
    ['Read & Search PDF', 'Zoom, find text, see fonts and attached files', 'search', 'read'],
    ['Text Recognition (OCR)', 'Make scans and photos searchable, or take out their text', 'document_scanner', 'recognise'],
    ['Compare PDFs', 'Two versions side by side with their differences', 'compare', 'compare'],
    ['PDF Metadata', 'See, change or remove author and title', 'info', 'read'],
  ] },
  { id: 'video', title: 'Video Tools', label: 'Video', area: 'Tools', icon: 'movie', tools: [
    ['Cut & Join Video', 'Trim, split, reorder and merge', 'content_cut'],
    ['Convert Video', 'MP4, MKV, WebM, MOV, AVI and more', 'transform', 'edit', 'format'],
    ['Compress Video', 'By quality or to a file size', 'compress', 'edit', 'format'],
    ['Edit Video', 'Crop, turn, speed, text, watermark', 'movie', 'edit', 'crop'],
    ['Subtitles', 'Add, take out, convert, move in time', 'subtitles', 'edit', 'subtitles'],
  ] },
  { id: 'audio', title: 'Audio Tools', label: 'Audio', area: 'Tools', icon: 'music_note', tools: [
    ['Convert Audio', 'MP3, M4A, OGG, Opus, FLAC, WAV and more', 'transform', 'edit', 'format'],
    ['Extract Audio from Video', 'With or without conversion', 'music_note', 'edit', 'format'],
    ['Cut & Join Audio', 'Trim, split, reorder and merge', 'content_cut'],
    ['Improve Audio', 'Loudness, noise, bass, pauses', 'graphic_eq', 'edit', 'sound'],
    ['Audio Tags', 'Title, artist, album, cover', 'sell', 'edit', 'tags'],
  ] },
  { id: 'document', title: 'Document Tools', label: 'Documents', area: 'Tools', icon: 'description', tools: [
    ['Document to PDF', 'Word, Excel, PowerPoint, HTML, Markdown, CSV', 'picture_as_pdf', 'convert'],
    ['Convert Document', 'DOCX, ODT, RTF, XLSX, CSV, PPTX, MD and more', 'transform', 'convert'],
    ['PDF to Word', 'Easy to edit, or with the same look', 'description', 'convert'],
    ['Extract Text', 'From any document as TXT or Markdown', 'text_fields', 'convert'],
    ['Merge Documents', 'Into one PDF, Word or Excel file', 'note_add', 'merge'],
    ['Split Document', 'At headings, by sheets or slides', 'content_cut', 'split'],
    ['Compress Document', 'Smaller images in Word, Excel, PowerPoint', 'compress', 'compress'],
    ['Document Metadata', 'See, change or remove author and title', 'info', 'metadata'],
  ] },
  { id: 'ebook', title: 'Ebook Tools', label: 'Ebooks', area: 'Tools', icon: 'menu_book', tools: [
    ['Convert Ebook', 'EPUB, AZW3, MOBI, FB2, PDF, Word, HTML, text', 'transform', 'convert'],
    ['EPUB to PDF', 'Like a printed book, with bookmarks', 'picture_as_pdf', 'convert'],
    ['Make an EPUB', 'From PDF, Word, Markdown, HTML or text', 'note_add', 'convert'],
    ['Ebook Metadata & Cover', 'Title, author, series, tags, cover', 'sell', 'metadata'],
    ['Check EPUB', 'Find mistakes, see the table of contents', 'info', 'extract'],
  ] },
  { id: 'archive', title: 'Archive Tools', label: 'Archives', area: 'Tools', icon: 'folder_zip', tools: [
    ['Create Archive', 'ZIP, 7Z, TAR.GZ and more, with password', 'folder_zip', 'create'],
    ['Extract Archive', 'Also RAR, ISO and CAB, all or chosen files', 'folder_open', 'extract'],
    ['Look into Archive', 'See, search and check without unpacking', 'info', 'extract'],
    ['Convert Archive', 'Between ZIP, 7Z and TAR, change the password', 'transform', 'convert'],
  ] },
  { id: 'record', title: 'Screen Recorder', area: 'Tools', icon: 'screen_record', tools: [
    ['Record Screen', 'A monitor, a window or an area as video or GIF', 'screen_record'],
  ] },
  { id: 'batch', title: 'Queue', area: 'Activity', icon: 'layers' },
  { id: 'history', title: 'History', area: 'Activity', icon: 'history' },
  { id: 'settings', title: 'Settings', area: 'Activity', icon: 'settings' },
];

// The phone has no LibreOffice, Calibre, 7-Zip, AI model, text recognition of Windows and RAW developer.
const PC_ONLY = ['document', 'ebook', 'archive', 'record', 'Remove Object from Image', 'Remove Object from GIF', 'Open RAW, HEIC & SVG', 'Text Recognition (OCR)'];
const possible = (name) => !PHONE || !PC_ONLY.includes(name);
export const SECTIONS = ALL.filter((section) => possible(section.id)).map((section) => ({ ...section, tools: section.tools?.filter(([title]) => possible(title)) }));

export const KINDS = { image: 'image', video: 'movie', audio: 'music_note', pdf: 'picture_as_pdf',
  document: 'description', ebook: 'menu_book', archive: 'folder_zip', subtitle: 'subtitles', unknown: 'draft' };

/** What most people come for. Shown on the start page until somebody looks for something else. */
export const POPULAR = ['Convert Any File', 'Compress Image', 'Resize Image', 'Merge & Organize PDF', 'Compress PDF', 'Compress Video', 'Video to GIF', 'Remove Object from Image'];

const CONVERT = (kind) => ['Convert', 'transform', 'convert', kind];
/**
 * What the start page offers for the added files, by kind: [name, icon, actions].
 * An action is [title, icon, section, part, topic of options]; the last three are like in a tool.
 */
export const OFFERS = {
  image: ['image', 'image', [CONVERT('image'), ['Resize', 'photo_size_select_large', 'image', 'edit', 'size'], ['Compress', 'compress', 'image', 'edit', 'format'],
    ['Crop & Rotate', 'crop', 'image', 'edit', 'crop'], ['Add Text or Logo', 'branding_watermark', 'image', 'edit', 'text'], ['All Image Tools', 'arrow_forward', 'image', 'edit']]],
  animation: ['animation', 'gif_box', [CONVERT('animation'), ['Edit Frames', 'gif_box', 'gif', 'format'], ['Compress', 'compress', 'gif', 'format'],
    ['Change Speed', 'schedule', 'gif', 'speed'], ['Add Text', 'text_fields', 'gif', 'text']]],
  video: ['video', 'movie', [CONVERT('video'), ['Cut & Join', 'content_cut', 'video', 'video'], ['Compress', 'compress', 'video', 'video', 'format'],
    ['Make a GIF', 'gif_box', 'gif', 'video'], ['Take Out the Sound', 'music_note', 'audio', 'video', 'format']]],
  audio: ['sound file', 'music_note', [CONVERT('audio'), ['Cut & Join', 'content_cut', 'audio', 'audio'], ['Improve Sound', 'graphic_eq', 'audio', 'audio', 'sound'],
    ['Edit Tags', 'sell', 'audio', 'audio', 'tags']]],
  pdf: ['PDF', 'picture_as_pdf', [CONVERT('pdf'), ['Merge & Organize', 'picture_as_pdf', 'pdf', 'organize'], ['Compress', 'compress', 'pdf', 'compress'],
    ['Edit & Sign', 'edit_note', 'pdf', 'edit'], ['Split', 'content_cut', 'pdf', 'split'], ['All PDF Tools', 'arrow_forward', 'pdf', 'organize']]],
  document: ['document', 'description', [CONVERT('document'), ['Merge', 'note_add', 'document', 'merge'], ['Split', 'content_cut', 'document', 'split'],
    ['Compress', 'compress', 'document', 'compress']]],
  ebook: ['ebook', 'menu_book', [CONVERT('ebook'), ['Edit Title & Cover', 'sell', 'ebook', 'metadata'], ['Look Inside', 'info', 'ebook', 'extract']]],
  archive: ['archive', 'folder_zip', [['Extract', 'folder_open', 'archive', 'extract'], CONVERT('archive')]],
  subtitle: ['subtitle file', 'subtitles', [CONVERT('subtitle'), ['Move Times', 'schedule', 'video']]],
  unknown: ['other file', 'draft', [['Pack as Archive', 'folder_zip', 'archive', 'create']]],
};
