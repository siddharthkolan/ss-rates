package com.shreess.scan;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import org.json.JSONObject;

/** Checks version.json on GitHub; offers a new APK. Android always needs the user to tap Install. */
class Updater {
    static final String FEED = "https://raw.githubusercontent.com/siddharthkolan/ss-rates/main/shreescan/apk/version.json";

    static void check(final Activity a, final boolean manual) {
        new Thread(() -> {
            try {
                String j = Net.get(FEED + "?x=" + System.currentTimeMillis(), 10000);
                final JSONObject o = new JSONObject(j);
                final int vc = o.getInt("versionCode");
                if (vc > BuildConfig.VERSION_CODE) {
                    a.runOnUiThread(() -> ask(a, o));
                } else if (manual) {
                    a.runOnUiThread(() -> Toast.makeText(a, "App already latest hai", Toast.LENGTH_SHORT).show());
                }
            } catch (Exception e) {
                if (manual) a.runOnUiThread(() -> Toast.makeText(a, "Update check nahi hua (internet?)", Toast.LENGTH_SHORT).show());
            }
        }).start();
    }

    static void ask(final Activity a, final JSONObject o) {
        if (a.isFinishing()) return;
        String notes = o.optString("notes", "");
        new AlertDialog.Builder(a)
            .setTitle("Naya version " + o.optString("versionName"))
            .setMessage(notes.isEmpty() ? "Shree Scan ka naya version aaya hai." : notes)
            .setPositiveButton("Update karo", (d, w) -> download(a, o))
            .setNegativeButton("Baad me", null)
            .show();
    }

    static void download(final Activity a, final JSONObject o) {
        final ProgressDialog pd = new ProgressDialog(a);
        pd.setMessage("Download ho raha hai...");
        pd.setCancelable(false);
        pd.show();
        new Thread(() -> {
            try {
                File f = new File(a.getExternalCacheDir(), "ShreeScan-update.apk");
                HttpURLConnection c = (HttpURLConnection) new URL(o.getString("url") + "?x=" + System.currentTimeMillis()).openConnection();
                c.setConnectTimeout(15000); c.setReadTimeout(30000);
                MessageDigest md = MessageDigest.getInstance("SHA-256");
                try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(f)) {
                    byte[] b = new byte[16384]; int n;
                    while ((n = in.read(b)) > 0) { out.write(b, 0, n); md.update(b, 0, n); }
                }
                StringBuilder sb = new StringBuilder();
                for (byte x : md.digest()) sb.append(String.format("%02x", x));
                if (!sb.toString().equalsIgnoreCase(o.getString("sha256"))) {
                    f.delete();
                    throw new IOException("checksum match nahi hua");
                }
                final File ff = f;
                a.runOnUiThread(() -> { pd.dismiss(); install(a, ff); });
            } catch (Exception e) {
                final String m = String.valueOf(e.getMessage());
                a.runOnUiThread(() -> { pd.dismiss(); Toast.makeText(a, "Update fail: " + m, Toast.LENGTH_LONG).show(); });
            }
        }).start();
    }

    static void install(Activity a, File f) {
        if (Build.VERSION.SDK_INT >= 26 && !a.getPackageManager().canRequestPackageInstalls()) {
            Toast.makeText(a, "Pehle 'Is source se install allow' ON karo, phir wapas aakar Update dabao", Toast.LENGTH_LONG).show();
            a.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + a.getPackageName())));
            return;
        }
        Uri u = FileProvider.getUriForFile(a, "com.shreess.scan.files", f);
        Intent i = new Intent(Intent.ACTION_VIEW);
        i.setDataAndType(u, "application/vnd.android.package-archive");
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        a.startActivity(i);
    }
}
