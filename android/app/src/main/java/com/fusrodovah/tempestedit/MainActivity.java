package com.fusrodovah.tempestedit;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import java.util.List;

/** The window: TempestEdit's page in a WebView, with the back key, the system bars and the file chooser. */
public class MainActivity extends Activity {
    final Files files = new Files(this);
    private FrameLayout root;
    private WebView web;
    private String address;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        Host.activity = this;
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        getWindow().getAttributes().layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.base));
        waiting();
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets room = insets.getInsets(WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime() | WindowInsetsCompat.Type.systemBars());
            view.setPadding(room.left, room.top, room.right, room.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        setContentView(root);
        Intent given = saved == null ? getIntent() : null;
        new Thread(() -> {
            try {
                String found = Host.start();
                runOnUiThread(() -> show(found));
                open(given);
            } catch (RuntimeException problem) {
                Log.e("TempestEdit", "The program did not start", problem);
                runOnUiThread(() -> failed(problem));
            }
        }, "start").start();
    }

    private void waiting() {
        root.addView(new ProgressBar(this), new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER));
    }

    private void failed(Throwable problem) {
        TextView text = new TextView(this);
        text.setPadding(48, 96, 48, 48);
        text.setTextIsSelectable(true);
        text.setText("TempestEdit could not start.\n\n" + problem.getMessage());
        root.removeAllViews();
        root.addView(text);
    }

    /** Files from another app: copied, then given to the page. */
    private void open(Intent intent) {
        List<Uri> given = Files.given(intent);
        if (given.isEmpty()) return;
        String[] copied = files.bring(given, new java.io.File(Host.module().callAttr("originals").toString()));
        if (copied.length > 0) Host.module().callAttr("given", (Object) copied);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        new Thread(() -> { Host.start(); open(intent); }, "open").start();
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void show(String found) {
        if (isDestroyed()) return;
        address = found;
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web = new WebView(this);
        web.setBackgroundColor(Color.TRANSPARENT);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMediaPlaybackRequiresUserGesture(false); // the player is started by the page after a tap
        settings.setTextZoom(100);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !request.getUrl().toString().startsWith(address.substring(0, address.lastIndexOf('/')));
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                recreate();
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient());
        root.removeAllViews();
        root.addView(web);
        web.loadUrl(found);
    }

    /** Once, at the first longer work: without it that work goes on as well, but unseen. */
    void askForNotes() {
        if (Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        if (getPreferences(MODE_PRIVATE).getBoolean("asked", false)) return;
        getPreferences(MODE_PRIVATE).edit().putBoolean("asked", true).apply();
        runOnUiThread(() -> requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1));
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] names, int[] results) {
        super.onRequestPermissionsResult(request, names, results);
        if (KeepAlive.text != null) Host.keepAlive(KeepAlive.text); // shown now
    }

    void tell(String script) {
        runOnUiThread(() -> { if (web != null) web.evaluateJavascript(script, null); });
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == Files.REQUEST) files.answered(result, data);
    }

    /** From a tool to the start page, and from there the app goes away. Its work goes on. */
    @Override
    @SuppressWarnings("deprecation")
    @SuppressLint("GestureBackNavigation")
    public void onBackPressed() {
        if (web == null) { super.onBackPressed(); return; }
        web.evaluateJavascript("window.appBack ? window.appBack() : false", done -> { if (!"true".equals(done)) moveTaskToBack(true); });
    }

    @Override
    protected void onDestroy() {
        if (Host.activity == this) Host.activity = null;
        if (web != null) { root.removeAllViews(); web.destroy(); web = null; }
        super.onDestroy();
    }
}
