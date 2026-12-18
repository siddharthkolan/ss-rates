package com.shreess.rateboard;

import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** Local page (file:) WebView me hi khulta hai. Baaki har link (WhatsApp, Instagram, Maps) phone ki apni app me. */
class ExtClient extends WebViewClient {
    private final Context ctx;
    ExtClient(Context c) { ctx = c; }

    @Override public boolean shouldOverrideUrlLoading(WebView v, String url) {
        if (url.startsWith("file:")) return false;
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(i);
        } catch (Exception e) { }
        return true;
    }
}
