package com.shreess.rateboard;

import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONObject;

/** JS bridge "SSNet": WebView ke XHR/fetch rok diye jayein (kuch TV boxes) to feed seedha Android se laata hai.
 *  Sirf https:// links, background thread par; jawab window.ssNet(status, text) se wapas. */
class Net {
    private final WebView web;
    Net(WebView w) { web = w; }

    @JavascriptInterface public void get(final String url) {
        if (url == null || !url.startsWith("https://")) return;
        new Thread(() -> {
            String text = "";
            int code = 0;
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
                c.setConnectTimeout(6000);
                c.setReadTimeout(6000);
                code = c.getResponseCode();
                if (code == 200) {
                    BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), "UTF-8"));
                    StringBuilder sb = new StringBuilder();
                    String line;
                    while ((line = r.readLine()) != null) sb.append(line).append('\n');
                    text = sb.toString();
                }
            } catch (Throwable t) {
                text = t.toString();
                code = -1;
            }
            try {
                final String js = "window.ssNet&&window.ssNet(" + code + "," + JSONObject.quote(text) + ")";
                web.post(() -> { try { web.evaluateJavascript(js, null); } catch (Throwable t) { } });
            } catch (Throwable t) { }
        }).start();
    }

    @JavascriptInterface public boolean tv() {
        try { return Tv.isTv(web.getContext()); } catch (Throwable t) { return false; }
    }
}
