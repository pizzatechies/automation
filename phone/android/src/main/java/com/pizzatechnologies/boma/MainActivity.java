package com.pizzatechnologies.boma;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Insets;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.window.OnBackInvokedDispatcher;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.Collections;

/** Boma's page in an app. It opens the Boma in your home, or the practice house that comes with the app. */
public final class MainActivity extends Activity {
    /** Files inside the app are served from this address. Android keeps it for that, so it is never a real website. */
    private static final String FILES = "https://appassets.androidplatform.net/";
    private static final String PRACTICE = "practice";
    private static final long PATIENCE_MS = 8000;
    private static final String IS_BOMA =
            "!!document.querySelector('meta[name=\"apple-mobile-web-app-title\"][content=\"Boma\"]')";

    private final Handler clock = new Handler(Looper.getMainLooper());
    private final Runnable giveUp = this::giveUp;
    private SharedPreferences saved;
    private WebView web;
    /** Boma's page is waiting for a file, such as a key a system asked for. */
    private ValueCallback<Uri[]> file;
    /** The home being opened, until its page has arrived. */
    private String opening;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        saved = getSharedPreferences("boma", MODE_PRIVATE);
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.dusk));
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setUserAgentString(settings.getUserAgentString() + " BomaApp/1.0");
        web.setWebViewClient(new Pages());
        web.setWebChromeClient(new Files());
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        }

        FrameLayout frame = new FrameLayout(this);
        frame.addView(web);
        setContentView(frame);
        if (Build.VERSION.SDK_INT >= 30) keepClearOfBars(frame);

        String home = saved.getString("home", null);
        if (PRACTICE.equals(home)) practice();
        else start(home == null ? "" : "open");
    }

    /** Leaves room for the status bar, the camera cut-out, the navigation bar and the keyboard. */
    private void keepClearOfBars(FrameLayout frame) {
        if (Build.VERSION.SDK_INT < 30) return;
        getWindow().setDecorFitsSystemWindows(false);
        frame.setOnApplyWindowInsetsListener((view, insets) -> {
            Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                    | WindowInsets.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsets.CONSUMED;
        });
    }

    /** Shows the first screen. "open" makes it go straight on to the saved home. */
    private void start(String state) {
        opening = null;
        clock.removeCallbacks(giveUp);
        web.loadUrl(FILES + "index.html#to=" + Uri.encode(saved.getString("last", "")) + "&state=" + state);
    }

    private void giveUp() {
        web.stopLoading();
        start("lost");
    }

    private void practice() {
        saved.edit().putString("home", PRACTICE).apply();
        web.loadUrl(FILES + "practice/index.html");
    }

    private void connect(String home) {
        saved.edit().putString("home", home).putString("last", home).apply();
        opening = home;
        clock.postDelayed(giveUp, PATIENCE_MS);
        web.loadUrl(home + "/");
    }

    /** What the pages ask the app to do. Only the app's own first screen may choose which home to open. */
    private void obey(Uri order) {
        String what = order.getEncodedSchemeSpecificPart();
        String page = web.getUrl();
        if (what.equals("home")) {
            saved.edit().remove("home").apply();
            // A fresh page, not a new address in the old one: Android's browser part then leaves less out of what it
            // tells screen readers. It can still leave things out, as it does in any app.
            recreate();
        } else if (page != null && page.startsWith(FILES + "index.html")) {
            if (what.equals("practice")) practice();
            else if (what.startsWith("connect?to=")) connect(Uri.decode(what.substring("connect?to=".length())));
        }
    }

    /** Back closes what is open over the page. When nothing is, it leaves the app. */
    private void back() {
        web.evaluateJavascript("(() => { const open = document.querySelector('dialog[open]');"
                + " if (open) open.dispatchEvent(new Event('cancel', { cancelable: true })); return !!open; })()",
                closed -> { if (!"true".equals(closed)) moveTaskToBack(true); });
    }

    @Override
    @SuppressLint("GestureBackNavigation") // Android 13 and newer use the callback registered in onCreate
    @SuppressWarnings("deprecation") // only Android 12 and older call this
    public void onBackPressed() {
        back();
    }

    private final class Files extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> chosen, FileChooserParams wanted) {
            if (file != null) file.onReceiveValue(null);
            file = chosen;
            try {
                startActivityForResult(wanted.createIntent(), 1);
            } catch (ActivityNotFoundException noPicker) {
                file = null;
                return false;
            }
            return true;
        }
    }

    @Override
    protected void onActivityResult(int asked, int result, Intent data) {
        if (file == null) return;
        file.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
        file = null;
    }

    @Override
    protected void onPause() {
        web.onPause();
        // Android writes cookies down only now and then. Without this, closing the app soon after signing in signs you out.
        CookieManager.getInstance().flush();
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
    }

    @Override
    protected void onDestroy() {
        clock.removeCallbacks(giveUp);
        web.destroy();
        super.onDestroy();
    }

    private final class Pages extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri to = request.getUrl();
            if ("boma-app".equals(to.getScheme())) {
                view.post(() -> obey(to)); // once this tap has been dealt with
                return true;
            }
            String home = saved.getString("home", PRACTICE);
            if (to.toString().startsWith(FILES) || to.toString().startsWith(home + "/")) return false;
            // Anything else is a website, and those belong in the browser.
            if ("https".equals(to.getScheme()) || "http".equals(to.getScheme())) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, to));
                } catch (ActivityNotFoundException noBrowser) {
                    return true;
                }
            }
            return true;
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            if (!request.getUrl().toString().startsWith(FILES)) return null;
            String path = request.getUrl().getPath();
            try {
                return new WebResourceResponse(type(path), "utf-8", getAssets().open("web" + path));
            } catch (IOException missing) {
                return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", Collections.emptyMap(),
                        new ByteArrayInputStream(new byte[0]));
            }
        }

        @Override
        public void onPageCommitVisible(WebView view, String url) {
            if (opening != null && url.startsWith(opening + "/")) clock.removeCallbacks(giveUp);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (opening == null || !url.startsWith(opening + "/")) return;
            opening = null;
            clock.removeCallbacks(giveUp);
            view.evaluateJavascript(IS_BOMA, answer -> {
                if ("true".equals(answer)) return;
                saved.edit().remove("home").apply();
                start("stranger");
            });
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame() && opening != null) start("lost");
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            handler.cancel();
            if (opening != null) start("unsafe");
        }

        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            recreate();
            return true;
        }
    }

    private static String type(String path) {
        switch (path.substring(path.lastIndexOf('.') + 1)) {
            case "html": return "text/html";
            case "js": return "text/javascript";
            case "css": return "text/css";
            case "png": return "image/png";
            case "woff2": return "font/woff2";
            case "webmanifest": return "application/manifest+json";
            default: return "text/plain";
        }
    }
}
