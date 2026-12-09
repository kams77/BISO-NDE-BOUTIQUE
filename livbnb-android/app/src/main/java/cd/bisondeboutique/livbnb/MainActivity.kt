package cd.bisondeboutique.livbnb

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.location.LocationManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.PowerManager
import android.provider.Settings
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.GeolocationPermissions
import android.webkit.RenderProcessGoneDetail
import android.provider.MediaStore
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.ProgressBar
import android.widget.Toast
import java.io.File
import java.util.Locale

/**
 * LivBNB Tracker : affiche l'écran livreur de la plateforme BNB (…/livbnb/) en plein écran
 * et lui donne accès au GPS, aux notifications, à la navigation guidée et aux mises à jour (voir NativeBridge).
 */
class MainActivity : Activity() {

    companion object {
        private const val REQ_LOCATION = 11
        private const val REQ_NOTIFICATIONS = 12
        private const val REQ_FILE = 13
        const val EXTRA_MISSION = "mission"
        private const val MAPS_PACKAGE = "com.google.android.apps.maps"
        private const val APK_MIME = "application/vnd.android.package-archive"
        private const val UPDATE_FILE = "livbnb-mise-a-jour.apk"

        /** L'écran LivBNB est affiché : le service ne double pas la notification que la page donne déjà. */
        @Volatile var visible = false
    }

