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
import android.os.Bundle
import android.os.Handler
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
 *
 * Si Android arrête puis relance le service (mémoire pleine), il reprend seul avec le jeton enregistré (Prefs).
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
        private const val HEARTBEAT_MS = 20_000L

        @Volatile var running = false
        @Volatile var lastFix = 0L
        @Volatile var lastSentOk = 0L
        @Volatile var lastError = ""
    }

    private var lm: LocationManager? = null
    private val net = Executors.newSingleThreadExecutor()
    private var server = ""
    @Volatile private var token = ""
    private var api = DEFAULT_API
    private var lastSent = 0L
    private var agent = ""
    private var last: Location? = null
    private var notified = ""
    private var status = ""
    private val main = Handler(Looper.getMainLooper())

    /** Toutes les 20 s, même à l'arrêt : position renvoyée (BNB la garde « fraîche ») et nouvelles missions vérifiées. */
    private val heartbeat = object : Runnable {
        override fun run() {
            val l = last
            if (l != null && SystemClock.elapsedRealtime() - lastSent >= HEARTBEAT_MS - 2_000) push(l)
            main.postDelayed(this, HEARTBEAT_MS)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        server = intent?.getStringExtra(EXTRA_SERVER) ?: Prefs.serverUrl(this) ?: ""
        if (intent?.hasExtra(EXTRA_TOKEN) == true) {
            intent.getStringExtra(EXTRA_AGENT)?.let { agent = it }
            intent.getStringExtra(EXTRA_TOKEN)?.let { if (it.isNotEmpty()) token = it }
            intent.getStringExtra(EXTRA_API)?.let { if (it.isNotEmpty()) api = it }
            if (token.isNotEmpty()) Prefs.setTracking(this, agent, token, api)
        } else if (token.isEmpty()) {
            // relance par Android (START_STICKY) : pas d'intent, on reprend le suivi enregistré
            Prefs.tracking(this)?.let {
                agent = it.agent
                token = it.token
                if (it.api.isNotEmpty()) api = it.api
            }
        }
        val notification = Notifs.tracking(this, agent, status)
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(Notifs.ID_TRACKING, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
            } else {
                startForeground(Notifs.ID_TRACKING, notification)
            }
        } catch (e: Exception) {
            // Android 14 et plus : impossible de démarrer le GPS en arrière-plan sans l'application ouverte
            lastError = e.message ?: "service"
            stopSelf()
            return START_NOT_STICKY
        }
        if (server.isEmpty() || !hasPermission() || token.isEmpty()) {
            lastError = when {
                server.isEmpty() -> "serveur"
                token.isEmpty() -> "session"
                else -> "permission"
            }
            stopSelf()
            return START_NOT_STICKY
        }
        if (lm == null) {
            startUpdates()
            main.postDelayed(heartbeat, HEARTBEAT_MS)
        }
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
        val providers = mutableListOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)
        if (Build.VERSION.SDK_INT >= 31 && manager.hasProvider(LocationManager.FUSED_PROVIDER)) providers.add(LocationManager.FUSED_PROVIDER)
        var best: Location? = null
        for (provider in providers) {
            try {
                // demandé même si le fournisseur est coupé : les positions arrivent dès que le livreur rallume la localisation
                manager.requestLocationUpdates(provider, MIN_TIME_MS, MIN_DISTANCE_M, this, Looper.getMainLooper())
                val known = manager.getLastKnownLocation(provider)
                val current = best
                if (known != null && (current == null || known.time > current.time)) best = known
            } catch (e: SecurityException) {
                lastError = "permission"
            } catch (e: IllegalArgumentException) {
                // fournisseur absent sur ce téléphone
            }
        }
        best?.let { if (System.currentTimeMillis() - it.time < 10 * 60_000) onLocationChanged(it) }
    }

    override fun onLocationChanged(location: Location) {
        lastFix = System.currentTimeMillis()
        val prev = last
        // garde la meilleure position : une position réseau imprécise ne remplace pas un GPS récent
        if (prev == null || location.accuracy <= prev.accuracy * 2 || location.time - prev.time > 30_000) last = location
        if (SystemClock.elapsedRealtime() - lastSent < MIN_SEND_MS) return
        push(last ?: location)
    }

    // Android 8 à 10 appellent ces trois méthodes sans implémentation par défaut : sans elles, l'application
    // s'arrête (AbstractMethodError) dès que le livreur coupe ou rallume la localisation.
    @Deprecated("Android 10 et moins")
    override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) {}

    override fun onProviderEnabled(provider: String) {}

    override fun onProviderDisabled(provider: String) {}

    private fun push(location: Location) {
        lastSent = SystemClock.elapsedRealtime()
        val body = JSONObject()
            .put("lat", location.latitude)
            .put("lng", location.longitude)
            .put("acc", location.accuracy.toDouble())
            .toString()
        try {
            net.execute { send(body) }
        } catch (e: Exception) {
            // service en cours d'arrêt
        }
    }

    /** Réponse de BNB : { online, token?, mission: { id, num, state, shop, commune, km, text } }. Sur le fil principal. */
    private fun handle(code: Int, text: String) {
        if (code == 401) {
            // session terminée ou livreur suspendu : plus de suivi tant qu'il ne s'est pas reconnecté
            lastError = "session"
            Prefs.clearTracking(this)
            stopSelf()
            return
        }
        val j = try { JSONObject(text) } catch (e: Exception) { return }
        j.optString("token").takeIf { it.isNotEmpty() && it != token }?.let {
            token = it
            Prefs.setToken(this, it)
        }
        if (!j.optBoolean("online", true)) {
            // le livreur est passé hors ligne (ou s'est déconnecté) : plus besoin du GPS
            stopSelf()
            return
        }
        val m = j.optJSONObject("mission")
        val st = if (m == null) getString(R.string.tracking_waiting) else m.optString("num") + " · " + m.optString("text")
        if (st != status) {
            status = st
            Notifs.updateTracking(this, agent, st)
        }
        if (m != null && m.optString("state") == "proposee") {
            val id = m.optString("id")
            if (id != notified) {
                notified = id
                if (!MainActivity.visible) {
                    val body = getString(R.string.mission_text, m.optString("num"), m.optString("shop"), m.optString("commune"), m.optDouble("km", 0.0))
                    Notifs.mission(this, getString(R.string.mission_title), body, id)
                }
            }
        }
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
            c.setRequestProperty("User-Agent", "LivBNB-Android/" + BuildConfig.VERSION_NAME)
            if (token.isNotEmpty()) c.setRequestProperty("Authorization", "Bearer $token")
            val cookie = CookieManager.getInstance().getCookie(server)
            if (cookie != null) c.setRequestProperty("Cookie", cookie)
            c.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = c.responseCode
            lastError = if (code in 200..299) "" else "HTTP $code"
            if (code in 200..299) lastSentOk = System.currentTimeMillis()
            val text = try {
                (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            } catch (e: Exception) {
                ""
            }
            main.post { if (running) handle(code, text) }
        } catch (e: Exception) {
            lastError = e.message ?: "réseau"
        } finally {
            conn?.disconnect()
        }
    }

    override fun onDestroy() {
        running = false
        main.removeCallbacksAndMessages(null)
        try {
            lm?.removeUpdates(this)
        } catch (e: Exception) {
            // rien à arrêter
        }
        net.shutdown()
        super.onDestroy()
    }
}
