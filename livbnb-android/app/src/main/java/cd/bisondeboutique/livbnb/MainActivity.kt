package cd.bisondeboutique.livbnb

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.location.LocationManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import android.os.PowerManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.GeolocationPermissions
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.ProgressBar

/**
 * LivBNB Tracker : affiche l'écran livreur de la plateforme BNB (…/livbnb/) en plein écran
 * et lui donne accès au GPS et aux notifications du téléphone (voir NativeBridge).
 */
class MainActivity : Activity() {

    companion object {
        private const val REQ_LOCATION = 11
        private const val REQ_NOTIFICATIONS = 12
        const val EXTRA_MISSION = "mission"
        private const val MAPS_PACKAGE = "com.google.android.apps.maps"

        /** L'écran LivBNB est affiché : le service ne double pas la notification que la page donne déjà. */
        @Volatile var visible = false
    }

    private lateinit var web: WebView
    private lateinit var progress: ProgressBar
    private var server = ""
    private var pending: Triple<String, String, String>? = null
    private var asking = false
    private var offline = false
    private var netCallback: ConnectivityManager.NetworkCallback? = null

    @Volatile
    private var deniedOnce = false

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val saved = Prefs.serverUrl(this)
        if (saved == null) {
            startActivity(Intent(this, SetupActivity::class.java))
            finish()
            return
        }
        server = saved
        setContentView(R.layout.activity_main)
        Notifs.createChannels(this)
        web = findViewById(R.id.web)
        progress = findViewById(R.id.progress)

        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        CookieManager.getInstance().setAcceptCookie(true)
        val settings = web.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.setGeolocationEnabled(true)
        settings.userAgentString = settings.userAgentString + " LivBNB-Android/" + BuildConfig.VERSION_NAME
        web.addJavascriptInterface(NativeBridge(this), "LivBNBNative")

        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val url = request?.url ?: return false
                val inside = (url.scheme == "http" || url.scheme == "https") && url.host == Uri.parse(server).host
                if (inside) return false
                // itinéraire : navigation guidée de Google Maps
                if (isMapsLink(url)) {
                    openNavigation(url)
                    return true
                }
                // téléphone (tel:), WhatsApp… : application du téléphone
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, url))
                } catch (e: Exception) {
                    // aucune application pour ce lien
                }
                return true
            }

            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                progress.visibility = View.VISIBLE
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                progress.visibility = View.GONE
                CookieManager.getInstance().flush()
                if (url != null && url.startsWith(server)) offline = false
            }

            override fun onReceivedError(view: WebView?, request: WebResourceRequest?, error: WebResourceError?) {
                if (request?.isForMainFrame == true) showOffline(error?.description?.toString() ?: "")
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onGeolocationPermissionsShowPrompt(origin: String?, callback: GeolocationPermissions.Callback?) {
                callback?.invoke(origin, hasLocationPermission(), false)
            }
        }

        if (savedInstanceState != null) web.restoreState(savedInstanceState) else web.loadUrl(startUrl())
        askNotificationPermission()
        watchNetwork()
    }

    /** Le réseau revient pendant que la page « Serveur injoignable » est affichée : on recharge LivBNB. */
    private fun watchNetwork() {
        val cm = getSystemService(ConnectivityManager::class.java) ?: return
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                if (offline) runOnUiThread { if (::web.isInitialized) web.loadUrl(startUrl()) }
            }
        }
        try {
            cm.registerDefaultNetworkCallback(cb)
            netCallback = cb
        } catch (e: Exception) {
            // sans suivi du réseau, le bouton « Réessayer » reste disponible
        }
    }

    override fun onDestroy() {
        netCallback?.let {
            try {
                getSystemService(ConnectivityManager::class.java)?.unregisterNetworkCallback(it)
            } catch (e: Exception) {
                // déjà retiré
            }
        }
        super.onDestroy()
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        // notification « Nouvelle mission » touchée : on affiche la mission tout de suite
        if (intent?.getBooleanExtra(EXTRA_MISSION, false) == true && ::web.isInitialized) web.loadUrl(startUrl())
    }

    override fun onPause() {
        visible = false
        super.onPause()
    }

    // ---------- itinéraires ----------

    private fun isMapsLink(u: Uri): Boolean =
        u.scheme == "geo" || u.scheme == "google.navigation" ||
            ((u.host ?: "").let { it == "maps.google.com" || it.endsWith("google.com") } && (u.path ?: "").startsWith("/maps"))

    /** « …/maps/dir/?api=1&destination=lat,lng&travelmode=two-wheeler » → navigation guidée de Google Maps. */
    private fun openNavigation(u: Uri) {
        val dest = if (u.scheme == "google.navigation" || u.scheme == "geo") null else u.getQueryParameter("destination")
        if (dest != null) {
            val mode = when (u.getQueryParameter("travelmode")) {
                "two-wheeler" -> "l"
                "walking" -> "w"
                "bicycling" -> "b"
                else -> "d"
            }
            val nav = Intent(Intent.ACTION_VIEW, Uri.parse("google.navigation:q=" + Uri.encode(dest) + "&mode=" + mode))
                .setPackage(MAPS_PACKAGE)
            if (tryStart(nav)) return
        }
        if (tryStart(Intent(Intent.ACTION_VIEW, u).setPackage(MAPS_PACKAGE))) return
        tryStart(Intent(Intent.ACTION_VIEW, u))
    }

    private fun tryStart(i: Intent): Boolean =
        try {
            startActivity(i)
            true
        } catch (e: Exception) {
            false
        }

    // ---------- écran et batterie ----------

    fun keepScreenOn(on: Boolean) {
        if (on) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    fun batteryOk(): Boolean {
        val pm = getSystemService(PowerManager::class.java) ?: return true
        return pm.isIgnoringBatteryOptimizations(packageName)
    }

    /** Demande à Android de laisser LivBNB fonctionner écran éteint (sinon certains téléphones coupent le GPS). */
    @SuppressLint("BatteryLife")
    fun openBatterySettings() {
        if (tryStart(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))) return
        tryStart(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
    }

    private fun startUrl(): String = server + "livbnb/"

    override fun onResume() {
        super.onResume()
        visible = true
        // retour de « Changer de serveur »
        val now = Prefs.serverUrl(this)
        if (now != null && now != server && ::web.isInitialized) {
            server = now
            web.loadUrl(startUrl())
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::web.isInitialized) web.saveState(outState)
    }

    @Deprecated("Gardé pour Android 8 à 12 ; la touche Retour revient à l'écran précédent de la page")
    override fun onBackPressed() {
        if (::web.isInitialized && web.canGoBack()) web.goBack() else super.onBackPressed()
    }

    private fun showOffline(reason: String) {
        offline = true
        val html = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="font-family:sans-serif;background:#f4f5f7;color:#1d2430;margin:0;padding:32px 24px">
<h2 style="margin-top:0">Serveur BNB injoignable</h2>
<p>Adresse : <b>${esc(server)}</b></p>
<p style="color:#6b7280">${esc(reason)}</p>
<p>Vérifiez que le téléphone est connecté (Wi-Fi ou données) et que le serveur BNB est démarré. La page se recharge seule quand la connexion revient.</p>
<p><a href="${esc(startUrl())}" style="display:block;background:#cf430f;color:#fff;text-align:center;padding:14px;border-radius:12px;text-decoration:none;font-weight:bold">Réessayer</a></p>
<p><a href="#" onclick="LivBNBNative.openSetup();return false" style="color:#cf430f;font-weight:bold">Changer de serveur</a></p>
</body></html>"""
        web.loadDataWithBaseURL(server, html, "text/html", "utf-8", null)
    }

    private fun esc(s: String): String =
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;")

    // ---------- permissions et position ----------

    fun hasLocationPermission(): Boolean =
        checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    private fun askNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFICATIONS)
        }
    }

    private fun requestLocation() {
        if (asking) return
        asking = true
        Prefs.setAskedLocation(this)
        requestPermissions(
            arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION),
            REQ_LOCATION
        )
    }

    /** Appelée par la page quand le livreur est en ligne. */
    fun startTracking(agent: String, token: String, api: String) {
        if (!hasLocationPermission()) {
            if (deniedOnce) return
            pending = Triple(agent, token, api)
            requestLocation()
            return
        }
        val intent = Intent(this, LocationService::class.java)
            .putExtra(LocationService.EXTRA_SERVER, server)
            .putExtra(LocationService.EXTRA_AGENT, agent)
            .putExtra(LocationService.EXTRA_TOKEN, token)
            .putExtra(LocationService.EXTRA_API, api)
        try {
            startForegroundService(intent)
        } catch (e: Exception) {
            LocationService.lastError = e.message ?: "service"
        }
    }

    /** Appelée par la page quand le livreur passe hors ligne ou se déconnecte. */
    fun stopTracking() {
        stopService(Intent(this, LocationService::class.java))
    }

    /** Bouton « Autoriser la localisation » de la page. */
    fun askLocation() {
        deniedOnce = false
        if (hasLocationPermission()) return
        if (Prefs.askedLocation(this) && !shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_FINE_LOCATION)) {
            // refus définitif : seuls les réglages de l'application permettent de l'autoriser
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
        } else {
            requestLocation()
        }
    }

    fun openLocationSettings() {
        try {
            startActivity(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS))
        } catch (e: Exception) {
            // réglage absent sur ce téléphone
        }
    }

    fun openSetup() {
        startActivity(Intent(this, SetupActivity::class.java).putExtra(SetupActivity.EXTRA_CHANGE, true))
    }

    fun gpsState(): String {
        if (!hasLocationPermission()) return if (deniedOnce) "denied" else "ask"
        val lm = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        val enabled = if (Build.VERSION.SDK_INT >= 28) {
            lm.isLocationEnabled
        } else {
            lm.isProviderEnabled(LocationManager.GPS_PROVIDER) || lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
        }
        if (!enabled) return "off"
        val fresh = System.currentTimeMillis() - LocationService.lastFix < 60_000
        return if (LocationService.running && fresh) "ok" else "wait"
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != REQ_LOCATION) return
        asking = false
        val p = pending
        pending = null
        if (hasLocationPermission()) {
            if (p != null) startTracking(p.first, p.second, p.third)
        } else {
            deniedOnce = true
        }
    }
}
