package com.laskar784.lhbfault;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.speech.RecognizerIntent;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.ArrayList;

/**
 * LHB Fault Finder অ্যাপ।
 * সাইটের পাতা আর সব তথ্য অ্যাপের ভেতরেই রাখা (assets ফোল্ডারে), তাই নেট ছাড়াই চলে।
 * পাতাটা একটা নকল ঠিকানায় (appassets.androidplatform.net) খোলে, আর সেই ঠিকানার
 * প্রতিটা চাওয়া অ্যাপ নিজেই assets থেকে দিয়ে দেয়।
 */
public class MainActivity extends Activity {

    private static final String HOST = "appassets.androidplatform.net";
    private static final String START = "https://" + HOST + "/";
    private static final int REQ_SPEECH = 7;

    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);      // ভাষা আর রাতের রং মনে রাখার জন্য
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);

        web.addJavascriptInterface(new Bridge(), "AppBridge");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (!HOST.equals(u.getHost())) return null;
                return local(u.getPath());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                return openOutside(req.getUrl());
            }

            @SuppressWarnings("deprecation")
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return openOutside(Uri.parse(url));
            }
        });

        if (state == null || web.restoreState(state) == null) {
            web.loadUrl(START);
        }
    }

    // বাইরের কোনো লিংক থাকলে সেটা ফোনের ব্রাউজারে খোলে
    private boolean openOutside(Uri u) {
        if (HOST.equals(u.getHost())) return false;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u));
        } catch (ActivityNotFoundException ignored) {
        }
        return true;
    }

    // ঠিকানা দেখে assets থেকে ঠিক ফাইলটা দেওয়া
    private WebResourceResponse local(String path) {
        String file;
        String mime;
        if (path == null || path.equals("/") || path.equals("/index.html")) {
            file = "index.html";
            mime = "text/html";
        } else if (path.equals("/data")) {
            file = "data.json";
            mime = "application/json";
        } else if (path.equals("/manifest.webmanifest")) {
            file = "manifest.webmanifest";
            mime = "application/manifest+json";
        } else if (path.equals("/icon-192.png") || path.equals("/icon-512.png")
                || path.equals("/apple-touch-icon.png")) {
            file = path.substring(1);
            mime = "image/png";
        } else {
            return notFound();
        }
        try {
            return new WebResourceResponse(mime, "utf-8", getAssets().open(file));
        } catch (IOException e) {
            return notFound();
        }
    }

    private static WebResourceResponse notFound() {
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", null,
                new ByteArrayInputStream(new byte[0]));
    }

    private void js(String code) {
        web.evaluateJavascript(code, null);
    }

    /** পাতার JavaScript থেকে অ্যাপের কাজ চাওয়ার রাস্তা (লিংক কপি, মুখে বলে খোঁজা) */
    private class Bridge {
        @JavascriptInterface
        public void copyText(final String text) {
            runOnUiThread(() -> {
                ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
                if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("LHB Fault Finder", text));
            });
        }

        @JavascriptInterface
        public boolean canListen() {
            Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            return !getPackageManager().queryIntentActivities(i, 0).isEmpty();
        }

        @JavascriptInterface
        public void listen(final String lang) {
            runOnUiThread(() -> {
                Intent i = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                i.putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang);
                i.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
                try {
                    startActivityForResult(i, REQ_SPEECH);
                } catch (ActivityNotFoundException e) {
                    js("window.__appSpeech&&__appSpeech(null,'none')");
                }
            });
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_SPEECH) return;
        String text = null;
        if (resultCode == RESULT_OK && data != null) {
            ArrayList<String> list = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (list != null && !list.isEmpty()) text = list.get(0);
        }
        if (text != null) {
            js("window.__appSpeech&&__appSpeech(" + JSONObject.quote(text) + ")");
        } else {
            js("window.__appSpeech&&__appSpeech(null,'" + (resultCode == RESULT_OK ? "none" : "cancel") + "')");
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
