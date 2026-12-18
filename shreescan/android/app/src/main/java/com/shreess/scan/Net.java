package com.shreess.scan;

import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;

class Net {
    static String get(String u, int timeoutMs) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        c.setConnectTimeout(timeoutMs); c.setReadTimeout(timeoutMs);
        c.setUseCaches(false);
        int code = c.getResponseCode();
        InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
        if (in == null) return "";
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] b = new byte[4096]; int n;
        while ((n = in.read(b)) > 0 && o.size() < 200000) o.write(b, 0, n);
        in.close();
        return o.toString("UTF-8");
    }

    /** True only when the URL really is a Shree Scan server (its /api/ping answers ok + version). */
    static boolean isShree(String base, int timeoutMs) {
        try {
            String r = get(base + "/api/ping", timeoutMs);
            return r.contains("\"ok\":true") && r.contains("\"version\"");
        } catch (Exception e) { return false; }
    }
}
