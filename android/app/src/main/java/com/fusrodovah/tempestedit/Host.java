package com.fusrodovah.tempestedit;

import android.annotation.SuppressLint;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Environment;
import android.provider.DocumentsContract;
import android.util.Log;
import android.webkit.MimeTypeMap;

import androidx.core.content.FileProvider;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.util.ArrayList;
import java.util.Locale;

/** What the Python side (tempest_android.py) may ask of the phone. Lives as long as the process, unlike the activity. */
@SuppressLint("StaticFieldLeak")
public final class Host {
    static Context app;
    static volatile MainActivity activity;
    private static String address;

    private Host() { }

    /** Starts the program (once per process) and returns the address of its page. Slow the first time. */
    static synchronized String start() {
        if (address == null) {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(app));
            File output = new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "TempestEdit");
            address = module().callAttr("start", app.getFilesDir().getPath(), output.getPath(), app.getApplicationInfo().nativeLibraryDir).toString();
        }
        return address;
    }

    static PyObject module() {
        return Python.getInstance().getModule("tempest_android");
    }

    // Called from Python, on its threads

    public static void tell(String script) {
        MainActivity now = activity;
        if (now != null) now.tell(script);
    }

    /** Files the user chooses, copied into folder. Waits for the choice; empty if cancelled. */
    public static String[] choose(String[] kinds, boolean several, String folder) {
        MainActivity now = activity;
        return now == null ? new String[0] : now.files.choose(kinds, several, new File(folder));
    }

    private static String kind(String name) {
        String known = MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT));
        return known == null ? "application/octet-stream" : known;
    }

    private static Uri address(String path) {
        return FileProvider.getUriForFile(app, app.getPackageName() + ".results", new File(path));
    }

    /** Whether there is an app for it. */
    private static boolean go(Intent intent) {
        try {
            app.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return true;
        } catch (ActivityNotFoundException | SecurityException none) {
            return false;
        }
    }

    /** The list of apps, without this one. */
    private static Intent others(Intent intent) {
        return Intent.createChooser(intent, null).putExtra(Intent.EXTRA_EXCLUDE_COMPONENTS, new ComponentName[]{new ComponentName(app, MainActivity.class)})
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
    }

    public static boolean open(String path) {
        Intent view = new Intent(Intent.ACTION_VIEW).setDataAndType(address(path), kind(path)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        ResolveInfo usual = app.getPackageManager().resolveActivity(view, PackageManager.MATCH_DEFAULT_ONLY);
        if (usual == null) return false;
        String name = usual.activityInfo.packageName; // "android" is the question which app it should be
        return go(name.equals("android") || name.equals(app.getPackageName()) ? others(view) : view);
    }

    public static boolean share(String[] paths) {
        ArrayList<Uri> files = new ArrayList<>();
        String kind = null;
        for (String path : paths) {
            files.add(address(path));
            String own = kind(path);
            kind = kind == null || kind.equals(own) ? own : kind.split("/")[0].equals(own.split("/")[0]) ? own.split("/")[0] + "/*" : "*/*";
        }
        Intent send = new Intent(files.size() == 1 ? Intent.ACTION_SEND : Intent.ACTION_SEND_MULTIPLE).setType(kind).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        if (files.size() == 1) send.putExtra(Intent.EXTRA_STREAM, files.get(0)); else send.putParcelableArrayListExtra(Intent.EXTRA_STREAM, files);
        ClipData clip = ClipData.newRawUri(null, files.get(0)); // the permission to read goes along with it
        for (Uri file : files.subList(1, files.size())) clip.addItem(new ClipData.Item(file));
        send.setClipData(clip);
        return go(others(send));
    }

    /** Shows the folder with the results, or at least the downloads. */
    public static boolean folder() {
        Uri place = DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:Download/TempestEdit");
        return go(new Intent(Intent.ACTION_VIEW).setDataAndType(place, DocumentsContract.Document.MIME_TYPE_DIR)) || go(new Intent(DownloadManager.ACTION_VIEW_DOWNLOADS));
    }

    /** New files, for the gallery and other apps. */
    public static void finished(String[] paths) {
        MediaScannerConnection.scanFile(app, paths, null, null);
    }

    public static boolean url(String address) {
        return go(new Intent(Intent.ACTION_VIEW, Uri.parse(address)).addCategory(Intent.CATEGORY_BROWSABLE));
    }

    /** text: what is going on, or null when nothing needs the phone awake any more. */
    public static void keepAlive(String text) {
        KeepAlive.text = text;
        MainActivity now = activity;
        if (text != null && now != null) now.askForNotes();
        Intent service = new Intent(app, KeepAlive.class);
        try {
            if (text != null) app.startForegroundService(service);
            else if (KeepAlive.shown) app.stopService(service); // otherwise it ends itself: Android demands that it is shown first
        } catch (IllegalStateException refused) { // only allowed while the app is in front
            Log.w("TempestEdit", "Background work is not allowed now", refused);
        }
    }
}
