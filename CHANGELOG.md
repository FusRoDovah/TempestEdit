# Changelog

## 1.8.0

**New**

- TempestEdit for Android 11 and newer: images, GIFs, PDF files, video, audio and subtitles, edited on the phone itself and
  without internet. Download the APK file below on the phone and open it. Choose files in the app or share them from another one;
  results are in `Download/TempestEdit`. Documents, ebooks, archives, text recognition, AI and the screen recorder stay on the PC

## 1.7.0

**Easier to use**

- Home asks what you want to do with the files you added, and offers what fits to each kind. The tools are sorted by kind,
  with the most used ones first, and the search still finds all of them
- A tool opens where its options are, for example “Resize” at the size. If there is only one GIF, video or sound file, it is
  opened at once
- The navigation is shorter and in groups. “File Conversion” is now “Convert Files”, and “Batch Processing” is “Queue”
- When something is finished, “Show in Folder” leads to it. When something failed, the queue shows the reason at once
- The button to save stays in sight in Images, GIF & Animation, Video, Audio and Convert Files
- Images, GIF & Animation, Video and Audio: the options no longer hide in menus inside of menus. One button for each topic,
  like Size, Crop, Colours or Text, shows its few options at once, and rare ones are under a single “More options”.
  A dot marks what you changed, and “Reset” sets a topic back
- Images: “Add or Remove Things” is now “Text & Logo” and “Hide” beside the other options. PDF: one bar with all tools
- The button to save says the format, for example “Save as MP4”
- Labels are easier to read, and only the main button of a page is bright
- Images and GIF & Animation: the two lists of filters are one. The simple text of images is gone, “Text & Logo” does more

**Fixed**

- The window could stay empty after a cold start, because Windows refused some of the files of the page

## 1.6.0

**New**

- Tempest theme: corners and border widths follow the theme too, also on buttons and fields, and so do the scroll bars and
  the marks shown while dragging. The Classic look stays as it was

## 1.5.0

**New**

- With the Tempest theme, a theme that has animated background art shows it in place of the slimes, and translucent
  theme colors let it shine through the panels. Switch it off with “Show the theme's background art” in the settings;
  with Windows' animation effects off it stands still

## 1.4.0

**New**

- TempestHome shows the files you processed last on its dashboard. Switch it off with “Share recent file work with
  TempestHome” in the settings

## 1.3.0

**New**

- Settings → Appearance: the look “Tempest theme” uses the colours and fonts of the theme that all Tempest apps share.
  It can follow the global theme or use one of its own, and changes made in another Tempest app apply at once.
  TempestHome is not needed: the themes and their fonts are built in, and nothing is loaded from the internet.
  The classic look stays as it was and is still the default

## 1.2.0

**New**

- Installer: `TempestEdit-1.2.0-setup.exe` puts TempestEdit into the start menu and, if you like, into the menu of the right
  mouse button, the menu “Send to” and on the desktop. It needs no administrator rights. Uninstall it in the list of apps
  of Windows
- Settings tell you about new versions, on request also once a day. This is off until you switch it on

The ZIP file is still there for everybody who does not want to install anything.

**Good to know**

- Windows may warn about an unknown publisher, because the installer is not signed: “More info”, then “Run anyway”.
- In Windows 11 the entries of the right mouse button are under “Show more options”.

## 1.1.0

**New**

- Screen recordings have sound: what the computer plays (on from the start), your microphone, or both together.
  Nothing has to be installed for it

**Good to know**

- The microphone is off until you switch it on. The one chosen in the sound settings of Windows is used.
- The sound belongs to the whole computer, so music of other programs is recorded too.

## 1.0.0

**New**

- Presets: save the settings of a job under a name, in Batch Processing or in the history, and use them again for all
  files that fit. Passwords are never saved
- Transitions between the frames of an animation: push, slide, wipe and a growing circle, besides the crossfade
- Replace frames of an animation by another picture or animation
- Videos can be made by the graphics card (NVIDIA, Intel, AMD), which is several times faster. The choice appears if the
  card can do it: Video Tools, “Take your time”
- “TempestEdit” in the menu “Send to” of Windows (Settings)
- Choose the folder for temporary files, for example on a larger drive (Settings)
- Batch Processing shows the progress of all jobs together and opens the output folder

**Fixed**

- A smaller picture as the first frame no longer shrinks the whole animation. The file you opened first decides about the size

**Good to know**

- Files made by the graphics card are usually larger than those of the slower settings at the same quality.
- Graphics card encoding was tested with NVIDIA only.

## 0.14.0

**New**

- Remove objects from images and animations: paint over them, and an AI model (LaMa) fills in what could be behind them.
  It runs on your computer. The model is downloaded once when you use it for the first time (208 MB)
- Screen Recorder: record a monitor, a window or an area as a video, and make a GIF of it with one click.
  Ctrl + Alt + R or opening TempestEdit from the taskbar ends the recording
