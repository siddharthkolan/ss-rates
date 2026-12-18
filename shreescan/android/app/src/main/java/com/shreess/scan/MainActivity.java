package com.shreess.scan;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.*;
import android.widget.*;
import androidx.core.content.FileProvider;
import java.io.File;
import java.util.ArrayList;

public class MainActivity extends Activity {
    static final String RELAY = "https://scan.201-18-204-13.sslip.io";
    static final String DEF_LAN = "http://192.168.1.68:8765";

    FrameLayout root;
    WebView web;
    LinearLayout err;
    TextView errText, status;
    SharedPreferences sp;
    String current = "";          // origin currently loaded
    long pausedAt = 0;
    volatile int connectSeq = 0;
    ValueCallback<Uri[]> filePending;
    Uri camUri;
    static final int REQ_FILE = 11, REQ_PERM = 12;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        sp = getSharedPreferences("ss", MODE_PRIVATE);
        root = new FrameLayout(this);
        root.setBackgroundColor(Color.WHITE);
        setContentView(root);

        web = new WebView(this);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        setupWeb();

        status = new TextView(this);
        status.setText("Shree Scan jud raha hai...");
        status.setTextSize(16); status.setTextColor(Color.DKGRAY);
        status.setGravity(Gravity.CENTER);
        root.addView(status, new FrameLayout.LayoutParams(-1, -1));

        buildErrorView();

        if (Build.VERSION.SDK_INT >= 23 && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_PERM);

