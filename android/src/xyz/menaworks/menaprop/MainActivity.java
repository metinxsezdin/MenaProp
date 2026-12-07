package xyz.menaworks.menaprop;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.app.AlertDialog;

/**
 * MenaProp companion: the companion page of a team PC in a WebView that fills the whole screen, under transparent
 * status and navigation bars (edge to edge). The page learns the bars' sizes as CSS variables (--sai-top/right/
 * bottom/left, in CSS pixels) and keeps its controls clear of them. Cloudflare Access's login and the pairing cookie
 * live in the WebView's own cookie store. Links outside the team's address and Cloudflare Access open in the browser.
 */
public class MainActivity extends Activity {
    static final String DEFAULT_URL = "https://mp1.menaworks.xyz/";
    static final int PICK = 1;
    WebView web;
    ValueCallback<Uri[]> pending;
    WindowInsets insets;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        Window w = getWindow();
        w.setDecorFitsSystemWindows(false);                // draw under the system bars
        w.setStatusBarColor(Color.TRANSPARENT);
        w.setNavigationBarColor(Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 29) {
            w.setNavigationBarContrastEnforced(false);
            w.setStatusBarContrastEnforced(false);
        }
        w.getDecorView().setBackgroundColor(Color.rgb(236, 236, 236));

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUserAgentString(s.getUserAgentString() + " MenaPropApp/1");
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);
        web.setBackgroundColor(Color.rgb(236, 236, 236));
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                String host = r.getUrl().getHost() == null ? "" : r.getUrl().getHost();
                String home = Uri.parse(homeUrl()).getHost();
                // the team's PCs (same domain) and Cloudflare Access stay in the app; anything else opens outside
                String dom = home == null ? "" : home.substring(home.indexOf('.') + 1);
                if (host.equals(home) || host.endsWith("." + dom) || host.endsWith(".cloudflareaccess.com")) return false;
                startActivity(new Intent(Intent.ACTION_VIEW, r.getUrl()));
                return true;
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                pushInsets();
                CookieManager.getInstance().flush();
                String home = Uri.parse(homeUrl()).getHost();
                if (home != null && home.equals(Uri.parse(url).getHost())) checkUpdate(false);   // signed in: look once
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (pending != null) pending.onReceiveValue(null);
                pending = cb;
                try {
                    startActivityForResult(p.createIntent(), PICK);
                } catch (Exception e) {
                    pending = null;
                    return false;
                }
                return true;
            }
        });
        web.setOnApplyWindowInsetsListener((v, in) -> {
            insets = in;
            pushInsets();
            return in;
        });
        // the side edges' back gesture would leave the app while rotating the model or opening the objects drawer:
        // Android lets an app keep up to 200 dp of each side edge for itself; the middle of both edges is kept
        web.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> keepEdges(r - l, b - t));
        setContentView(web);
        lightBars();
        if (saved != null) web.restoreState(saved);
        else web.loadUrl(homeUrl());
    }

    void keepEdges(int w, int h) {
        float d = getResources().getDisplayMetrics().density;
        int band = Math.min(h, (int) (200 * d)), edge = (int) (32 * d), top = Math.max(0, (h - band) / 2);
        java.util.List<android.graphics.Rect> rects = new java.util.ArrayList<>();
        rects.add(new android.graphics.Rect(0, top, edge, top + band));
        rects.add(new android.graphics.Rect(w - edge, top, w, top + band));
        web.setSystemGestureExclusionRects(rects);
    }

    /** Dark icons on the light page, and no navigation bar (the gesture line at the bottom): it shows for a moment
     *  when swiped up from the bottom edge and hides again. The status bar (clock, battery) stays. */
    void lightBars() {
        WindowInsetsController c = getWindow().getInsetsController();
        if (c != null) {
            int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            c.setSystemBarsAppearance(light, light);
            c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            c.hide(WindowInsets.Type.navigationBars());
        }
    }

    @Override
    public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (focus) lightBars();                            // back from another app or a dialog: hide it again
    }

    /** The system bars' and the display cutout's sizes, as CSS variables the page uses for its padding. */
    void pushInsets() {
        if (insets == null || web == null) return;
        android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
        // the on-screen keyboard: drawn edge to edge, Android does not shrink the page for it, so the page is told its
        // height (--kb-h) and moves the chat sheet above it
        android.graphics.Insets k = insets.getInsets(WindowInsets.Type.ime());
        float d = getResources().getDisplayMetrics().density;
        String js = String.format(java.util.Locale.ROOT,
            "(function(){var s=document.documentElement.style;s.setProperty('--sai-top','%.1fpx');"
            + "s.setProperty('--sai-right','%.1fpx');s.setProperty('--sai-bottom','%.1fpx');s.setProperty('--sai-left','%.1fpx');"
            + "s.setProperty('--kb-h','%.1fpx');document.documentElement.classList.add('mpapp');"
            + "document.documentElement.classList.toggle('kbopen',%s);window.dispatchEvent(new Event('resize'));})()",
            i.top / d, i.right / d, i.bottom / d, i.left / d, k.bottom / d, k.bottom > 0 ? "true" : "false");
        web.evaluateJavascript(js, null);
    }

    // ---------------------------------------------------------------- updating itself (2026-12-07)
    // The PC serves /MenaProp-Companion.json {versionCode, versionName, sha256} next to the APK. At most every 6 hours
    // (or when asked) the app reads it with the WebView's Cloudflare Access cookie; when the PC has a newer version it
    // asks, downloads the APK, checks its SHA-256 and hands it to Android's installer (Android asks once more: an app
    // installed from outside the Play Store can never update without that tap).
    static final String INSTALLED = "xyz.menaworks.menaprop.INSTALLED";
    boolean checking, waitingForPermission;
    org.json.JSONObject offered;

    String origin() {
        Uri u = Uri.parse(homeUrl());
        return u.getScheme() + "://" + u.getHost();
    }

    java.net.HttpURLConnection open(String path) throws java.io.IOException {
        java.net.HttpURLConnection c = (java.net.HttpURLConnection) new java.net.URL(origin() + path).openConnection();
        String cookie = CookieManager.getInstance().getCookie(origin());
        if (cookie != null) c.setRequestProperty("Cookie", cookie);
        c.setRequestProperty("User-Agent", "MenaPropApp/1 updater");
        c.setConnectTimeout(15000);
        c.setReadTimeout(60000);
        c.setInstanceFollowRedirects(false);              // a redirect means the Access login: not now
        return c;
    }

    long myVersion() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).getLongVersionCode();
        } catch (Exception e) {
            return 0;
        }
    }

    void checkUpdate(boolean asked) {
        SharedPreferences p = getSharedPreferences("menaprop", MODE_PRIVATE);
        if (checking || (!asked && System.currentTimeMillis() - p.getLong("checked", 0) < 6 * 3600 * 1000L)) return;
        checking = true;
        new Thread(() -> {
            String msg = null;
            try {
                java.net.HttpURLConnection c = open("/MenaProp-Companion.json");
                if (c.getResponseCode() != 200) throw new java.io.IOException("HTTP " + c.getResponseCode());
                String body = new String(readAll(c.getInputStream()), java.nio.charset.StandardCharsets.UTF_8);
                org.json.JSONObject info = new org.json.JSONObject(body);
                p.edit().putLong("checked", System.currentTimeMillis()).apply();
                if (info.getLong("versionCode") > myVersion()) {
                    runOnUiThread(() -> offer(info));
                } else if (asked) {
                    msg = "MenaProp is up to date (" + info.optString("versionName") + ").";
                }
            } catch (Exception e) {
                if (asked) msg = "Could not check for an update: " + e.getMessage();
            } finally {
                checking = false;
            }
            if (msg != null) {
                final String m = msg;
                runOnUiThread(() -> android.widget.Toast.makeText(this, m, android.widget.Toast.LENGTH_LONG).show());
            }
        }).start();
    }

    void offer(org.json.JSONObject info) {
        new AlertDialog.Builder(this).setTitle("MenaProp " + info.optString("versionName") + " is out")
            .setMessage("Download it from the PC and update the app now?")
            .setPositiveButton("Update", (d, b) -> update(info))
            .setNegativeButton("Later", null).show();
    }

    void update(org.json.JSONObject info) {
        if (!getPackageManager().canRequestPackageInstalls()) {   // once: allow this app to install its own update
            offered = info;
            waitingForPermission = true;
            android.widget.Toast.makeText(this, "Allow MenaProp to install apps, then come back.", android.widget.Toast.LENGTH_LONG).show();
            startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
            return;
        }
        android.widget.Toast.makeText(this, "Downloading the update…", android.widget.Toast.LENGTH_SHORT).show();
        new Thread(() -> {
            try {
                java.net.HttpURLConnection c = open("/MenaProp-Companion.apk");
                if (c.getResponseCode() != 200) throw new java.io.IOException("HTTP " + c.getResponseCode());
                byte[] apk = readAll(c.getInputStream());
                java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
                StringBuilder hex = new StringBuilder();
                for (byte x : md.digest(apk)) hex.append(String.format(java.util.Locale.ROOT, "%02x", x));
                if (!hex.toString().equalsIgnoreCase(info.optString("sha256"))) throw new java.io.IOException("the download is not the listed file");
                android.content.pm.PackageInstaller pi = getPackageManager().getPackageInstaller();
                android.content.pm.PackageInstaller.SessionParams sp = new android.content.pm.PackageInstaller.SessionParams(
                    android.content.pm.PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                sp.setAppPackageName(getPackageName());
                if (Build.VERSION.SDK_INT >= 31) sp.setRequireUserAction(android.content.pm.PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
                int id = pi.createSession(sp);
                try (android.content.pm.PackageInstaller.Session s = pi.openSession(id)) {
                    try (java.io.OutputStream o = s.openWrite("menaprop.apk", 0, apk.length)) {
                        o.write(apk);
                        s.fsync(o);
                    }
                    Intent done = new Intent(this, MainActivity.class).setAction(INSTALLED);
                    int flags = android.app.PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? android.app.PendingIntent.FLAG_MUTABLE : 0);
                    s.commit(android.app.PendingIntent.getActivity(this, 0, done, flags).getIntentSender());
                }
            } catch (Exception e) {
                runOnUiThread(() -> android.widget.Toast.makeText(this, "The update failed: " + e.getMessage(), android.widget.Toast.LENGTH_LONG).show());
            }
        }).start();
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (!INSTALLED.equals(i.getAction())) return;
        int st = i.getIntExtra(android.content.pm.PackageInstaller.EXTRA_STATUS, -999);
        if (st == android.content.pm.PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = i.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirm != null) startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } else if (st != android.content.pm.PackageInstaller.STATUS_SUCCESS) {
            String m = i.getStringExtra(android.content.pm.PackageInstaller.EXTRA_STATUS_MESSAGE);
            android.widget.Toast.makeText(this, "The update was not installed" + (m != null ? ": " + m : "."), android.widget.Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (waitingForPermission && offered != null && getPackageManager().canRequestPackageInstalls()) {
            waitingForPermission = false;
            update(offered);
        }
    }

    static byte[] readAll(java.io.InputStream in) throws java.io.IOException {
        try (java.io.InputStream s = in; java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream()) {
            byte[] buf = new byte[65536];
            for (int n; (n = s.read(buf)) > 0; ) b.write(buf, 0, n);
            return b.toByteArray();
        }
    }

    String homeUrl() {
        return getSharedPreferences("menaprop", MODE_PRIVATE).getString("url", DEFAULT_URL);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == PICK && pending != null) {
            pending.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(res, data));
            pending = null;
        }
    }

    /** Back closes what is open on the page first (the drawer, the panel, the open chat, the full viewer); only
     *  then it goes back a page, and at the first page it leaves the app. */
    @Override
    public void onBackPressed() {
        if (web == null) { super.onBackPressed(); return; }
        web.evaluateJavascript("(window.mpBack && window.mpBack()) ? 'y' : 'n'", res -> {
            if (res != null && res.contains("y")) return;
            if (web.canGoBack()) web.goBack();
            else finish();
        });
    }

    /** A long press on the page's empty corner is not needed: the address is changed from the menu key or here. */
    @Override
    public boolean onKeyLongPress(int keyCode, android.view.KeyEvent e) {
        if (keyCode == android.view.KeyEvent.KEYCODE_BACK) {
            askUrl();
            return true;
        }
        return super.onKeyLongPress(keyCode, e);
    }

    /** Another PC of the team (e.g. https://mp2.<domain>/): a long press on Back asks for it. */
    void askUrl() {
        EditText in = new EditText(this);
        in.setText(homeUrl());
        new AlertDialog.Builder(this).setTitle("MenaProp address").setView(in)
            .setPositiveButton("Open", (dlg, b) -> {
                String u = in.getText().toString().trim();
                if (u.startsWith("https://")) {
                    SharedPreferences.Editor ed = getSharedPreferences("menaprop", MODE_PRIVATE).edit();
                    ed.putString("url", u).apply();
                    web.loadUrl(u);
                }
            }).setNeutralButton("Check for update", (dlg, b) -> checkUpdate(true))
            .setNegativeButton("Cancel", null).show();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        if (web != null) web.saveState(out);
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();
    }
}
