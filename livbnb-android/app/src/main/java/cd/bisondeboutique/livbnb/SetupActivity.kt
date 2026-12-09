package cd.bisondeboutique.livbnb

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

/** Premier lancement (ou « Changer de serveur ») : adresse du serveur BNB, vérifiée avant d'être enregistrée. */
class SetupActivity : Activity() {

    companion object {
        const val EXTRA_CHANGE = "change"
    }

    private lateinit var input: EditText
    private lateinit var status: TextView
    private lateinit var ok: Button
    private lateinit var anyway: Button
    private var candidate: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_setup)
        input = findViewById(R.id.server)
        status = findViewById(R.id.status)
        ok = findViewById(R.id.ok)
        anyway = findViewById(R.id.anyway)
        Prefs.serverUrl(this)?.let { input.setText(it) }
        findViewById<TextView>(R.id.version).text = getString(R.string.setup_version, BuildConfig.VERSION_NAME)
        ok.setOnClickListener { check() }
        anyway.setOnClickListener { candidate?.let { save(it) } }
        input.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_GO) {
                check()
                true
            } else {
                false
            }
        }
    }

    private fun check() {
        val url = Prefs.normalize(input.text.toString())
        if (url == null) {
            status.setText(R.string.setup_empty)
            return
        }
        if (!BuildConfig.ALLOW_HTTP && !url.startsWith("https://", ignoreCase = true)) {
            status.setText(R.string.setup_https)  // version finale : connexion chiffrée obligatoire
            return
        }
        candidate = url
        ok.isEnabled = false
        anyway.visibility = View.GONE
        status.setText(R.string.setup_checking)
        thread {
            val problem = probe(url)
            runOnUiThread {
                ok.isEnabled = true
                if (problem == null) {
                    save(url)
                } else {
                    status.text = getString(R.string.setup_failed, problem)
                    anyway.visibility = View.VISIBLE
                }
            }
        }
    }

    /** Renvoie null si l'adresse répond comme un serveur BNB, sinon la raison de l'échec. */
    private fun probe(url: String): String? {
        var conn: HttpURLConnection? = null
        return try {
            val c = URL(url + "api/ping/").openConnection() as HttpURLConnection
            c.setRequestProperty("User-Agent", "LivBNB-Android/" + BuildConfig.VERSION_NAME)
            conn = c
            c.connectTimeout = 8_000
            c.readTimeout = 8_000
            val code = c.responseCode
            val stream = if (code < 400) c.inputStream else c.errorStream
            val body = stream?.bufferedReader()?.use { it.readText() } ?: ""
            val json = try {
                JSONObject(body)
            } catch (e: Exception) {
                null
            }
            when {
                json == null -> getString(R.string.setup_not_bnb)
                code in 200..299 && json.optBoolean("bnb") -> null
                else -> json.optString("message", "HTTP $code")
            }
        } catch (e: Exception) {
            e.message ?: e.javaClass.simpleName
        } finally {
            conn?.disconnect()
        }
    }

    private fun save(url: String) {
        Prefs.setServerUrl(this, url)
        startActivity(
            Intent(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_NEW_TASK)
        )
        finish()
    }
}
