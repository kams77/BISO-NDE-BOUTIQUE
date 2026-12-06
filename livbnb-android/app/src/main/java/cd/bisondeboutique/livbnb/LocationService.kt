package cd.bisondeboutique.livbnb

import android.Manifest
import android.annotation.SuppressLint
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.webkit.CookieManager
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

/**
 * Service au premier plan : lit le GPS du téléphone pendant que le livreur est en ligne
 * et envoie sa position au serveur BNB (/api/livbnb/position/), avec le jeton remis au livreur par BNB.
 */
class LocationService : Service(), LocationListener {

    companion object {
        const val EXTRA_SERVER = "server"
        const val EXTRA_AGENT = "agent"
        const val EXTRA_TOKEN = "token"
        const val EXTRA_API = "api"
        private const val DEFAULT_API = "api/livbnb/position/"
        private const val MIN_SEND_MS = 8_000L
        private const val MIN_TIME_MS = 5_000L
        private const val MIN_DISTANCE_M = 10f

        @Volatile var running = false
        @Volatile var lastFix = 0L
        @Volatile var lastError = ""
    }

    private var lm: LocationManager? = null
    private val net = Executors.newSingleThreadExecutor()
    private var server = ""
    private var token = ""
    private var api = DEFAULT_API
    private var lastSent = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        server = intent?.getStringExtra(EXTRA_SERVER) ?: Prefs.serverUrl(this) ?: ""
        val agent = intent?.getStringExtra(EXTRA_AGENT) ?: ""
        intent?.getStringExtra(EXTRA_TOKEN)?.let { if (it.isNotEmpty()) token = it }
        intent?.getStringExtra(EXTRA_API)?.let { if (it.isNotEmpty()) api = it }
        val notification = Notifs.tracking(this, agent)
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(Notifs.ID_TRACKING, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
            } else {
                startForeground(Notifs.ID_TRACKING, notification)
            }
        } catch (e: Exception) {
            lastError = e.message ?: "service"
            stopSelf()
            return START_NOT_STICKY
        }
        if (server.isEmpty() || !hasPermission()) {
            lastError = if (server.isEmpty()) "serveur" else "permission"
            stopSelf()
            return START_NOT_STICKY
        }
        if (lm == null) startUpdates()
        running = true
        return START_STICKY
    }

    private fun hasPermission(): Boolean =
        checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    @SuppressLint("MissingPermission")
    private fun startUpdates() {
        val manager = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        lm = manager
        var best: Location? = null
        for (provider in listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)) {
            try {
                if (manager.isProviderEnabled(provider)) {
                    manager.requestLocationUpdates(provider, MIN_TIME_MS, MIN_DISTANCE_M, this, Looper.getMainLooper())
                }
                val last = manager.getLastKnownLocation(provider)
                val current = best
                if (last != null && (current == null || last.time > current.time)) best = last
            } catch (e: SecurityException) {
                lastError = "permission"
            } catch (e: IllegalArgumentException) {
                // fournisseur absent sur ce téléphone
            }
        }
        best?.let { onLocationChanged(it) }
    }

    override fun onLocationChanged(location: Location) {
        lastFix = System.currentTimeMillis()
        val now = SystemClock.elapsedRealtime()
        if (now - lastSent < MIN_SEND_MS) return
        lastSent = now
        val body = JSONObject()
            .put("lat", location.latitude)
            .put("lng", location.longitude)
            .put("acc", location.accuracy.toDouble())
            .toString()
        net.execute { send(body) }
    }

    private fun send(body: String) {
        var conn: HttpURLConnection? = null
        try {
            // api est un chemin (/api/livbnb/position/) : il est résolu par rapport à l'adresse du serveur
            val c = URL(URL(server), api).openConnection() as HttpURLConnection
            conn = c
            c.requestMethod = "POST"
            c.connectTimeout = 10_000
            c.readTimeout = 10_000
            c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            c.setRequestProperty("X-BNB", "1")
            if (token.isNotEmpty()) c.setRequestProperty("Authorization", "Bearer " + token)
            val cookie = CookieManager.getInstance().getCookie(server)
            if (cookie != null) c.setRequestProperty("Cookie", cookie)
            c.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = c.responseCode
            lastError = if (code in 200..299) "" else "HTTP $code"
        } catch (e: Exception) {
            lastError = e.message ?: "réseau"
        } finally {
            conn?.disconnect()
        }
    }

    override fun onDestroy() {
        running = false
        try {
            lm?.removeUpdates(this)
        } catch (e: Exception) {
            // rien à arrêter
        }
        net.shutdown()
        super.onDestroy()
    }
}
