package com.shreess.rateboard;

import android.app.job.JobParameters;
import android.app.job.JobService;

/** Har ~15 minute me background me chalta hai, config.json me nayi notification dekhta hai. */
public class PollJob extends JobService {
    @Override public boolean onStartJob(final JobParameters p) {
        new Thread(() -> {
            try { Notifier.check(PollJob.this); } catch (Throwable t) { }
            jobFinished(p, false);
        }).start();
        return true;
    }
    @Override public boolean onStopJob(JobParameters p) { return false; }
}
