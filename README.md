# TempestEdit

Windows app to edit, convert and compress files. Everything runs on your own computer; no file is
uploaded.

**Status:** early development. Images and animations work. PDF, video, audio, documents, ebooks
and archives are planned and marked as *soon* in the app.

## What works

- Add files or whole folders; the type is recognised by content, not by file name
- Crop, rotate, resize, colour, label, convert and compress images: PNG, JPG, WebP, AVIF, TIFF and BMP (also reads ICO and
  still GIF)
- Create and edit animations frame by frame: order, durations, crop, text, colours, speed, fades
- Read GIF, WebP, APNG, AVIF and parts of videos; save as GIF, WebP, APNG, AVIF, MP4, WebM or as
  single frames in a ZIP file
- Make GIFs smaller with fewer colours, fewer frames and lossy compression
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
| `tempestedit/core` | File detection, job engine, frame store, FFmpeg, history, settings |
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
node --test tests/
cd tools\ui && npm install && npm run build
```

## Timeline keys

| Key | |
| --- | --- |
| Space | Play or pause |
| ← → | Previous or next frame |
| Click, Shift, Ctrl | Select one, a range, or several frames |
| Delete | Delete the selected frames |
| Ctrl + D / Z / A | Duplicate, undo, select all |

## License

TempestEdit is free software under the [GNU General Public License 3.0](LICENSE).

Bundled fonts keep their own licenses: Space Grotesk and Space Mono (SIL Open Font License), Ubuntu
(Ubuntu Font Licence), Material Symbols (Apache License 2.0). FFmpeg is downloaded separately and is
licensed under the GPL 3.0.
