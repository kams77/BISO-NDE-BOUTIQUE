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

    private fun openApp(ctx: Context, mission: Boolean = false): PendingIntent {
        val intent = Intent(ctx, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(MainActivity.EXTRA_MISSION, mission)
        return PendingIntent.getActivity(ctx, if (mission) 1 else 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }

    /** Notification permanente du partage de position ; status : étape de la mission en cours (texte de BNB). */
    fun tracking(ctx: Context, agent: String, status: String = ""): Notification {
        createChannels(ctx)
        val base = status.ifBlank { ctx.getString(R.string.tracking_text) }
        val text = if (agent.isBlank()) base else "$agent · $base"
        return Notification.Builder(ctx, CH_TRACKING)
            .setSmallIcon(R.drawable.ic_stat_truck)
            .setContentTitle(ctx.getString(R.string.tracking_title))
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openApp(ctx))
            .build()
    }

    fun updateTracking(ctx: Context, agent: String, status: String) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        nm.notify(ID_TRACKING, tracking(ctx, agent, status))
    }

    /** Nouvelle mission : notification sonore, même écran éteint ; key évite de notifier deux fois la même mission. */
    fun mission(ctx: Context, title: String, text: String, key: String? = null) {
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
            .setCategory(Notification.CATEGORY_CALL)
            .setAutoCancel(true)
            .setTimeoutAfter(180_000)
            .setContentIntent(openApp(ctx, true))
            .build()
        synchronized(this) { nm.notify(if (key != null) 1000 + (key.hashCode() and 0xFFFF) else nextId++, notification) }
    }
}
