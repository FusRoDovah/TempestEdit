# TempestEdit

Windows and [Android](#android) app to edit, convert and compress files. Everything runs on your own computer or phone; no file is
uploaded.

## What works

- Add files or whole folders; the type is recognised by content, not by file name
- Crop, rotate, resize, colour, label, convert and compress images: PNG, JPG, WebP, AVIF, HEIC, JPEG XL, TIFF, BMP and ICO
  (also reads RAW photos of most cameras, SVG drawings and still GIF)
- Filters, pixel art, distortion, borders, round corners, reflections and captions for images and
  animations; remove or replace a background of one colour
- Put texts, logos and pictures on images, hide areas, make collages and grids, and split images into parts
- Remove objects from images and animations with AI that runs on your computer
- Record the screen, a window or an area as video or GIF, with the sound of the computer and your microphone
- See, change or remove image metadata without saving the picture again, and pick colours
- Create and edit animations frame by frame, see [GIF & Animation](#gif--animation)
- Merge, reorder, turn, duplicate and delete PDF pages, also from several files and with images
- Edit PDF files: texts, pictures, shapes, drawings, signatures, marks and comments; change or delete lines of existing text
- Add page numbers, headers, footers and watermarks, fill in forms, search, and change metadata
- Split, extract and compress PDF files, with a preview of the compressed pages
- Protect PDF files with AES-256, set permissions, and remove protection with the right password
- Recognise the text of scans and photos (OCR), and save searchable PDF files or plain text
- Compare two versions of a PDF side by side, and save the differences as a report
- Export PDF pages as PNG, JPG, TIFF or text, and take out the images they contain
- Cut, split, reorder and join videos and sound files, with a waveform and keys for every step
- Convert and compress videos (H.264, H.265, AV1, VP9 and older formats), also to a wanted file
  size and on request with the graphics card (NVIDIA, Intel, AMD); crop, turn, change speed, add text, a watermark, subtitles or other sound
- Convert audio to MP3, M4A, OGG, Opus, FLAC, ALAC, WAV, AIFF, AAC and WMA; normalize, remove noise
  and pauses, edit tags and covers, take the sound out of videos
- Cut and repack without conversion, so without any loss
- Convert and shift subtitle files, or take them out of videos
- Convert documents between Word, Excel, PowerPoint, OpenDocument, RTF, HTML, Markdown, CSV, text and PDF, see
  [Documents](#documents)
- Merge, split and shrink documents, and see, change or remove their metadata
- Convert ebooks between EPUB, Kindle, FB2, PDF and other formats, change their metadata and cover, and check EPUB
  files, see [Ebooks](#ebooks)
- Pack, open, unpack and convert archives, see [Archives](#archives)
- Convert any file on one page that shows what it can become
- Convert, compress, extract and pack from the [menu of Windows Explorer](#explorer-menu), and open files from “Send to”
- Preview with the exact size and quality of the result before saving
- Many files at once, with progress, cancel and retry
- Save settings as a preset, and use them again for any number of files
- Searchable history; every entry can be repeated

Original files are never changed and existing files are never overwritten.

## GIF & Animation

Reads GIF, WebP, APNG, AVIF, JPEG XL, images and parts of videos. Writes GIF, WebP, APNG, AVIF, MP4, WebM, MOV,
WhatsApp stickers, doorbell GIFs, sprite sheets, single frames as ZIP, and C arrays for small displays.

| | |
| --- | --- |
| Frames | Reorder, delete, duplicate, insert, replace, reverse, shuffle, select by number or time, set every duration |
| Time | Backwards, there and back, speed, total length, repeat, hold the last frame, loop count, fades, transitions between frames (crossfade, push, slide, wipe, circle) |
| Motion | Bring a still image to life: wave, zoom, pulse, shake, scroll, spin, swing, glitch and more |
| Picture | Crop, turn by any angle, resize, new canvas, remove the background, trim transparent edges |
| Effects | Colours, filters, pixel art with classic palettes, halftone, noise, swirl, waves, polaroid, reflection |
| Layers | Texts with any installed font, moving texts, counters, images and animations on top; blur, pixelate, cover or erase an area; remove objects with AI. All can be moved with the mouse and limited to some frames |
| Combine | Several animations side by side, below each other or as a grid; cut sprite sheets into frames |
| Optimize | Colours, 14 dithering methods, lossy compression, fewer frames, join equal frames |
| Inspect | Structure of a GIF file frame by frame; save what is left of damaged files |

## Documents

| From | To |
| --- | --- |
| DOCX, DOC, ODT, RTF, HTML, MD, TXT | PDF, PDF/A, each other, pages as PNG or JPG |
| XLSX, XLS, ODS, CSV | PDF, each other, HTML, Markdown, TXT |
| PPTX, PPT, ODP | PDF, each other, TXT, slides as PNG or JPG |
| PDF | DOCX, ODT and RTF (easy to edit, or with the same look), PPTX, ODP, HTML, Markdown, TXT |

Markdown, HTML, text, CSV and simple Excel tables need no other program; web pages become PDF files with
Microsoft Edge, without access to the internet unless you allow it. Everything else is done by
[LibreOffice](https://www.libreoffice.org/). If it is not installed, TempestEdit downloads it once when it is
needed for the first time (376 MB, 0.8 GB on the disk) into its own folder, without administrator rights. It can
be removed in the settings. Macros in documents are never run.

Converting between different programs can move line and page breaks. The preview shows the result before you
save it. For scanned PDF files, use Text Recognition in PDF Tools first.

## Ebooks

| From | To |
| --- | --- |
| EPUB, AZW3, MOBI, FB2 | each other, PDF, DOCX, ODT, HTML, Markdown, TXT |
| PDF, DOCX, ODT, HTML, MD, TXT | EPUB, AZW3, MOBI, FB2 |

EPUB files are read, written and checked by TempestEdit itself. For Kindle and FB2 files, and to make ebooks from
Word and OpenDocument files, it uses [Calibre](https://calibre-ebook.com/). Like LibreOffice it is downloaded once
when it is needed, if it is not installed (297 MB, 0.4 GB on the disk). Your Calibre library and its settings are
never touched.

Books with copy protection (DRM) are recognised and left alone.

## Archives

| | |
| --- | --- |
| Create | ZIP, 7Z, TAR, TAR.GZ, TAR.BZ2, TAR.XZ, GZ, BZ2, XZ; with password (ZIP, 7Z), hidden names (7Z) and in parts (ZIP, 7Z) |
| Open, unpack, convert from | all of these, and RAR, ZST, Z, CAB, ISO, WIM, ARJ, LZH |

The work is done by [7-Zip](https://www.7-zip.org/), which is included. Archives cannot write outside of their own
folder, links become copies of the file they point to, and the free space is checked before unpacking.

## Explorer menu

Switch it on in the installer or in the settings under *Windows Explorer Menu*. Then the right mouse button offers what fits to the kind of
file: *Convert to*, *Compress*, *Extract*, *Pack as ZIP* and the tools of TempestEdit, for up to 100 files at once. In
Windows 11 it is under *Show more options*.

The entries are only made for your user account, without administrator rights, and disappear when you switch them off.
The uninstaller does that for
you; if you use the ZIP file, do it before you delete TempestEdit.

## TempestHome

For TempestHome, Edit keeps `%APPDATA%\Tempest\activity\tempestedit.json` up to date with the files you processed last,
which Home shows on its dashboard. The file stays on this computer; *Share recent file work with TempestHome* in the settings
switches it off and removes it, and clearing the history empties it. Edit works the same without TempestHome.

## Android

The app is the same program with a layout for phones (Android 11 or newer, 64 bit). It works offline and has the tools for images,
GIF & animation, PDF, video, audio and subtitles, with previews, presets, queue and history.

- Install: download `TempestEdit-…-android.apk` from the [latest release](https://github.com/FusRoDovah/TempestEdit/releases/latest)
  on the phone and open it. Android asks once whether your browser may install apps.
- Choose files in the app, or share them with TempestEdit from another app. Results are in `Download/TempestEdit`.
- Long work goes on while you use other apps, with its progress in a notification.
- Only on the PC: documents, ebooks, archives, text recognition, removing objects with AI, the screen recorder, RAW photos,
  JPEG XL, and saving as HEIC (the app reads HEIC).

How it is built: [android/README.md](android/README.md).

## Start

**Installer:** download `TempestEdit-…-setup.exe` from the [latest release](https://github.com/FusRoDovah/TempestEdit/releases/latest) and
start it. It installs for your user account only, without administrator rights, and can add the entries for the right mouse
button. To update, start the installer of the new version; settings stay. Uninstall it in the list of apps of Windows.

**Without installation:** download the ZIP file, unpack it and start `TempestEdit.exe`.

FFmpeg and 7-Zip are included. Windows may warn about an unknown publisher,
because the program is not signed. Windows 10 needs the
[WebView2 runtime](https://developer.microsoft.com/microsoft-edge/webview2/), which is usually installed
already.

**From source:** double-click `TempestEdit.bat`. The first start installs the dependencies and downloads
[FFmpeg](https://www.gyan.dev/ffmpeg/builds/) (about 90 MB) and [7-Zip](https://github.com/ip7z/7zip/releases) into `bin`. Required: Windows 10/11
and Python 3.11 or newer.

Settings and history are in `%APPDATA%\TempestEdit`, temporary files in
`%LOCALAPPDATA%\TempestEdit`, where the downloaded LibreOffice, Calibre and AI model are as well.

## Structure

| Folder | Content |
| --- | --- |
| `tempestedit/core` | File detection, job engine, frame store, FFmpeg, PDF, documents, ebooks, archives, history, settings |
| `tempestedit/system` | Windows, 7-Zip, LibreOffice, Calibre, the AI model, screen recorder, Edge, fonts |
| `tempestedit/operations` | One module per operation, all with the same interface |
| `tempestedit/ui` | The interface, plain HTML and JavaScript modules |
| `tempestedit/conversions.py` | Which file can become what, over all operations |
| `tempestedit/handoff.py`, `menu.py` | The way from the Explorer menu to the jobs |
| `tempestedit/bridge.py` | The functions the interface can call |
| `tempestedit/mobile.py`, `android` | The Android app |
| `tools/ui` | Builds `app.css` with Tailwind, needed only after changing classes |

A new operation implements `Operation` from `operations/base.py` and is added to the list in
`operations/__init__.py`. Queue, parallel runs, cancel, output names and history then work by
themselves.

## Development

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
node --test "tests/*.mjs"
cd tools\ui && npm install && npm run build
```

`tools\build.py` (needs `pip install pyinstaller`) creates the release ZIP and the installer (`tools\setup`). Pushing a tag like `v0.9.0` tests,
builds and publishes it on GitHub, with the notes from `CHANGELOG.md`.

## Keys in the timelines and for PDF pages

| Key | |
| --- | --- |
| Space | Play or pause |
| ← → | Previous or next frame, with Shift five seconds in videos |
| I, O, S | Videos and sound: start here, end here, split here |
| Click, Shift, Ctrl | Select one, a range, or several |
| Delete | Delete the selection |
| Ctrl + D / Z / A | Duplicate, undo, select all |

## License

TempestEdit is free software under the [GNU General Public License 3.0](LICENSE).

Bundled fonts keep their own licenses: Space Grotesk and Space Mono (SIL Open Font License), Ubuntu
(Ubuntu Font Licence), Material Symbols (Apache License 2.0). PDF files are
handled by [pikepdf](https://github.com/pikepdf/pikepdf) with qpdf (MPL 2.0, Apache License 2.0) and
[PDFium](https://github.com/pypdfium2-team/pypdfium2) (BSD, Apache License 2.0). HEIC is handled by [pillow-heif](https://github.com/bigcat88/pillow_heif) (BSD) with libheif and libde265 (LGPL)
and x265 (GPL), RAW photos by [rawpy](https://github.com/letmaik/rawpy) (MIT) with LibRaw (LGPL), and SVG by
[resvg](https://github.com/linebender/resvg) (MPL 2.0 or MIT and Apache License 2.0). Text recognition uses Windows itself through
[PyWinRT](https://github.com/pywinrt/pywinrt) (MIT). FFmpeg is downloaded separately and is
licensed under the GPL 3.0. 7-Zip is licensed under the LGPL, with a restriction for its RAR code. LibreOffice is downloaded on demand from The Document Foundation (MPL 2.0),
and Calibre from its own website (GPL 3.0). JPEG XL is handled by
[pillow-jxl-plugin](https://github.com/Isotr0py/pillow-jpegxl-plugin) (GPL 3.0) with libjxl (BSD). Objects are removed with
[LaMa](https://github.com/advimman/lama) in the [version for ONNX](https://huggingface.co/Carve/LaMa-ONNX) (Apache License 2.0),
which is downloaded on demand (208 MB) and runs in [ONNX Runtime](https://onnxruntime.ai/) (MIT).

The Android app contains Python and [Chaquopy](https://chaquo.com/chaquopy/) (MIT), NumPy (BSD), lxml (BSD), the libraries for pictures
and PDF files named above without x265, and FFmpeg 7 with x264, x265 and other libraries (GPL 3.0) as built by
[youtubedl-android](https://github.com/yausername/youtubedl-android) from the packages of
[Termux](https://github.com/termux/termux-packages), where their sources are.
