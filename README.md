# TempestEdit

Windows app to edit, convert and compress files. Everything runs on your own computer; no file is
uploaded.

**Status:** early development. Images, animations, PDF files, video and audio work. Documents,
ebooks and archives are planned and marked as *soon* in the app.

## What works

- Add files or whole folders; the type is recognised by content, not by file name
- Crop, rotate, resize, colour, label, convert and compress images: PNG, JPG, WebP, AVIF, TIFF and BMP (also reads ICO and
  still GIF)
- Create and edit animations frame by frame: order, durations, crop, text, colours, speed, fades
- Read GIF, WebP, APNG, AVIF and parts of videos; save as GIF, WebP, APNG, AVIF, MP4, WebM or as
  single frames in a ZIP file
- Make GIFs smaller with fewer colours, fewer frames and lossy compression
- Merge, reorder, turn, duplicate and delete PDF pages, also from several files and with images
- Split, extract and compress PDF files, with a preview of the compressed pages
- Protect PDF files with AES-256, set permissions, and remove protection with the right password
- Export PDF pages as PNG, JPG, TIFF or text, and take out the images they contain
- Cut, split, reorder and join videos and sound files, with a waveform and keys for every step
- Convert and compress videos (H.264, H.265, AV1, VP9 and older formats), also to a wanted file
  size; crop, turn, change speed, add text, a watermark, subtitles or other sound
- Convert audio to MP3, M4A, OGG, Opus, FLAC, ALAC, WAV, AIFF, AAC and WMA; normalize, remove noise
  and pauses, edit tags and covers, take the sound out of videos
- Cut and repack without conversion, so without any loss
- Convert and shift subtitle files, or take them out of videos
- Preview with the exact size and quality of the result before saving
- Many files at once, with progress, cancel and retry
- Searchable history; every entry can be repeated

Original files are never changed and existing files are never overwritten.

## Start

Double-click `TempestEdit.bat`. The first start installs the dependencies and downloads
[FFmpeg](https://www.gyan.dev/ffmpeg/builds/) (about 90 MB) into `bin`. Required: Windows 10/11
and Python 3.11 or newer.

Settings and history are in `%APPDATA%\TempestEdit`, temporary files in
`%LOCALAPPDATA%\TempestEdit`.

## Structure

| Folder | Content |
| --- | --- |
| `tempestedit/core` | File detection, job engine, frame store, FFmpeg, PDF, history, settings |
| `tempestedit/operations` | One module per operation, all with the same interface |
| `tempestedit/ui` | The interface, plain HTML and JavaScript modules |
| `tempestedit/bridge.py` | The functions the interface can call |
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
[PDFium](https://github.com/pypdfium2-team/pypdfium2) (BSD, Apache License 2.0). FFmpeg is downloaded separately and is
licensed under the GPL 3.0.
