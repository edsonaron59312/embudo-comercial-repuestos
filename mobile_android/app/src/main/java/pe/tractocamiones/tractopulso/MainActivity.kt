package pe.tractocamiones.tractopulso

import android.Manifest
import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import android.view.View
import android.webkit.CookieManager
import android.webkit.DownloadListener
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.URLUtil
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var store: ServerConfigStore
    private lateinit var webView: WebView
    private lateinit var swipeRefresh: SwipeRefreshLayout
    private lateinit var progressBar: ProgressBar
    private lateinit var errorOverlay: LinearLayout
    private lateinit var tvErrorDetail: TextView
    private lateinit var tvCurrentUrl: TextView

    private var serverUrl: String = ""
    private var lastBackPressedMs: Long = 0L
    private var pendingPermissionRequest: PermissionRequest? = null
    private val ioExecutor = Executors.newSingleThreadExecutor()

    private val audioPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        val req = pendingPermissionRequest
        pendingPermissionRequest = null
        if (req != null) {
            if (granted) {
                req.grant(req.resources)
            } else {
                req.deny()
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = ServerConfigStore(this)
        serverUrl = intent.getStringExtra(EXTRA_SERVER_URL)?.trim().orEmpty()
        if (serverUrl.isEmpty()) {
            serverUrl = store.getActiveUrl()
        }
        if (serverUrl.isEmpty()) {
            openServerSettings()
            return
        }

        setContentView(R.layout.activity_main)

        webView = findViewById(R.id.webView)
        swipeRefresh = findViewById(R.id.swipeRefresh)
        progressBar = findViewById(R.id.progressBar)
        errorOverlay = findViewById(R.id.errorOverlay)
        tvErrorDetail = findViewById(R.id.tvErrorDetail)
        tvCurrentUrl = findViewById(R.id.tvCurrentUrl)

        findViewById<Button>(R.id.btnRetry).setOnClickListener {
            hideErrorOverlay()
            loadServerHome()
        }
        findViewById<Button>(R.id.btnChangeServer).setOnClickListener {
            openServerSettings()
        }

        setupSwipeRefresh()
        setupWebView()
        setupBackNavigation()

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState)
        } else {
            loadServerHome()
        }
    }

    private fun setupSwipeRefresh() {
        swipeRefresh.setColorSchemeResources(R.color.brand_teal, R.color.brand_orange)
        swipeRefresh.setOnRefreshListener {
            hideErrorOverlay()
            webView.reload()
        }
        // Solo permitir pull-to-refresh cuando el WebView esta al tope superior
        swipeRefresh.setOnChildScrollUpCallback { _, _ -> webView.scrollY > 0 }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        val cm = CookieManager.getInstance()
        cm.setAcceptCookie(true)
        cm.setAcceptThirdPartyCookies(webView, true)

        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            allowFileAccess = true
            loadWithOverviewMode = true
            useWideViewPort = true
            builtInZoomControls = true
            displayZoomControls = false
            mediaPlaybackRequiresUserGesture = false
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
            cacheMode = WebSettings.LOAD_DEFAULT
            userAgentString = "$userAgentString TractoPulsoAndroid/1.0"
        }

        webView.addJavascriptInterface(TractoAndroidBridge(), "TractoAndroid")

        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val uri = request?.url ?: return false
                val scheme = uri.scheme?.lowercase().orEmpty()
                if (scheme == "tel" || scheme == "mailto" || scheme == "whatsapp") {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, uri))
                    } catch (_: Exception) {
                    }
                    return true
                }
                if (scheme == "http" || scheme == "https") {
                    val targetHost = uri.host.orEmpty()
                    val serverHost = Uri.parse(serverUrl).host.orEmpty()
                    if (targetHost.equals(serverHost, ignoreCase = true)) {
                        return false
                    }
                    // Enlaces externos (ej. enlaces de ayuda o WhatsApp web) se abren fuera
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, uri))
                    } catch (_: Exception) {
                    }
                    return true
                }
                return false
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                swipeRefresh.isRefreshing = false
                progressBar.visibility = View.GONE
                CookieManager.getInstance().flush()
            }

            override fun onReceivedError(
                view: WebView?,
                request: WebResourceRequest?,
                error: WebResourceError?
            ) {
                super.onReceivedError(view, request, error)
                if (request?.isForMainFrame == true) {
                    val desc = error?.description?.toString() ?: "Error de red"
                    showErrorOverlay("No se pudo abrir Tracto Pulso ($desc). Si reiniciaste Cloudflare/ngrok, pega el nuevo enlace.")
                }
            }

            override fun onReceivedHttpError(
                view: WebView?,
                request: WebResourceRequest?,
                errorResponse: WebResourceResponse?
            ) {
                super.onReceivedHttpError(view, request, errorResponse)
                val code = errorResponse?.statusCode ?: 0
                if (request?.isForMainFrame == true && (code == 502 || code == 503 || code == 504 || code == 530)) {
                    showErrorOverlay("El túnel respondió HTTP $code. Probablemente el túnel Cloudflare/ngrok expiró o se reinició.")
                }
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                if (newProgress in 1..99) {
                    progressBar.visibility = View.VISIBLE
                    progressBar.progress = newProgress
                } else {
                    progressBar.visibility = View.GONE
                }
            }

            override fun onPermissionRequest(request: PermissionRequest?) {
                val req = request ?: return
                val wantsAudio = req.resources.contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE)
                if (wantsAudio) {
                    val granted = ContextCompat.checkSelfPermission(
                        this@MainActivity,
                        Manifest.permission.RECORD_AUDIO
                    ) == PackageManager.PERMISSION_GRANTED
                    if (granted) {
                        req.grant(req.resources)
                    } else {
                        pendingPermissionRequest = req
                        audioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
                    }
                } else {
                    req.deny()
                }
            }
        }

        webView.setDownloadListener(DownloadListener { url, userAgent, contentDisposition, mimeType, _ ->
            if (url.startsWith("blob:") || url.startsWith("data:")) {
                // Manejado automaticamente por el puente JS mobile_app.js -> saveBase64File
                return@DownloadListener
            }
            try {
                val filename = URLUtil.guessFileName(url, contentDisposition, mimeType)
                val cookies = CookieManager.getInstance().getCookie(url)
                val req = DownloadManager.Request(Uri.parse(url)).apply {
                    setMimeType(mimeType)
                    addRequestHeader("User-Agent", userAgent)
                    addRequestHeader("ngrok-skip-browser-warning", "true")
                    if (!cookies.isNullOrEmpty()) {
                        addRequestHeader("Cookie", cookies)
                    }
                    setTitle(filename)
                    setDescription("Descargando desde Tracto Pulso...")
                    setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                    setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename)
                }
                val dm = getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
                dm.enqueue(req)
                Toast.makeText(this, "Descargando $filename ...", Toast.LENGTH_SHORT).show()
            } catch (ex: Exception) {
                Toast.makeText(this, "Error iniciando descarga: ${ex.localizedMessage}", Toast.LENGTH_LONG).show()
            }
        })
    }

    private fun setupBackNavigation() {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (errorOverlay.visibility == View.VISIBLE) {
                    openServerSettings()
                    return
                }
                webView.evaluateJavascript(
                    "(function(){ return (typeof window.__tcHandleAndroidBack === 'function' && window.__tcHandleAndroidBack()) ? 'true' : 'false'; })()"
                ) { result ->
                    val handledByJs = result?.replace("\"", "")?.trim() == "true"
                    if (!handledByJs) {
                        if (webView.canGoBack()) {
                            webView.goBack()
                        } else {
                            val now = System.currentTimeMillis()
                            if (now - lastBackPressedMs < 2000L) {
                                finish()
                            } else {
                                lastBackPressedMs = now
                                Toast.makeText(
                                    this@MainActivity,
                                    "Presiona atrás otra vez para salir",
                                    Toast.LENGTH_SHORT
                                ).show()
                            }
                        }
                    }
                }
            }
        })
    }

    private fun loadServerHome() {
        val headers = mapOf("ngrok-skip-browser-warning" to "true")
        webView.loadUrl(serverUrl, headers)
    }

    private fun showErrorOverlay(message: String) {
        swipeRefresh.isRefreshing = false
        progressBar.visibility = View.GONE
        tvErrorDetail.text = message
        tvCurrentUrl.text = serverUrl
        errorOverlay.visibility = View.VISIBLE
    }

    private fun hideErrorOverlay() {
        errorOverlay.visibility = View.GONE
    }

    private fun openServerSettings() {
        val intent = Intent(this, ConnectionActivity::class.java).apply {
            putExtra(ConnectionActivity.EXTRA_FORCE_SETUP, true)
        }
        startActivity(intent)
        finish()
    }

    inner class TractoAndroidBridge {
        @JavascriptInterface
        fun openServerSettings() {
            runOnUiThread { this@MainActivity.openServerSettings() }
        }

        @JavascriptInterface
        fun getAppVersion(): String = "1.0.0"

        @JavascriptInterface
        fun showToast(message: String) {
            runOnUiThread {
                Toast.makeText(this@MainActivity, message, Toast.LENGTH_SHORT).show()
            }
        }

        @JavascriptInterface
        fun saveBase64File(base64Data: String, rawFilename: String, rawMime: String, openAfterSave: Boolean) {
            ioExecutor.execute {
                try {
                    val bytes = Base64.decode(base64Data, Base64.DEFAULT)
                    val safeName = rawFilename.replace(Regex("""[^A-Za-z0-9._-]"""), "_")
                        .ifBlank { "TractoPulso_${System.currentTimeMillis()}.bin" }
                    val mime = rawMime.ifBlank { "application/octet-stream" }

                    // 1) Guardar copia en Descargas publicas (Downloads/TractoPulso)
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                        val values = ContentValues().apply {
                            put(MediaStore.Downloads.DISPLAY_NAME, safeName)
                            put(MediaStore.Downloads.MIME_TYPE, mime)
                            put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/TractoPulso")
                        }
                        val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                        if (uri != null) {
                            contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                        }
                    } else {
                        val dlDir = File(
                            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                            "TractoPulso"
                        )
                        dlDir.mkdirs()
                        FileOutputStream(File(dlDir, safeName)).use { it.write(bytes) }
                    }

                    // 2) Guardar copia en cache para abrir de inmediato con FileProvider
                    val docsDir = File(cacheDir, "docs").apply { mkdirs() }
                    val cacheFile = File(docsDir, safeName)
                    FileOutputStream(cacheFile).use { it.write(bytes) }

                    runOnUiThread {
                        Toast.makeText(
                            this@MainActivity,
                            "Guardado en Descargas/TractoPulso/$safeName",
                            Toast.LENGTH_LONG
                        ).show()
                        if (openAfterSave || mime.contains("pdf", ignoreCase = true) || safeName.endsWith(".xlsx", true)) {
                            openFileWithViewer(cacheFile, mime)
                        }
                    }
                } catch (ex: Exception) {
                    runOnUiThread {
                        Toast.makeText(
                            this@MainActivity,
                            "Error al guardar archivo: ${ex.localizedMessage}",
                            Toast.LENGTH_LONG
                        ).show()
                    }
                }
            }
        }
    }

    private fun openFileWithViewer(file: File, mimeType: String) {
        try {
            val uri = FileProvider.getUriForFile(this, "${packageName}.fileprovider", file)
            val viewIntent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, mimeType)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(viewIntent, "Abrir documento"))
        } catch (_: Exception) {
            Toast.makeText(this, "Archivo guardado en Descargas/TractoPulso", Toast.LENGTH_SHORT).show()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }

    override fun onDestroy() {
        super.onDestroy()
        ioExecutor.shutdownNow()
        webView.destroy()
    }

    companion object {
        const val EXTRA_SERVER_URL = "server_url"
    }
}
