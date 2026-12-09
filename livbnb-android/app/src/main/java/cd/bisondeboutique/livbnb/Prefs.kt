package cd.bisondeboutique.livbnb

import android.content.Context

/** Réglages enregistrés sur le téléphone : adresse du serveur BNB et suivi en cours (pour reprendre après un redémarrage du service). */
object Prefs {
    private const val FILE = "livbnb"
    private const val KEY_SERVER = "server"
    private const val KEY_ASKED_LOCATION = "asked_location"
    private const val KEY_AGENT = "agent"
    private const val KEY_TOKEN = "token"
    private const val KEY_API = "api"
    private const val KEY_UPDATE = "update_id"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    /** Adresse enregistrée, sinon celle intégrée à l'application (BuildConfig.DEFAULT_SERVER), sinon null. */
    fun serverUrl(ctx: Context): String? =
        prefs(ctx).getString(KEY_SERVER, null) ?: normalize(BuildConfig.DEFAULT_SERVER)

    fun setServerUrl(ctx: Context, url: String) {
        prefs(ctx).edit().putString(KEY_SERVER, url).apply()
    }

    fun askedLocation(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_ASKED_LOCATION, false)

    fun setAskedLocation(ctx: Context) {
        prefs(ctx).edit().putBoolean(KEY_ASKED_LOCATION, true).apply()
    }

    /** Livreur suivi, jeton de position et chemin de l'API : relus si Android relance le service seul. */
    data class Tracking(val agent: String, val token: String, val api: String)

    fun tracking(ctx: Context): Tracking? {
        val p = prefs(ctx)
        val token = p.getString(KEY_TOKEN, null) ?: return null
        return Tracking(p.getString(KEY_AGENT, "") ?: "", token, p.getString(KEY_API, "") ?: "")
    }

    fun setTracking(ctx: Context, agent: String, token: String, api: String) {
        prefs(ctx).edit().putString(KEY_AGENT, agent).putString(KEY_TOKEN, token).putString(KEY_API, api).apply()
    }

    fun setToken(ctx: Context, token: String) {
        prefs(ctx).edit().putString(KEY_TOKEN, token).apply()
    }

    fun clearTracking(ctx: Context) {
        prefs(ctx).edit().remove(KEY_AGENT).remove(KEY_TOKEN).remove(KEY_API).apply()
    }

    /** Téléchargement de mise à jour en cours (identifiant du DownloadManager), -1 sinon. */
    fun updateDownload(ctx: Context): Long = prefs(ctx).getLong(KEY_UPDATE, -1L)

    fun setUpdateDownload(ctx: Context, id: Long) {
        prefs(ctx).edit().putLong(KEY_UPDATE, id).apply()
    }

    /** « bnb.example.cd » devient « https://bnb.example.cd/ » (« http:// » seulement dans la version de test). */
    fun normalize(raw: String?): String? {
        var u = raw?.trim() ?: return null
        if (u.isEmpty()) return null
        if (!u.startsWith("http://", ignoreCase = true) && !u.startsWith("https://", ignoreCase = true)) {
            u = (if (BuildConfig.ALLOW_HTTP) "http://" else "https://") + u
        }
        u = u.substringBefore('#').substringBefore('?')
        if (u.endsWith("/index.html")) u = u.removeSuffix("index.html")
        if (!u.endsWith("/")) u += "/"
        return u
    }
}