        connect(false);
        Updater.check(this, false);
    }

    void setupWeb() {
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setUserAgentString(s.getUserAgentString() + " ShreeScanApp/" + BuildConfig.VERSION_NAME);
        CookieManager.getInstance().setAcceptCookie(true);
        web.setBackgroundColor(Color.WHITE);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                String u = r.getUrl().toString();
                if (current.length() > 0 && u.startsWith(current)) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, r.getUrl())); } catch (Exception e) { }
                return true;
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) showError("Page load nahi hua. PC chalu hai? Internet ya WiFi theek hai?");
            }
            @Override public void onPageFinished(WebView v, String url) {
                if (err.getVisibility() != View.VISIBLE) { status.setVisibility(View.GONE); web.setVisibility(View.VISIBLE); }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(final PermissionRequest r) {
                runOnUiThread(() -> {
                    if (current.length() > 0 && r.getOrigin().toString().startsWith(current)) r.grant(r.getResources());
                    else r.deny();
                });
            }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (filePending != null) filePending.onReceiveValue(null);
                filePending = cb;
                ArrayList<Intent> extra = new ArrayList<>();
                try {
                    File f = File.createTempFile("cam", ".jpg", getExternalCacheDir());
                    camUri = FileProvider.getUriForFile(MainActivity.this, "com.shreess.scan.files", f);
                    Intent cam = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                    cam.putExtra(MediaStore.EXTRA_OUTPUT, camUri);
                    cam.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    extra.add(cam);
                } catch (Exception e) { camUri = null; }
                boolean captureOnly = p.isCaptureEnabled() && !extra.isEmpty();
                Intent chooser;
                if (captureOnly) {
                    chooser = extra.get(0);
                } else {
                    Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
                    pick.addCategory(Intent.CATEGORY_OPENABLE);
                    pick.setType("*/*");
                    String[] t = p.getAcceptTypes();
                    if (t != null && t.length > 0 && t[0] != null && t[0].length() > 0) {
                        pick.putExtra(Intent.EXTRA_MIME_TYPES, t);
                        pick.setType(t.length == 1 ? t[0] : "*/*");
                    }
                    if (p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                    chooser = Intent.createChooser(pick, "Photo / file chuno");
                    if (!extra.isEmpty() && acceptsImage(t)) chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, extra.toArray(new Intent[0]));
                }
                try { startActivityForResult(chooser, REQ_FILE); }
                catch (Exception e) { filePending = null; cb.onReceiveValue(null); return false; }
                return true;
            }
        });
        web.setDownloadListener((url, ua, cd, mime, len) -> {
            try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Exception e) { }
        });
    }

    static boolean acceptsImage(String[] t) {
        if (t == null || t.length == 0) return true;
        for (String x : t) if (x == null || x.isEmpty() || x.startsWith("image") || x.equals("*/*")) return true;
        return false;
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        if (req != REQ_FILE) { super.onActivityResult(req, res, data); return; }
        if (filePending == null) return;
        Uri[] out = null;
        if (res == RESULT_OK) {
            if (data != null && data.getClipData() != null) {
                int n = data.getClipData().getItemCount();
                out = new Uri[n];
                for (int i = 0; i < n; i++) out[i] = data.getClipData().getItemAt(i).getUri();
            } else if (data != null && data.getData() != null) {
                out = new Uri[]{data.getData()};
            } else if (camUri != null) {
                out = new Uri[]{camUri};
            }
        }
        filePending.onReceiveValue(out);
        filePending = null;
    }

    void buildErrorView() {
        err = new LinearLayout(this);
        err.setOrientation(LinearLayout.VERTICAL);
        err.setGravity(Gravity.CENTER);
        err.setPadding(48, 48, 48, 48);
        err.setBackgroundColor(Color.WHITE);
        errText = new TextView(this);
        errText.setTextSize(16); errText.setTextColor(Color.DKGRAY); errText.setGravity(Gravity.CENTER);
        err.addView(errText);
        Button retry = new Button(this); retry.setText("Dobara try karo");
        retry.setOnClickListener(v -> connect(false));
        err.addView(retry);
        Button addr = new Button(this); addr.setText("PC ka WiFi address badlo");
        addr.setOnClickListener(v -> askAddress());
        err.addView(addr);
        Button upd = new Button(this); upd.setText("App update check karo");
        upd.setOnClickListener(v -> Updater.check(this, true));
        err.addView(upd);
        err.setVisibility(View.GONE);
        root.addView(err, new FrameLayout.LayoutParams(-1, -1));
    }

    void showError(String m) {
        errText.setText(m + "\n\nPC ka address: " + sp.getString("lan", DEF_LAN) + "\nBahar ke liye: " + RELAY + "\n\nApp version " + BuildConfig.VERSION_NAME);
        err.setVisibility(View.VISIBLE);
        status.setVisibility(View.GONE);
        web.setVisibility(View.GONE);
    }

    void askAddress() {
        final EditText e = new EditText(this);
        e.setText(sp.getString("lan", DEF_LAN));
        new AlertDialog.Builder(this).setTitle("PC ka WiFi address").setMessage("Jaise http://192.168.1.68:8765")
            .setView(e)
            .setPositiveButton("Save", (d, w) -> {
                String v = e.getText().toString().trim();
                if (!v.startsWith("http")) v = "http://" + v;
                while (v.endsWith("/")) v = v.substring(0, v.length() - 1);
                sp.edit().putString("lan", v).apply();
                connect(false);
            }).setNegativeButton("Cancel", null).show();
    }

    /** Same WiFi as the PC -> use the PC directly. Otherwise -> go through the relay server. */
    void connect(final boolean silent) {
        final int seq = ++connectSeq;
        if (!silent) { err.setVisibility(View.GONE); status.setText("Shree Scan jud raha hai..."); status.setVisibility(View.VISIBLE); }
        new Thread(() -> {
            String lan = sp.getString("lan", DEF_LAN);
            String target = null;
            if (Net.isShree(lan, 1500)) target = lan;
            else if (Net.isShree(RELAY, 7000)) target = RELAY;
            final String t = target;
            runOnUiThread(() -> {
                if (seq != connectSeq || isFinishing()) return;
                if (t == null) {
                    if (!silent) showError("PC se connect nahi ho paya. Dukaan ka PC chalu aur Shree Scan khula hona chahiye.");
                    return;
                }
                if (silent && t.equals(current)) return;
                current = t;
                web.loadUrl(t + "/");
            });
        }).start();
    }

    @Override protected void onPause() { super.onPause(); pausedAt = System.currentTimeMillis(); }
    @Override protected void onResume() {
        super.onResume();
        // After a long break (e.g. phone left the shop WiFi) pick the right route again.
        if (pausedAt > 0 && System.currentTimeMillis() - pausedAt > 120000) connect(true);
    }

    @Override public void onBackPressed() {
        if (web.getVisibility() == View.VISIBLE && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override public void onRequestPermissionsResult(int c, String[] p, int[] r) { super.onRequestPermissionsResult(c, p, r); }
}
