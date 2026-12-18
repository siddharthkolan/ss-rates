package com.shreess.rateboard;

import android.app.Activity;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.os.Build;

/** App khulte hi: background check job schedule karo (agar pehle se nahi hai) aur Android 13+ par notification permission maango. */
class Sched {
    static void go(Activity a) {
        try {
            JobScheduler js = (JobScheduler) a.getSystemService(Activity.JOB_SCHEDULER_SERVICE);
            if (js.getPendingJob(1001) == null) {
                try {
                    js.schedule(new JobInfo.Builder(1001, new ComponentName(a, PollJob.class))
                        .setPeriodic(900000L)
                        .setPersisted(true)
                        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                        .build());
                } catch (Throwable t) { }
            }
        } catch (Throwable t) { }
        try {
            if (Build.VERSION.SDK_INT >= 33) a.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 1);
        } catch (Throwable t) { }
    }
}
