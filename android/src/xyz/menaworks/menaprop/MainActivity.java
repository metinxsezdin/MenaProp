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
            }).setNegativeButton("Cancel", null).show();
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
