package com.fusrodovah.tempestedit;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;

/** Keeps the program awake while it works on files, while another app is in front. */
public class KeepAlive extends Service {
    static volatile String text; // null: nothing to do any more
    static volatile boolean shown;

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel("work", "Background work", NotificationManager.IMPORTANCE_LOW));
        Notification note = new Notification.Builder(this, "work")
                .setSmallIcon(R.drawable.ic_note).setContentTitle("TempestEdit").setContentText(text)
                .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE))
                .setOngoing(true).build();
        startForeground(1, note, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        shown = true;
        if (text == null) stopSelf();
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        shown = false;
        super.onDestroy();
    }

    @Override
    public void onTimeout(int startId, int type) {
        stopSelf(); // Android 15 allows six hours a day
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