    private lateinit var web: WebView
    private lateinit var progress: ProgressBar
    private var server = ""
    private var pending: Triple<String, String, String>? = null
    private var asking = false
    private var offline = false
    private var webDead = false
    private var pendingUpdate: String? = null
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var cameraFile: File? = null
    private var netCallback: ConnectivityManager.NetworkCallback? = null
    private var downloads: BroadcastReceiver? = null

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

        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG || BuildConfig.WEB_DEBUG)
        CookieManager.getInstance().setAcceptCookie(true)
        val settings = web.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.setGeolocationEnabled(true)
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        settings.setSupportMultipleWindows(false)
        settings.userAgentString = settings.userAgentString + " LivBNB-Android/" + BuildConfig.VERSION_NAME
        web.addJavascriptInterface(NativeBridge(this), "LivBNBNative")

        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val url = request?.url ?: return false
                if (isInside(url)) return false
                // itinéraire : navigation guidée de l'application de cartes
                if (isMapsLink(url)) {
                    openNavigation(url)
                    return true
                }
                // téléphone (tel:), WhatsApp, autre site… : application du téléphone
                if (!tryStart(Intent(Intent.ACTION_VIEW, url))) toast(R.string.no_app)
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

            /** Le moteur du WebView s'est arrêté (mémoire pleine) : on reconstruit l'écran au lieu de fermer l'application. */
            override fun onRenderProcessGone(view: WebView?, detail: RenderProcessGoneDetail?): Boolean {
                webDead = true
                (web.parent as? ViewGroup)?.removeView(web)
                web.destroy()
                recreate()
                return true
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onGeolocationPermissionsShowPrompt(origin: String?, callback: GeolocationPermissions.Callback?) {
                callback?.invoke(origin, hasLocationPermission(), false)
            }

            /** Photo de remise du colis : appareil photo ou galerie du téléphone. */
            override fun onShowFileChooser(view: WebView?, cb: ValueCallback<Array<Uri>>?, params: FileChooserParams?): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = cb
                return chooseFile(params)
            }
        }
        web.setDownloadListener { url, _, disposition, mime, _ -> download(url, disposition, mime) }

        if (savedInstanceState != null) web.restoreState(savedInstanceState)
        if (web.url == null) web.loadUrl(startUrl())
        askNotificationPermission()
        watchNetwork()
        watchDownloads()
    }

    private fun isInside(u: Uri): Boolean =
        (u.scheme == "http" || u.scheme == "https") && u.host == Uri.parse(server).host

    /** Le réseau revient pendant que la page « Serveur injoignable » est affichée : on recharge LivBNB. */
    private fun watchNetwork() {
        val cm = getSystemService(ConnectivityManager::class.java) ?: return
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                if (offline) runOnUiThread { if (::web.isInitialized && !webDead) web.loadUrl(startUrl()) }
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
        downloads?.let {
            try {
                unregisterReceiver(it)
            } catch (e: Exception) {
                // déjà retiré
            }
        }
        super.onDestroy()
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        // notification « Nouvelle mission » touchée : on affiche la mission tout de suite
        if (intent?.getBooleanExtra(EXTRA_MISSION, false) == true && ::web.isInitialized && !webDead) web.loadUrl(startUrl())
    }

    override fun onPause() {
        visible = false
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        visible = true
        // retour de « Changer de serveur »
        val now = Prefs.serverUrl(this)
        if (now != null && now != server && ::web.isInitialized && !webDead) {
            server = now
            web.loadUrl(startUrl())
        }
        // retour des réglages « Installer des applications inconnues » : on reprend la mise à jour
        pendingUpdate?.let { url ->
            if (packageManager.canRequestPackageInstalls()) {
                pendingUpdate = null
                installUpdate(url)
            }
        }
        checkUpdateDownload()
    }

    // ---------- itinéraires ----------

    private fun isMapsLink(u: Uri): Boolean =
        u.scheme == "geo" || u.scheme == "google.navigation" ||
            ((u.host ?: "").let { it == "maps.google.com" || it.endsWith("google.com") } && (u.path ?: "").startsWith("/maps"))

    /** Lien « geo: » ou ancien lien d'itinéraire : navigation guidée si la destination est lisible. */
    private fun openNavigation(u: Uri) {
        val dest = when (u.scheme) {
            "geo" -> u.schemeSpecificPart.substringBefore('?')
            "google.navigation" -> null
            else -> u.getQueryParameter("destination")
        }
        val parts = dest?.split(',')
        val lat = parts?.getOrNull(0)?.toDoubleOrNull()
        val lng = parts?.getOrNull(1)?.toDoubleOrNull()
        if (lat != null && lng != null && !(lat == 0.0 && lng == 0.0)) {
            val mode = when (u.getQueryParameter("travelmode")) {
                "two-wheeler" -> "l"
                "walking" -> "w"
                "bicycling" -> "b"
                else -> "d"
            }
            navigate(lat, lng, mode, "")
            return
        }
        if (tryStart(Intent(Intent.ACTION_VIEW, u).setPackage(MAPS_PACKAGE))) return
        if (!tryStart(Intent(Intent.ACTION_VIEW, u))) toast(R.string.no_maps)
    }

    /** Navigation guidée de Google Maps (mode l = deux-roues, d = voiture, b = vélo, w = à pied), sinon toute application de cartes. */
    fun navigate(lat: Double, lng: Double, mode: String, label: String) {
        val q = String.format(Locale.US, "%.6f,%.6f", lat, lng)
        val m = if (mode in setOf("l", "d", "b", "w")) mode else "d"
        if (tryStart(Intent(Intent.ACTION_VIEW, Uri.parse("google.navigation:q=$q&mode=$m")).setPackage(MAPS_PACKAGE))) return
        val lab = label.filter { it !in "()&?#" }.trim().take(60)
        val geo = "geo:$q?q=$q" + if (lab.isEmpty()) "" else "(" + Uri.encode(lab) + ")"
        if (!tryStart(Intent(Intent.ACTION_VIEW, Uri.parse(geo)))) toast(R.string.no_maps)
    }

    private fun tryStart(i: Intent): Boolean =
        try {
            startActivity(i)
            true
        } catch (e: Exception) {
            false
        }

    private fun toast(res: Int) {
        runOnUiThread { Toast.makeText(this, res, Toast.LENGTH_LONG).show() }
    }

    // ---------- téléchargements et mise à jour de l'application ----------

    private fun download(url: String, disposition: String?, mime: String?) {
        if (mime == APK_MIME || url.substringBefore('?').endsWith(".apk")) {
            installUpdate(url)
            return
        }
        val dm = getSystemService(DownloadManager::class.java) ?: return
        val name = URLUtil.guessFileName(url, disposition, mime)
        try {
            val req = DownloadManager.Request(Uri.parse(url))
                .setTitle(name)
                .setMimeType(mime)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name)
            CookieManager.getInstance().getCookie(url)?.let { req.addRequestHeader("Cookie", it) }
            dm.enqueue(req)
            toast(R.string.download_started)
        } catch (e: Exception) {
            toast(R.string.download_failed)
        }
    }

    private fun chooseFile(params: WebChromeClient.FileChooserParams?): Boolean {
        val pick = try {
            params?.createIntent() ?: Intent(Intent.ACTION_GET_CONTENT).setType("image/*")
        } catch (e: Exception) {
            Intent(Intent.ACTION_GET_CONTENT).setType("image/*")
        }
        pick.addCategory(Intent.CATEGORY_OPENABLE)
        val extra = ArrayList<Intent>()
        val photo = File(PhotoProvider.dir(this), "remise-${System.currentTimeMillis()}.jpg")
        val uri = PhotoProvider.uriFor(this, photo)
        val cam = Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, uri)
            .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        if (cam.resolveActivity(packageManager) != null) {
            cameraFile = photo
            extra.add(cam)
        }
        val chooser = Intent.createChooser(pick, getString(R.string.photo_choose)).putExtra(Intent.EXTRA_INITIAL_INTENTS, extra.toTypedArray())
        return try {
            @Suppress("DEPRECATION")
            startActivityForResult(chooser, REQ_FILE)
            true
        } catch (e: Exception) {
            fileCallback?.onReceiveValue(null)
            fileCallback = null
            toast(R.string.no_app)
            false
        }
    }

    @Deprecated("Activité sans AndroidX : résultat du choix de la photo")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQ_FILE) return
        val shot = cameraFile?.takeIf { it.exists() && it.length() > 0 }
        val result: Array<Uri>? = when {
            resultCode != RESULT_OK -> null
            data?.data != null || data?.clipData != null -> WebChromeClient.FileChooserParams.parseResult(resultCode, data)
            shot != null -> arrayOf(PhotoProvider.uriFor(this, shot))
            else -> null
        }
        fileCallback?.onReceiveValue(result)
        fileCallback = null
        cameraFile = null
    }

    /** Télécharge la nouvelle version de LivBNB depuis le serveur BNB puis ouvre l'installateur d'Android. */
    fun installUpdate(url: String) {
        if (!BuildConfig.SELF_UPDATE) return  // version Google Play : le Play Store s'en charge
        val abs = try {
            java.net.URL(java.net.URL(server), url).toString()
        } catch (e: Exception) {
            return
        }
        if (!packageManager.canRequestPackageInstalls()) {
            // Android demande une fois l'accord du livreur : « Autoriser cette source »
            pendingUpdate = abs
            toast(R.string.update_allow)
            if (!tryStart(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName")))) pendingUpdate = null
            return
        }
        val dm = getSystemService(DownloadManager::class.java) ?: return
        val old = Prefs.updateDownload(this)
        if (old >= 0) dm.remove(old)
        File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), UPDATE_FILE).delete()
        try {
            val req = DownloadManager.Request(Uri.parse(abs))
                .setTitle(getString(R.string.update_title))
                .setDescription(getString(R.string.update_text))
                .setMimeType(APK_MIME)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE)
                .setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, UPDATE_FILE)
            CookieManager.getInstance().getCookie(abs)?.let { req.addRequestHeader("Cookie", it) }
            Prefs.setUpdateDownload(this, dm.enqueue(req))
            toast(R.string.update_downloading)
        } catch (e: Exception) {
            toast(R.string.download_failed)
        }
    }

    @SuppressLint("UnspecifiedRegisterReceiverFlag")
    private fun watchDownloads() {
        val r = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                val id = intent?.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1L) ?: -1L
                if (id >= 0 && id == Prefs.updateDownload(this@MainActivity)) checkUpdateDownload()
            }
        }
        val f = IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE)
        try {
            if (Build.VERSION.SDK_INT >= 33) registerReceiver(r, f, Context.RECEIVER_EXPORTED) else registerReceiver(r, f)
            downloads = r
        } catch (e: Exception) {
            // la mise à jour sera proposée au retour dans l'application
        }
    }

    /** Mise à jour téléchargée : installateur d'Android (le livreur confirme). */
    private fun checkUpdateDownload() {
        val id = Prefs.updateDownload(this)
        if (id < 0) return
        val dm = getSystemService(DownloadManager::class.java) ?: return
        val status = try {
            dm.query(DownloadManager.Query().setFilterById(id))?.use { c ->
                if (c.moveToFirst()) c.getInt(c.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)) else -1
            } ?: -1
        } catch (e: Exception) {
            -1
        }
        when (status) {
            DownloadManager.STATUS_SUCCESSFUL -> {
                Prefs.setUpdateDownload(this, -1L)
                val uri = dm.getUriForDownloadedFile(id) ?: return
                val install = Intent(Intent.ACTION_VIEW)
                    .setDataAndType(uri, APK_MIME)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                if (!tryStart(install)) toast(R.string.download_failed)
            }
            DownloadManager.STATUS_FAILED, -1 -> {
                Prefs.setUpdateDownload(this, -1L)
                if (status == DownloadManager.STATUS_FAILED) toast(R.string.download_failed)
            }
        }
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

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (::web.isInitialized && !webDead) web.saveState(outState)
    }

    @Deprecated("Gardé pour Android 8 à 12 ; la touche Retour revient à l'écran précédent de la page")
    override fun onBackPressed() {
        // Historique → Mission ; sur l'écran principal, LivBNB passe en arrière-plan (le suivi continue) au lieu de se fermer
        val cur = if (::web.isInitialized && !webDead) web.url ?: "" else ""
        val root = offline || cur.isEmpty() || cur.substringBefore('#').let { it == startUrl() || it == startUrl() + "?t=mission" }
        when {
            root -> moveTaskToBack(true)
            web.canGoBack() -> web.goBack()
            else -> web.loadUrl(startUrl())
        }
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
<p style="color:#6b7280;font-size:13px">LivBNB ${esc(BuildConfig.VERSION_NAME)}</p>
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
        Prefs.clearTracking(this)
        stopService(Intent(this, LocationService::class.java))
    }

    /** Bouton « Autoriser la localisation » de la page. */
    fun askLocation() {
        deniedOnce = false
        if (hasLocationPermission()) return
        if (Prefs.askedLocation(this) && !shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_FINE_LOCATION)) {
            // refus définitif : seuls les réglages de l'application permettent de l'autoriser
            tryStart(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
        } else {
            requestLocation()
        }
    }

    fun openLocationSettings() {
        tryStart(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS))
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
