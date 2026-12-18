package com.shreess.rateboard;

import android.app.Activity;
import android.os.Bundle;
import android.view.Window;
import android.view.WindowManager;
import android.webkit.WebSettings;
import android.webkit.WebView;

/** Shree SS Jewellers - rate board app. Full-screen WebView jo assets/index.html kholta hai.
 *  Screen hamesha on, status/navigation bar chhupe rehte hain. */
public class MainActivity extends Activity {
    private WebView web;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_FULLSCREEN);

        web = new WebView(this);
        web.setBackgroundColor(0xFFF6F2E9);   // cream, taaki load se pehle safed/kala flash na ho
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        // local page se bullion server ka feed seedha padhne ke liye (CORS bypass, jaise Cordova apps)
        s.setAllowFileAccessFromFileURLs(true);
        s.setAllowUniversalAccessFromFileURLs(true);
        s.setMediaPlaybackRequiresUserGesture(false);   // popup ki awaaz bina touch ke bhi
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);      // rates kabhi purane cache se na aayein
        web.setWebViewClient(new ExtClient(this));
        web.addJavascriptInterface(new Net(web), "SSNet");
        setContentView(web);
        web.loadUrl("file:///android_asset/index.html");

        if (Tv.isTv(this)) {
            // TV par: landscape, notification job nahi
            try { setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE); } catch (Throwable t) { }
        } else {
            // Phone par: portrait lock + background notification check (galti par bhi app crash nahi)
            try { setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT); } catch (Throwable t) { }
            try { Sched.go(this); } catch (Throwable t) { }
        }
    }

    /** Focus wapas aate hi system bars dobara chhupa do (immersive sticky). */
    @Override public void onWindowFocusChanged(boolean f) {
        super.onWindowFocusChanged(f);
        if (f) getWindow().getDecorView().setSystemUiVisibility(0x1706);
    }

    @Override protected void onPause() { super.onPause(); if (web != null) web.onPause(); }
    @Override protected void onResume() { super.onResume(); if (web != null) web.onResume(); }
}