- JPEG XL: open it (also animated files), and save images as JPEG XL, on request without any loss
- Paint what has to stay when the background is removed, for example white parts in front of a white background
- Pixelate, blur, cover or erase exactly what you paint over, not only rectangles
- Riemersma dithering for GIFs and displays, which shows no rows or patterns

**Fixed**

- Remove Background finds the right colour by itself if the corners of a picture have different colours

**Good to know**

- The AI needs some seconds for every picture. In animations, frames that are the same in that place are only worked on once.
- Recordings have no sound so far.
- Animated JPEG XL files can be opened, but not saved.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.13.0

**New in Image Tools**

- Put texts, logos and other pictures on top of your images and move them with the mouse, or pixelate, blur, cover and erase areas.
  All added images can get the same, for example as a watermark
- Collages that arrange any pictures without cutting them, and images side by side, below each other or as a grid, with gaps,
  round corners and a colour or transparency behind
- Split an image into equal parts or tiles of a fixed size
- See camera, exposure, location, colour profile and hidden texts of an image
- Change description, author, copyright and date of JPG, PNG and WebP files, remove only the location, or remove everything.
  The picture is not saved again, so it loses no quality
- Pick exact colours from a picture as HEX, RGB and HSL, and see its main colours
- New sliders for exposure, gamma and the opacity of the whole picture, also for animations

**Fixed**

- Photos with camera settings can be saved as TIFF again. Before, this failed if metadata were kept
- Letters like ä, é and ß in metadata stay as they are in converted images

**Good to know**

- Removing metadata also removes the extra pictures and short videos that phones hide behind a JPG photo.
- Metadata of HEIC, AVIF, TIFF and RAW files can be read, but not changed.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.12.0

**New image formats**

- Open and save HEIC, the format of iPhone photos
- Open RAW photos of most cameras (DNG, CR2, CR3, NEF, ARW, ORF, RW2, RAF, PEF, SRW and others), with the white balance of the
  camera. Camera, date, settings and location are kept if you want that
- Open SVG drawings. They are drawn in the size you choose, so they stay sharp however large they get
- Save Windows icons (ICO) with all usual sizes in one file

All of them also work in File Conversion, GIF & Animation and PDF Tools, and in the Explorer menu.

**Good to know**

- RAW photos are developed automatically. Brightness, contrast and colours can be changed afterwards, but this does not
  replace a RAW developer like darktable.
- SVG files only show linked pictures from their own folder. Links to other places on the computer or in the network are ignored.
- Many programs outside of phones cannot open HEIC. JPG or WebP are safer for sharing.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.11.0

**New: text recognition (OCR)**

- Scanned PDF files become searchable: the pages keep their look, and their text can be found, marked and copied
- Photos and pictures of text become searchable PDF files or plain text, also under File Conversion
- Sideways and upside down pages are found and set upright, and pages that were scanned a little crooked are read, too
- See what was recognised on every page before you save it
- It uses the recognition that is part of Windows, so nothing is downloaded and nothing leaves your computer

**New: compare two PDF files**

- Both versions are shown side by side with everything that was removed or added
- Pages with the same text are also compared as pictures, so changed drawings and signatures are found
- Pages that were added or removed do not confuse the comparison
- Save the result as a PDF report

**Good to know**

- Windows can only recognise languages that are installed in its settings. "Add Languages" opens the right page.
- Recognised text is never perfect. Check numbers and names before you rely on them. Handwriting is mostly not read.
- Scans are compared as pictures. Two scans of the same paper always look a little different, so recognise
  their text first.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.10.0

**New: edit PDF files**

- Write texts, put pictures on a page, draw, add rectangles, ellipses, lines and arrows, and move everything with the mouse
- Change or delete a line of the text that is already there. The old text is really removed, and the rest of the page is
  checked to look exactly as before
- Highlight, underline and strike through text, and leave comments that other PDF programs can read
- Sign with the mouse, a pen or a photo of your signature, whose paper becomes transparent
- Undo and redo every step. If you like, additions stay comments that can be changed later

**New: for whole PDF documents**

- Page numbers, headers and footers with title, file name and date, also as roman numbers or only for some pages
- Watermarks with text or a picture, once or repeated over the page, on top or behind the content
- Fill in forms directly on the page, with all letters your fonts have, and make the result unchangeable if you want
- Read, zoom and search, see page sizes, fonts, protection and attached files, and change or remove metadata
- Save the files that are attached to a PDF

**Good to know**

- Changed lines get the most similar font of your computer, and the lines around them do not move. If a page cannot be
  changed cleanly, TempestEdit says so instead of damaging it.
- A box over a text only covers it. The text below stays in the file.
- A drawn signature is a picture, not a digital signature with a certificate.
- Arabic, Hebrew and Indian scripts cannot be written into a PDF yet.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.9.0

**New: File Conversion**

