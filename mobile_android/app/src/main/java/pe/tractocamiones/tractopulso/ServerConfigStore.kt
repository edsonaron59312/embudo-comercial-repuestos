package pe.tractocamiones.tractopulso

import android.content.Context
import org.json.JSONArray
import java.net.URI

class ServerConfigStore(context: Context) {
    private val prefs = context.getSharedPreferences("tracto_pulso_cfg", Context.MODE_PRIVATE)

    fun getActiveUrl(): String {
        return prefs.getString(KEY_ACTIVE_URL, "")?.trim() ?: ""
    }

    fun saveActiveUrl(rawInput: String): String {
        val normalized = normalizeUrl(rawInput)
        if (normalized.isEmpty()) return ""
        prefs.edit().putString(KEY_ACTIVE_URL, normalized).apply()
        addRecentUrl(normalized)
        return normalized
    }

    fun getRecentUrls(): List<String> {
        val raw = prefs.getString(KEY_RECENT_URLS, "[]") ?: "[]"
        val out = mutableListOf<String>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val item = arr.optString(i).trim()
                if (item.isNotEmpty() && !out.contains(item)) {
                    out.add(item)
                }
            }
        } catch (_: Exception) {
        }
        return out
    }

    private fun addRecentUrl(url: String) {
        val list = getRecentUrls().toMutableList()
        list.remove(url)
        list.add(0, url)
        val trimmed = list.take(MAX_RECENTS)
        val arr = JSONArray()
        trimmed.forEach { arr.put(it) }
        prefs.edit().putString(KEY_RECENT_URLS, arr.toString()).apply()
    }

    companion object {
        private const val KEY_ACTIVE_URL = "active_url"
        private const val KEY_RECENT_URLS = "recent_urls"
        private const val MAX_RECENTS = 6

        private val URL_REGEX = Regex("""https?://[^\s<>"'()]+""", RegexOption.IGNORE_CASE)
        private val IP_HOST_REGEX = Regex("""^\d{1,3}(\.\d{1,3}){3}(:\d+)?(/.*)?$""")

        /**
         * Normaliza una URL o extrae automaticamente el primer enlace HTTPS/HTTP
         * cuando el usuario pega un mensaje completo de Telegram/WhatsApp.
         */
        fun normalizeUrl(raw: String?): String {
            val text = raw?.trim().orEmpty()
            if (text.isEmpty()) return ""

            val matched = URL_REGEX.find(text)?.value
            var candidate = (matched ?: text)
                .trim()
                .trimEnd('.', ',', ';', ')', ']', '"', '\'')

            if (!candidate.startsWith("http://", ignoreCase = true) &&
                !candidate.startsWith("https://", ignoreCase = true)
            ) {
                candidate = if (IP_HOST_REGEX.matches(candidate) || candidate.startsWith("localhost", ignoreCase = true)) {
                    "http://$candidate"
                } else {
                    "https://$candidate"
                }
            }

            return try {
                val uri = URI(candidate)
                val scheme = uri.scheme?.lowercase() ?: return ""
                val host = uri.host ?: return ""
                if (scheme != "http" && scheme != "https") return ""
                val portPart = if (uri.port != -1) ":${uri.port}" else ""
                "$scheme://$host$portPart"
            } catch (_: Exception) {
                ""
            }
        }
    }
}
