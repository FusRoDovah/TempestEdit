package com.fusrodovah.tempestedit;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.util.Log;
import android.webkit.MimeTypeMap;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.TimeUnit;

/**
 * The system's file chooser. Android hands out content addresses instead of paths, so what is chosen is copied into
 * the app's own folder, where the Python side can read it like any file. The originals are never touched.
 */
final class Files {
    static final int REQUEST = 7;
    private static final Intent NOTHING = new Intent();
    // Static: the activity may be made again while the chooser is open.
    private static final SynchronousQueue<Intent> ANSWER = new SynchronousQueue<>();
    private static final Object ONE_AT_A_TIME = new Object();
    private final Activity activity;

    Files(Activity activity) {
        this.activity = activity;
    }

    void answered(int result, Intent data) {
        Intent answer = result == Activity.RESULT_OK && data != null ? data : NOTHING;
        new Thread(() -> {
            try { ANSWER.offer(answer, 5, TimeUnit.SECONDS); } catch (InterruptedException ignored) { }
        }).start();
    }

    private Intent ask(Intent question) {
        synchronized (ONE_AT_A_TIME) {
            activity.runOnUiThread(() -> {
                try {
                    activity.startActivityForResult(question, REQUEST);
                } catch (ActivityNotFoundException none) {
                    answered(Activity.RESULT_CANCELED, null);
                }
            });
            try {
                Intent answer = ANSWER.poll(30, TimeUnit.MINUTES);
                return answer == null ? NOTHING : answer;
            } catch (InterruptedException stopped) {
                return NOTHING;
            }
        }
    }

    String[] choose(String[] kinds, boolean several, File folder) {
        Intent answer = ask(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(kinds.length == 1 ? kinds[0] : "*/*")
                .putExtra(Intent.EXTRA_MIME_TYPES, kinds).putExtra(Intent.EXTRA_ALLOW_MULTIPLE, several));
        List<Uri> chosen = new ArrayList<>();
        ClipData many = answer.getClipData();
        for (int i = 0; many != null && i < many.getItemCount(); i++) chosen.add(many.getItemAt(i).getUri());
        if (chosen.isEmpty() && answer.getData() != null) chosen.add(answer.getData());
        return bring(chosen, folder);
    }

    /** What another app gives: "Open with" or "Share". */
    static List<Uri> given(Intent intent) {
        List<Uri> found = new ArrayList<>();
        if (intent == null || intent.getAction() == null) return found;
        switch (intent.getAction()) {
            case Intent.ACTION_VIEW -> { if (intent.getData() != null) found.add(intent.getData()); }
            case Intent.ACTION_SEND -> { Uri one = intent.getParcelableExtra(Intent.EXTRA_STREAM); if (one != null) found.add(one); }
            case Intent.ACTION_SEND_MULTIPLE -> {
                List<Uri> all = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
                if (all != null) for (Uri one : all) if (one != null) found.add(one);
            }
            default -> { }
        }
        // Another app must not make this one read its own private files.
        found.removeIf(uri -> !"content".equals(uri.getScheme()) || String.valueOf(uri.getAuthority()).startsWith(Host.app.getPackageName()));
        return found;
    }

    String[] bring(List<Uri> files, File folder) {
        if (!files.isEmpty()) say(files.size() == 1 ? "Opening the file…" : "Opening " + files.size() + " files…");
        List<String> made = new ArrayList<>();
        for (Uri file : files) {
            String copied = bring(file, folder);
            if (copied != null) made.add(copied);
        }
        return made.toArray(new String[0]);
    }

    private void say(String text) {
        activity.runOnUiThread(() -> Toast.makeText(activity, text, Toast.LENGTH_SHORT).show());
    }

    /** Copy one file into folder; its path, or null. */
    private String bring(Uri from, File folder) {
        String name = null;
        try (Cursor row = activity.getContentResolver().query(from, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (row != null && row.moveToFirst()) name = row.getString(0);
        } catch (RuntimeException unknown) {
            Log.w("TempestEdit", "No name", unknown);
        }
        name = clean(name == null ? String.valueOf(from.getLastPathSegment()) : name);
        if (name.lastIndexOf('.') < 1) { // some apps give no ending
            String ending = MimeTypeMap.getSingleton().getExtensionFromMimeType(activity.getContentResolver().getType(from));
            if (ending != null) name += "." + ending;
        }
        File target = free(folder, name);
        File place = target.getParentFile();
        if (place == null || !(place.isDirectory() || place.mkdirs())) return null;
        try (InputStream in = activity.getContentResolver().openInputStream(from)) {
            if (in == null) throw new IOException("Nothing to read");
            try (OutputStream out = new FileOutputStream(target)) {
                byte[] part = new byte[1 << 18];
                for (int size; (size = in.read(part)) > 0; ) out.write(part, 0, size);
            }
            return target.getPath();
        } catch (IOException | RuntimeException problem) {
            Log.w("TempestEdit", "A file could not be copied", problem);
            if (target.exists() && !target.delete()) Log.w("TempestEdit", "A broken copy stays");
            say(target.getName() + " could not be opened");
            return null;
        }
    }

    private static String clean(String name) {
        String kept = name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", " ").trim().replaceAll("^\\.+", "");
        if (kept.length() > 120) {
            int dot = kept.lastIndexOf('.');
            String ending = dot > 0 && kept.length() - dot < 8 ? kept.substring(dot) : "";
            kept = kept.substring(0, 120 - ending.length()) + ending;
        }
        return kept.isEmpty() ? "File" : kept;
    }

    /** The results are named after the original, so a second file of the same name keeps its name in another folder. */
    private static File free(File folder, String name) {
        File file = new File(folder, name);
        for (int n = 2; file.exists(); n++) file = new File(new File(folder, String.valueOf(n)), name);
        return file;
    }
}
