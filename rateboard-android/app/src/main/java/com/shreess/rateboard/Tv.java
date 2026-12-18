package com.shreess.rateboard;

import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Point;
import android.view.Display;
import android.view.WindowManager;

/** TV / TV box / stick hai ya nahi: leanback, television, touchscreen nahi, ya screen chaudi (width > height). */
class Tv {
    static boolean isTv(Context c) {
        try {
            PackageManager pm = c.getPackageManager();
            if (pm.hasSystemFeature("android.software.leanback")) return true;
            if (pm.hasSystemFeature("android.hardware.type.television")) return true;
            if (!pm.hasSystemFeature("android.hardware.touchscreen")) return true;
            // touchscreen hai: natural orientation me real display size check (x > y*1.3 => TV)
            Display d = ((WindowManager) c.getSystemService(Context.WINDOW_SERVICE)).getDefaultDisplay();
            Point p = new Point();
            d.getRealSize(p);
            int x = p.x, y = p.y;
            if ((d.getRotation() & 1) != 0) { int t = x; x = y; y = t; }
            return x * 3 > y * 4;
        } catch (Throwable t) {
            return false;
        }
    }
}
