package com.shreess.rateboard;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONObject;

/** config.json me "notification" {show, id, title, text} dekhta hai. Naya id mile to phone me notification dikhata hai.
 *  Pehli baar (jab tak kuch save nahi) sirf id yaad rakhta hai, purani notification dobara nahi dikhata. */
class Notifier {
    static String cut(String s, int n) { return s.length() > n ? s.substring(0, n) : s; }

    static void show(Context c, String title, String text) {
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        int sdk = Build.VERSION.SDK_INT;
        if (sdk >= 26) nm.createNotificationChannel(new NotificationChannel("shop_msgs", "Shop messages", NotificationManager.IMPORTANCE_DEFAULT));
        Notification.Builder b = new Notification.Builder(c);
        if (sdk >= 26) b.setChannelId("shop_msgs");
        b.setSmallIcon(R.drawable.ic_stat)
            .setContentTitle(title)
            .setContentText(text)
            .setAutoCancel(true)
            .setStyle(new Notification.BigTextStyle().bigText(text));
        Intent i = new Intent(c, MainActivity.class);
        i.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        b.setContentIntent(PendingIntent.getActivity(c, 0, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
        nm.notify(1, b.build());
    }

    static void check(Context c) throws Exception {
        HttpURLConnection h = (HttpURLConnection) new URL("https://raw.githubusercontent.com/siddharthkolan/ss-rates/main/config.json?_=" + System.currentTimeMillis()).openConnection();
        h.setConnectTimeout(10000);
        h.setReadTimeout(10000);
        if (h.getResponseCode() != 200) return;
        InputStream in = h.getInputStream();
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        int n;
        while ((n = in.read(buf)) >= 0) o.write(buf, 0, n);
        in.close();
        JSONObject nf = new JSONObject(o.toString("UTF-8")).optJSONObject("notification");
        if (nf == null || !nf.optBoolean("show", false)) return;
        String id = nf.optString("id", "");
        if (id.length() == 0) return;
        SharedPreferences sp = c.getSharedPreferences("ss", 0);
        if (!sp.contains("last")) { sp.edit().putString("last", id).apply(); return; }
        if (id.equals(sp.getString("last", ""))) return;
        show(c, cut(nf.optString("title", "Shree SS Jewellers"), 60), cut(nf.optString("text", ""), 240));
        sp.edit().putString("last", id).apply();
    }
}
