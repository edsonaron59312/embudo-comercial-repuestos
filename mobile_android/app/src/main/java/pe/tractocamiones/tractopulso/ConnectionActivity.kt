package pe.tractocamiones.tractopulso

import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class ConnectionActivity : AppCompatActivity() {

    private lateinit var store: ServerConfigStore
    private lateinit var etServerUrl: EditText
    private lateinit var tvStatus: TextView
    private lateinit var containerRecent: LinearLayout
    private lateinit var listRecentUrls: LinearLayout
    private val executor = Executors.newSingleThreadExecutor()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = ServerConfigStore(this)

        // 1) Soporte para deep link: tractopulso://connect?url=https://xxx.trycloudflare.com
        val deepLinkUrl = intent?.data?.getQueryParameter("url")
        if (!deepLinkUrl.isNullOrBlank()) {
            val saved = store.saveActiveUrl(deepLinkUrl)
            if (saved.isNotEmpty()) {
                Toast.makeText(this, "Servidor actualizado: $saved", Toast.LENGTH_SHORT).show()
                openMain(saved)
                return
            }
        }

        // 2) Auto-entrada directa si ya existe servidor configurado y no se pidio editar
        val forceSetup = intent.getBooleanExtra(EXTRA_FORCE_SETUP, false)
        val existing = store.getActiveUrl()
        if (!forceSetup && existing.isNotEmpty()) {
            openMain(existing)
            return
        }

        setContentView(R.layout.activity_connection)

        etServerUrl = findViewById(R.id.etServerUrl)
        tvStatus = findViewById(R.id.tvConnectionStatus)
        containerRecent = findViewById(R.id.containerRecent)
        listRecentUrls = findViewById(R.id.listRecentUrls)

        if (existing.isNotEmpty()) {
            etServerUrl.setText(existing)
        }

        findViewById<Button>(R.id.btnPasteUrl).setOnClickListener { pasteFromClipboard() }
        findViewById<Button>(R.id.btnTestConnection).setOnClickListener { testCurrentUrl() }
        findViewById<Button>(R.id.btnConnect).setOnClickListener { connectNow() }

        renderRecentUrls()
    }

    private fun pasteFromClipboard() {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        val clip = cm?.primaryClip
        if (clip == null || clip.itemCount == 0) {
            Toast.makeText(this, "El portapapeles está vacío", Toast.LENGTH_SHORT).show()
            return
        }
        val text = clip.getItemAt(0).coerceToText(this)?.toString().orEmpty()
        val normalized = ServerConfigStore.normalizeUrl(text)
        if (normalized.isEmpty()) {
            etServerUrl.setText(text.trim())
            showStatus("No se detectó un enlace válido en el texto pegado.", isError = true)
        } else {
            etServerUrl.setText(normalized)
            showStatus("Enlace detectado: $normalized", isError = false)
            testCurrentUrl()
        }
    }

    private fun testCurrentUrl() {
        val normalized = ServerConfigStore.normalizeUrl(etServerUrl.text?.toString())
        if (normalized.isEmpty()) {
            showStatus("Ingresa una URL válida (ej. https://tu-tunel.trycloudflare.com o http://192.168.1.50:5050).", isError = true)
            return
        }
        etServerUrl.setText(normalized)
        showStatus("Probando conexión con $normalized/api/health ...", isError = false, neutral = true)

        executor.execute {
            val t0 = System.currentTimeMillis()
            try {
                val url = URL("$normalized/api/health")
                val conn = (url.openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 7000
                    readTimeout = 7000
                    setRequestProperty("ngrok-skip-browser-warning", "true")
                    setRequestProperty("User-Agent", "TractoPulsoAndroid/1.0")
                }
                val code = conn.responseCode
                val body = try {
                    (if (code in 200..299) conn.inputStream else conn.errorStream)
                        ?.bufferedReader()
                        ?.use { it.readText() }
                        .orEmpty()
                } catch (_: Exception) {
                    ""
                } finally {
                    conn.disconnect()
                }
                val ms = System.currentTimeMillis() - t0

                runOnUiThread {
                    if (code in 200..299) {
                        var detail = "Servidor en línea ($ms ms)"
                        try {
                            val json = JSONObject(body)
                            val workerOnline = json.optBoolean("worker_online", false)
                            val workerTxt = if (workerOnline) "ETL en Vivo" else "Web activa"
                            detail = "✓ Conectado · $workerTxt · $ms ms"
                        } catch (_: Exception) {
                        }
                        showStatus(detail, isError = false)
                    } else {
                        showStatus("El servidor respondió HTTP $code ($ms ms). Verifica que el túnel siga activo.", isError = true)
                    }
                }
            } catch (ex: Exception) {
                runOnUiThread {
                    showStatus("No se pudo conectar: ${ex.localizedMessage ?: "servidor inalcanzable"}", isError = true)
                }
            }
        }
    }

    private fun connectNow() {
        val normalized = store.saveActiveUrl(etServerUrl.text?.toString().orEmpty())
        if (normalized.isEmpty()) {
            showStatus("Ingresa una URL válida antes de continuar.", isError = true)
            return
        }
        openMain(normalized)
    }

    private fun openMain(url: String) {
        val intent = Intent(this, MainActivity::class.java).apply {
            putExtra(MainActivity.EXTRA_SERVER_URL, url)
        }
        startActivity(intent)
        finish()
    }

    private fun renderRecentUrls() {
        val recents = store.getRecentUrls()
        listRecentUrls.removeAllViews()
        if (recents.isEmpty()) {
            containerRecent.visibility = View.GONE
            return
        }
        containerRecent.visibility = View.VISIBLE
        val density = resources.displayMetrics.density
        recents.forEach { url ->
            val tv = TextView(this).apply {
                text = url
                textSize = 12.5f
                setTextColor(ContextCompat.getColor(context, R.color.brand_teal_light))
                setBackgroundResource(R.drawable.bg_chip)
                val ph = (12 * density).toInt()
                val pv = (10 * density).toInt()
                setPadding(ph, pv, ph, pv)
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply {
                    bottomMargin = (8 * density).toInt()
                }
                setOnClickListener {
                    etServerUrl.setText(url)
                    store.saveActiveUrl(url)
                    openMain(url)
                }
            }
            listRecentUrls.addView(tv)
        }
    }

    private fun showStatus(message: String, isError: Boolean, neutral: Boolean = false) {
        tvStatus.visibility = View.VISIBLE
        tvStatus.text = message
        val colorRes = when {
            neutral -> R.color.text_secondary
            isError -> R.color.status_err
            else -> R.color.status_ok
        }
        tvStatus.setTextColor(ContextCompat.getColor(this, colorRes))
    }

    override fun onDestroy() {
        super.onDestroy()
        executor.shutdownNow()
    }

    companion object {
        const val EXTRA_FORCE_SETUP = "force_setup"
    }
}
