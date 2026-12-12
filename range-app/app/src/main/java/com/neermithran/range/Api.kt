package com.neermithran.range

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

class ApiError(val code: Int, message: String) : IOException(message)

/** The gateway's range-test endpoints, reached through the tunnel link from Telegram. */
class Api(private val base: String, private val token: String) {

    fun get(path: String): JSONObject = request("GET", path, null)

    fun post(path: String, body: JSONObject): JSONObject = request("POST", path, body)

    private fun request(method: String, path: String, body: JSONObject?): JSONObject {
        val conn = URL(base + path).openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.connectTimeout = 8000
            conn.readTimeout = 10000
            conn.setRequestProperty("X-Range-Token", token)
            conn.setRequestProperty("Accept", "application/json")
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code >= 400) conn.errorStream else conn.inputStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            if (code >= 400) {
                val detail = try { JSONObject(text).optString("detail", "") } catch (e: Exception) { "" }
                throw ApiError(code, if (detail.isNotEmpty()) detail else "Gateway answered $code")
            }
            return if (text.isBlank()) JSONObject() else JSONObject(text)
        } finally {
            conn.disconnect()
        }
    }

    companion object {
        private val LINK = Regex("""(https://[a-z0-9-]+\.trycloudflare\.com)/?\?t=([A-Za-z0-9_-]+)""")

        /** "https://x.trycloudflare.com/?t=TOKEN" → (base URL, token), or null. */
        fun parseLink(text: String?): Pair<String, String>? {
            val m = LINK.find(text ?: return null) ?: return null
            return m.groupValues[1] to m.groupValues[2]
        }
    }
}
