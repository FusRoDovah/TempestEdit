// The navigation and everything the search on the start page can find.
// Sections without a page of their own are shown as planned.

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
    ['GIF Optimizer', 'Colours, lossy compression, fewer frames', 'compress'],
    ['Video to GIF', 'Choose a part, size and frame rate', 'movie'],
    ['Convert Animation', 'GIF, WebP, APNG, AVIF, MP4, WebM', 'transform'],
    ['Extract Frames', 'All or selected frames as PNG or JPG', 'folder_zip'],
  ] },
  { id: 'pdf', title: 'PDF Tools', icon: 'picture_as_pdf', planned: [
    'Merge PDF', 'Split PDF', 'Organize pages', 'Compress PDF', 'Protect and unlock PDF',
    'Edit PDF', 'PDF conversion', 'OCR'] },
  { id: 'video', title: 'Video Tools', icon: 'movie', planned: [
    'Convert video', 'Trim and merge video', 'Compress video', 'Subtitles', 'Video information'] },
  { id: 'audio', title: 'Audio Tools', icon: 'music_note', planned: [
    'Convert audio', 'Trim and merge audio', 'Normalize and effects', 'Audio tags'] },
  { id: 'document', title: 'Document Tools', icon: 'description', planned: [
    'Document to PDF', 'Convert documents', 'Extract text'] },
  { id: 'ebook', title: 'Ebook Tools', icon: 'menu_book', planned: [
    'Convert ebooks', 'Ebook metadata and covers', 'Validate EPUB'] },
  { id: 'archive', title: 'Archive Tools', icon: 'folder_zip', planned: [
    'Create archives', 'Extract archives', 'Convert archives'] },
  { id: 'convert', title: 'File Conversion', icon: 'transform', planned: [
    'One place to convert any file into every format that is possible for it'] },
  { id: 'batch', title: 'Batch Processing', icon: 'layers' },
  { id: 'history', title: 'History', icon: 'history' },
  { id: 'settings', title: 'Settings', icon: 'settings' },
];

export const KINDS = { image: 'image', video: 'movie', audio: 'music_note', pdf: 'picture_as_pdf',
  document: 'description', ebook: 'menu_book', archive: 'folder_zip', unknown: 'draft' };
