package cd.bisondeboutique.livbnb

import android.os.VibrationEffect
import android.os.Vibrator
import android.webkit.JavascriptInterface

/**
 * Pont entre la page LivBNB et le téléphone : la page l'appelle par window.LivBNBNative.
 * Les méthodes tournent sur un fil du WebView ; ce qui touche à l'écran passe par runOnUiThread.
 */
class NativeBridge(private val act: MainActivity) {

    @JavascriptInterface
    fun isNative(): Boolean = true

    @JavascriptInterface
    fun version(): String = BuildConfig.VERSION_NAME

    @JavascriptInterface
    fun server(): String = Prefs.serverUrl(act) ?: ""

    @JavascriptInterface
    fun isTracking(): Boolean = LocationService.running

    /** "ok", "wait", "off" (localisation coupée), "denied" (refusée) ou "ask". */
    @JavascriptInterface
    fun gpsState(): String = act.gpsState()

    /** agent : nom du livreur ; token : jeton de position remis par BNB ; api : chemin de l'API de position. */
    @JavascriptInterface
    fun startTracking(agent: String?, token: String?, api: String?) {
        act.runOnUiThread { act.startTracking(agent ?: "", token ?: "", api ?: "") }
    }

    @JavascriptInterface
    fun stopTracking() {
        act.runOnUiThread { act.stopTracking() }
    }

    /** Écran toujours allumé pendant une livraison (la page l'active et le désactive). */
    @JavascriptInterface
    fun keepScreenOn(on: Boolean) {
        act.runOnUiThread { act.keepScreenOn(on) }
    }

    /** false : Android peut couper LivBNB écran éteint ; la page propose alors openBatterySettings(). */
    @JavascriptInterface
    fun batteryOk(): Boolean = act.batteryOk()

    @JavascriptInterface
    fun openBatterySettings() {
        act.runOnUiThread { act.openBatterySettings() }
    }

    @JavascriptInterface
    fun notify(title: String?, text: String?) {
        Notifs.mission(act, title ?: "LivBNB", text ?: "")
        vibrate()
    }

    @JavascriptInterface
    fun vibrate() {
        val v = act.getSystemService(Vibrator::class.java) ?: return
        try {
            v.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 300, 150, 300), -1))
        } catch (e: Exception) {
            // vibreur absent ou refusé : sans importance
        }
    }

    @JavascriptInterface
    fun openSetup() {
        act.runOnUiThread { act.openSetup() }
    }

    @JavascriptInterface
    fun askLocation() {
        act.runOnUiThread { act.askLocation() }
    }

    @JavascriptInterface
    fun openLocationSettings() {
        act.runOnUiThread { act.openLocationSettings() }
    }
}
