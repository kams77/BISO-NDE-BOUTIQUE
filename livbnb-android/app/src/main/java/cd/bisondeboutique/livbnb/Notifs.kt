package cd.bisondeboutique.livbnb

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build

/** Notifications : nouvelles missions et position partagée. */
object Notifs {
    const val CH_MISSIONS = "missions"
    const val CH_TRACKING = "position"
    const val ID_TRACKING = 1
    private var nextId = 100

    fun createChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val missions = NotificationChannel(CH_MISSIONS, ctx.getString(R.string.ch_missions), NotificationManager.IMPORTANCE_HIGH)
        missions.description = ctx.getString(R.string.ch_missions_desc)
        missions.enableVibration(true)
        nm.createNotificationChannel(missions)
        val tracking = NotificationChannel(CH_TRACKING, ctx.getString(R.string.ch_tracking), NotificationManager.IMPORTANCE_LOW)
        tracking.description = ctx.getString(R.string.ch_tracking_desc)
        nm.createNotificationChannel(tracking)
    }

    private fun openApp(ctx: Context): PendingIntent {
        val intent = Intent(ctx, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        return PendingIntent.getActivity(ctx, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }

    fun tracking(ctx: Context, agent: String): Notification {
        createChannels(ctx)
        val base = ctx.getString(R.string.tracking_text)
        val text = if (agent.isBlank()) base else "$agent · $base"
        return Notification.Builder(ctx, CH_TRACKING)
            .setSmallIcon(R.drawable.ic_stat_truck)
            .setContentTitle(ctx.getString(R.string.tracking_title))
            .setContentText(text)
            .setOngoing(true)
            .setContentIntent(openApp(ctx))
            .build()
    }

    fun mission(ctx: Context, title: String, text: String) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return
        createChannels(ctx)
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val notification = Notification.Builder(ctx, CH_MISSIONS)
            .setSmallIcon(R.drawable.ic_stat_truck)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setCategory(Notification.CATEGORY_MESSAGE)
            .setAutoCancel(true)
            .setContentIntent(openApp(ctx))
            .build()
        synchronized(this) { nm.notify(nextId++, notification) }
    }
}
