package cd.bisondeboutique.livbnb

import android.content.Context

/** Réglages enregistrés sur le téléphone : adresse du serveur BNB. */
object Prefs {
    private const val FILE = "livbnb"
    private const val KEY_SERVER = "server"
    private const val KEY_ASKED_LOCATION = "asked_location"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun serverUrl(ctx: Context): String? = prefs(ctx).getString(KEY_SERVER, null)

    fun setServerUrl(ctx: Context, url: String) {
        prefs(ctx).edit().putString(KEY_SERVER, url).apply()
    }

    fun askedLocation(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_ASKED_LOCATION, false)

    fun setAskedLocation(ctx: Context) {
        prefs(ctx).edit().putBoolean(KEY_ASKED_LOCATION, true).apply()
    }

    /** « 192.168.1.15/biso-nde-boutique » devient « http://192.168.1.15/biso-nde-boutique/ ». */
    fun normalize(raw: String): String? {
        var u = raw.trim()
        if (u.isEmpty()) return null
        if (!u.startsWith("http://", ignoreCase = true) && !u.startsWith("https://", ignoreCase = true)) u = "http://$u"
        u = u.substringBefore('#').substringBefore('?')
        if (u.endsWith("/index.html")) u = u.removeSuffix("index.html")
        if (!u.endsWith("/")) u += "/"
        return u
    }
}