- One page for all kinds of files: add a file and see every format it can become
- A simple choice of quality, a preview for images, animations, documents and ebooks, and one click for all files that fit
- Convert videos to another container without any loss, or take out their sound as it is

**New: the menu of Windows Explorer**

- Right-click files to convert, compress, extract or pack them, or to open them in the right tool. Works with up to 100
  selected files and shows only what is possible for the kind of file
- Simple work only opens a small window with the progress. Results are saved next to the original
- It is off at first. Switch it on in the settings, where you can also choose the entries

**Fixed**

- The job list stopped working for animations with a fixed total length

**Good to know**

- In Windows 11 the entries are under “Show more options”, or press Shift while you right-click.
- If you delete TempestEdit, switch the menu off first. If you move it, start it once from its new place.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.8.0

**New: Archive Tools**

- Pack files and whole folders as ZIP, 7Z, TAR, TAR.GZ, TAR.BZ2, TAR.XZ, GZ, BZ2 or XZ: all in one archive, or one for each
- Protect ZIP and 7Z files with a password (AES-256), hide the file names in 7Z files, split archives into parts
- Look into archives, search in them, and unpack everything or only what you choose
- Opens RAR, ZST, CAB, ISO, WIM, ARJ and LZH files as well
- Unpack or convert many archives at once, check them for errors, change or remove their password

**Good to know**

- Unpacked files stay in their own folder, whatever names an archive contains. Files from the internet keep the mark
  that makes Windows careful with them.
- Windows Explorer may not open ZIP files with a password. 7-Zip and WinRAR do.
- RAR files can only be read, because the format does not allow more.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.7.0

**New: Ebook Tools**

- Convert between EPUB, Kindle (AZW3, MOBI) and FB2, and from these to PDF, Word, OpenDocument, HTML, Markdown and text
- Make ebooks from PDF, Word, OpenDocument, HTML, Markdown and text files, with chapters and a table of contents
- EPUB to PDF like a printed book: A5, page numbers, every chapter on a new page, bookmarks
- See and change title, authors, series, publisher, date, language, tags and description; add or replace the cover
- See the table of contents and check EPUB files for mistakes
- Save the cover, all pictures or all files of a book
- Preview of the original and of the result

**Improved**

- Large pictures in web pages and Markdown files no longer reach over the edge of the page in Word and
  OpenDocument files
- PDF files made from web pages and Markdown have bookmarks for their headings

**Good to know**

- Kindle and FB2 files, and Word files that become ebooks, need Calibre. If it is not installed, it is downloaded
  once when it is needed for the first time (297 MB, 0.4 GB on the disk) and can be removed in the settings. EPUB
  files work without it.
- Books with copy protection (DRM) cannot be opened, and TempestEdit does not remove such protection.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.6.0

**New: Document Tools**

- Convert between Word, Excel, PowerPoint, OpenDocument, RTF, HTML, Markdown, CSV, text and PDF, also PDF/A
- PDF to Word: either as flowing text with headings, lists, tables and pictures, or with the look of the original
- Merge documents into one PDF, Word or Excel file
- Split texts at their headings, spreadsheets into sheets, presentations into slides
- Make Word, Excel, PowerPoint and OpenDocument files smaller
- See, change or remove title, author and other metadata, also of PDF files
- Open documents that are protected with a password
- Preview of the original and of the result

**Good to know**

- Office documents need LibreOffice. If it is not installed, it is downloaded once when it is needed for the first
  time (376 MB, 0.8 GB on the disk) and can be removed in the settings. Markdown, HTML, text and CSV work without it.
- Line and page breaks can move when documents are converted. Scanned PDF files contain no text that could be converted.
- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.

## 0.5.0

First release as a ready-to-run program: unpack the ZIP file and start `TempestEdit.exe`.

**New in GIF & Animation**

- Reverse and shuffle all or selected frames, select frames by number or time
- Total length, repeat, hold the last frame, number of loops, crossfades
- Motions for still images and animations: wave, zoom, pulse, shake, scroll, spin, swing, glitch and more
- Layers that can be moved with the mouse: texts with any installed font, moving texts, counters, images and
  other animations, and areas to blur, pixelate, cover or erase
- Filters, pixel art, halftone, noise, distortion, borders, round corners, polaroid, reflection, captions
- Remove or replace a background, turn by any angle, change the canvas, trim transparent edges
- Put animations side by side, cut sprite sheets into frames or create them
- More dithering methods, colour tables per frame, join equal frames, complete frames
- Details of GIF files, and rescue of damaged ones
- Save as MOV, WhatsApp sticker, doorbell GIF, sprite sheet, C array, and frames in six formats
- The editor shows every change on the current frame right away

Most effects also work in Image Tools.

**Already included:** image, PDF, video and audio tools. Documents, ebooks and archives will follow.

**Good to know**

- Windows 10 or 11, 64 bit. The program is not signed, so Windows may warn about an unknown publisher.
- Erasing an area fills it from its surroundings. That works on even backgrounds, not on detailed ones.
