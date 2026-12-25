# TempestEdit for Android

The same Python program and the same pages as on the PC, without the parts that need Windows. Python runs inside the app
([Chaquopy](https://chaquo.com/chaquopy/)) and gives its pages to a WebView through a server that only this app can use.

| | |
| --- | --- |
| `app/src/main/java` | The window, the file chooser, opening and sharing results, background work |
| `app/src/main/python/tempest_android.py` | Starts the program, like `app.py` on the PC |
| `../tempestedit/mobile.py` | What replaces the window of the PC: the server and the functions that differ |
| `../tempestedit/system/phone.py` | What is left out on phones |
| `../tempestedit/ui/css/phone.css`, `js/phone.js` | The layout for phones |
| `native` | Builds Pillow, pillow-heif and pikepdf for Android, because nobody offers them |

- Files are copied into the app when they are chosen, because Android gives no direct access. The copies are removed at the next start.
- Results go to `Download/TempestEdit`. Since Android 11 this needs no permission, so older versions are not supported.
- FFmpeg comes from [youtubedl-android](https://github.com/yausername/youtubedl-android) (version 7, the PC has 8).

## Build

Needed: JDK 17, the Android SDK (platform 36), the NDK 30, Python 3.13 for Chaquopy, and Git Bash.

1. Once, and after changes to `native/versions.txt`: set `ANDROID_NDK` and an empty folder `WORK`, then
   `native/fetch.sh`, `native/build.sh arm64-v8a` and, for the emulator, `native/build.sh x86_64`. The results are in `wheels`.
2. `gradlew assembleDebug`, or `gradlew -Pabi=x86_64 assembleDebug` for the emulator.
3. `gradlew assembleRelease` signs with the key named in `~/.tempest/tempestedit-android-signing/signing.properties`
   (`storeFile`, `storePassword`, `keyAlias`), or in the file that `TEMPESTEDIT_SIGNING` names. Updates need the same key.

The version is the one of the PC program. To try the pages for phones on the PC, set `TEMPESTEDIT_PHONE=1` and start
`Server` of `mobile.py` with a stand-in for the phone, as `tests/test_mobile.py` does.
