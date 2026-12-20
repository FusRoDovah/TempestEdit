// The navigation and everything the search on the start page can find.
// Sections without tools are shown as planned. A tool is [title, text, icon, part of the page].

export const SECTIONS = [
  { id: 'home', title: 'Home', icon: 'apps' },
  { id: 'image', title: 'Image Tools', icon: 'image', tools: [
    ['Resize Image', 'Exact pixels, percent or maximum size', 'photo_size_select_large'],
    ['Convert Image', 'PNG, JPG, WebP, AVIF, TIFF, BMP', 'transform'],
    ['Crop & Rotate Image', 'Free or fixed shape, flip and turn', 'crop'],
    ['Compress Image', 'Quality, colours and metadata', 'compress'],
  ] },
  { id: 'gif', title: 'GIF & Animation', icon: 'gif_box', tools: [
    ['GIF Maker', 'From images, videos or other animations', 'animated_images'],
    ['GIF Editor', 'Order, duration and look of every frame', 'gif_box'],
    ['Reverse GIF', 'Backwards, there and back, shuffle, repeat', 'swap_horiz'],
    ['Cut & Speed Up GIF', 'Range, speed, total length, loops', 'content_cut'],
    ['GIF Optimizer', 'Colours, lossy compression, fewer frames', 'compress'],
    ['Text & Images on GIF', 'Captions, counters, watermarks, moving text', 'text_fields'],
    ['GIF Effects', 'Filters, pixel art, distortion, frames, reflection', 'auto_fix_high'],
    ['Remove GIF Background', 'Transparent or another colour', 'layers'],
    ['Censor GIF', 'Blur, pixelate, cover or erase an area', 'visibility_off'],
    ['Animate Image', 'Wave, zoom, spin, shake, glitch and more', 'animated_images'],
    ['Combine GIFs', 'Side by side, below each other or as a grid', 'view_column'],
    ['Sprite Sheets', 'Cut sheets into frames, or make them', 'apps'],
    ['GIF Analyzer & Repair', 'Frames, colours, structure, damaged files', 'info'],
    ['Video to GIF', 'Choose a part, size and frame rate', 'movie'],
    ['Convert Animation', 'GIF, WebP, APNG, AVIF, MP4, WebM, MOV', 'transform'],
    ['Extract Frames', 'PNG, JPG, WebP, AVIF, GIF or BMP', 'folder_zip'],
  ] },
  { id: 'pdf', title: 'PDF Tools', icon: 'picture_as_pdf', tools: [
    ['Merge & Organize PDF', 'Order, turn, delete and combine pages', 'picture_as_pdf', 'organize'],
    ['Images to PDF', 'Photos and scans as pages', 'note_add', 'organize'],
    ['Split PDF', 'Extract, remove or separate pages', 'content_cut', 'split'],
    ['Compress PDF', 'Image resolution, quality, metadata', 'compress', 'compress'],
    ['Protect & Unlock PDF', 'Passwords and permissions, AES-256', 'lock', 'protect'],
    ['Export PDF', 'Pages as PNG, JPG, TIFF or text', 'image', 'convert'],
  ], planned: ['Edit PDF', 'OCR for PDF'] },
  { id: 'video', title: 'Video Tools', icon: 'movie', tools: [
    ['Cut & Join Video', 'Trim, split, reorder and merge', 'content_cut'],
    ['Convert Video', 'MP4, MKV, WebM, MOV, AVI and more', 'transform'],
    ['Compress Video', 'By quality or to a file size', 'compress'],
    ['Edit Video', 'Crop, turn, speed, text, watermark', 'movie'],
    ['Subtitles', 'Add, take out, convert, move in time', 'subtitles'],
  ] },
  { id: 'audio', title: 'Audio Tools', icon: 'music_note', tools: [
    ['Convert Audio', 'MP3, M4A, OGG, Opus, FLAC, WAV and more', 'transform'],
    ['Extract Audio from Video', 'With or without conversion', 'music_note'],
    ['Cut & Join Audio', 'Trim, split, reorder and merge', 'content_cut'],
    ['Improve Audio', 'Loudness, noise, bass, pauses', 'graphic_eq'],
    ['Audio Tags', 'Title, artist, album, cover', 'sell'],
  ] },
  { id: 'document', title: 'Document Tools', icon: 'description', tools: [
    ['Document to PDF', 'Word, Excel, PowerPoint, HTML, Markdown, CSV', 'picture_as_pdf', 'convert'],
    ['Convert Document', 'DOCX, ODT, RTF, XLSX, CSV, PPTX, MD and more', 'transform', 'convert'],
    ['PDF to Word', 'Easy to edit, or with the same look', 'description', 'convert'],
    ['Extract Text', 'From any document as TXT or Markdown', 'text_fields', 'convert'],
    ['Merge Documents', 'Into one PDF, Word or Excel file', 'note_add', 'merge'],
    ['Split Document', 'At headings, by sheets or slides', 'content_cut', 'split'],
    ['Compress Document', 'Smaller images in Word, Excel, PowerPoint', 'compress', 'compress'],
    ['Document Metadata', 'See, change or remove author and title', 'info', 'metadata'],
  ] },
  { id: 'ebook', title: 'Ebook Tools', icon: 'menu_book', tools: [
    ['Convert Ebook', 'EPUB, AZW3, MOBI, FB2, PDF, Word, HTML, text', 'transform', 'convert'],
    ['EPUB to PDF', 'Like a printed book, with bookmarks', 'picture_as_pdf', 'convert'],
    ['Make an EPUB', 'From PDF, Word, Markdown, HTML or text', 'note_add', 'convert'],
    ['Ebook Metadata & Cover', 'Title, author, series, tags, cover', 'sell', 'metadata'],
    ['Check EPUB', 'Find mistakes, see the table of contents', 'info', 'extract'],
  ] },
  { id: 'archive', title: 'Archive Tools', icon: 'folder_zip', tools: [
    ['Create Archive', 'ZIP, 7Z, TAR.GZ and more, with password', 'folder_zip', 'create'],
    ['Extract Archive', 'Also RAR, ISO and CAB, all or chosen files', 'folder_open', 'extract'],
    ['Look into Archive', 'See, search and check without unpacking', 'info', 'extract'],
    ['Convert Archive', 'Between ZIP, 7Z and TAR, change the password', 'transform', 'convert'],
  ] },
  { id: 'convert', title: 'File Conversion', icon: 'transform', tools: [
    ['Convert Any File', 'Shows every format that is possible', 'transform'],
  ] },
  { id: 'batch', title: 'Batch Processing', icon: 'layers' },
  { id: 'history', title: 'History', icon: 'history' },
  { id: 'settings', title: 'Settings', icon: 'settings' },
];

export const KINDS = { image: 'image', video: 'movie', audio: 'music_note', pdf: 'picture_as_pdf',
  document: 'description', ebook: 'menu_book', archive: 'folder_zip', subtitle: 'subtitles', unknown: 'draft' };
