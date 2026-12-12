package com.neermithran.range

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

/**
 * Runs while a test is connected: keeps GPS on (also with the screen off),
 * uploads positions to the gateway every 2 s and keeps the latest link status.
 */
class RangeService : Service(), LocationListener {

    private var executor: ScheduledExecutorService? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var lastLink: String? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_CONNECT -> connect()
            ACTION_START -> runOnWorker { startTest() }
            ACTION_STOP -> runOnWorker { stopTest() }
        }
        return START_NOT_STICKY
    }

    private fun connect() {
        if (State.serviceRunning) return
        State.serviceRunning = true
        createChannel()
        val notification = buildNotification("Connecting to the gateway…")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "NeerMithranRange:test").apply {
            setReferenceCounted(false)
            acquire(4 * 60 * 60 * 1000L)
        }
        startGps()
        executor = Executors.newSingleThreadScheduledExecutor().also {
            it.scheduleWithFixedDelay({ safeTick() }, 0, 2, TimeUnit.SECONDS)
        }
    }

    @SuppressLint("MissingPermission")
    private fun startGps() {
        val lm = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        try {
            lm.requestLocationUpdates(LocationManager.GPS_PROVIDER, 1000L, 0f, this, Looper.getMainLooper())
        } catch (e: Exception) {
            State.lastError = "GPS is not available: ${e.message}"
        }
    }

    private fun runOnWorker(task: () -> Unit) {
        val ex = executor
        if (ex == null) {
            State.lastError = "Not connected yet"
            return
        }
        ex.execute {
            try {
                task()
            } catch (e: Exception) {
                State.lastError = describe(e)
            }
        }
    }

    // ---- GPS ----------------------------------------------------------------------
    override fun onLocationChanged(location: Location) {
        val fix = Fix(location.time, location.latitude, location.longitude, location.accuracy)
        State.currentFix = fix
        if (State.status?.optBoolean("active") == true) State.addFix(fix)
    }

    @Deprecated("Needed on Android 10 and older")
    override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) {}
    override fun onProviderEnabled(provider: String) {}
    override fun onProviderDisabled(provider: String) {
        State.lastError = "Location is switched off on the phone"
    }

    // ---- talking to the gateway ----------------------------------------------------
    private fun api(): Api? {
        val base = State.baseUrl ?: return null
        val token = State.token ?: return null
        return Api(base, token)
    }

    private fun safeTick() {
        try {
            tick()
        } catch (e: Exception) {
            State.lastError = describe(e)
            updateNotification("No contact with the gateway: ${State.lastError}")
        }
    }

    private fun tick() {
        val api = api() ?: return
        val status = if (State.status?.optBoolean("active") == true) {
            val batch = State.takeUnsent()
            val fixes = JSONArray()
            for (f in batch) {
                fixes.put(JSONObject().put("t", f.t).put("lat", f.lat).put("lon", f.lon).put("acc", f.acc.toDouble()))
            }
            val body = JSONObject().put("fixes", fixes).put("since", State.lastPacketTime() ?: 0L)
            try {
                api.post("/range/fixes", body)
            } catch (e: Exception) {
                State.putBack(batch)
                throw e
            }
        } else {
            api.get("/range/status")
        }
        handle(status)
    }

    private fun handle(status: JSONObject) {
        State.status = status
        State.lastError = null
        State.lastContactMs = System.currentTimeMillis()
        val recent = status.optJSONArray("recent")
        if (recent != null) {
            val times = ArrayList<Long>()
            for (i in 0 until recent.length()) times.add(recent.getJSONObject(i).getLong("t"))
            State.addPackets(times)
        }
        val link = status.optString("link")
        if (link == "lost" && (lastLink == "up" || lastLink == "weak")) vibrate(longArrayOf(0, 600, 200, 600))
        if (link == "up" && lastLink == "lost") vibrate(longArrayOf(0, 120, 100, 120))
        lastLink = link
        updateNotification(summary(status))
    }

    private fun startTest() {
        val api = api() ?: throw IllegalStateException("No link yet: paste the link from Telegram")
        val fix = State.currentFix ?: throw IllegalStateException("Waiting for GPS: go outside and wait a moment")
        State.clearTrack()
        val body = JSONObject().put("lat", fix.lat).put("lon", fix.lon).put("acc", fix.acc.toDouble())
        lastLink = null
        handle(api.post("/range/start", body))
    }

    private fun stopTest() {
        try {
            // Send what is left before stopping.
            if (State.status?.optBoolean("active") == true) tick()
            api()?.post("/range/stop", JSONObject())
        } finally {
            State.status = null
            shutdown()
        }
    }

    private fun shutdown() {
        val lm = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        lm.removeUpdates(this)
        executor?.shutdown()
        executor = null
        wakeLock?.release()
        wakeLock = null
        State.serviceRunning = false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } else {
            @Suppress("DEPRECATION") stopForeground(true)
        }
        stopSelf()
    }

    override fun onDestroy() {
        if (State.serviceRunning) shutdown()
        super.onDestroy()
    }

    // ---- notification and vibration -------------------------------------------------
    private fun summary(s: JSONObject): String {
        val link = when (s.optString("link")) {
            "up" -> "Link UP"
            "weak" -> "Link WEAK"
            "lost" -> "Link LOST"
            "waiting" -> "Waiting for packets"
            else -> if (s.optBoolean("active")) "Running" else "Connected · press Start next to the receiver"
        }
        val parts = arrayListOf(link)
        val d = s.optDouble("distance_m")
        if (!d.isNaN()) parts.add(String.format(Locale.US, "%.0f m", d))
        if (!s.isNull("last_dbm")) parts.add("${s.optInt("last_dbm")} dBm")
        return parts.joinToString(" · ")
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Range test", NotificationManager.IMPORTANCE_LOW))
        }
    }

    private fun buildNotification(text: String): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL)
        } else {
            @Suppress("DEPRECATION") Notification.Builder(this)
        }
        return builder
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("NeerMithran range test")
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(open)
            .build()
    }

    private fun updateNotification(text: String) {
        if (!State.serviceRunning) return
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.notify(NOTIFICATION_ID, buildNotification(text))
    }

    private fun vibrate(pattern: LongArray) {
        val vibrator = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            (getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as VibratorManager).defaultVibrator
        } else {
            @Suppress("DEPRECATION") getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            vibrator.vibrate(VibrationEffect.createWaveform(pattern, -1))
        } else {
            @Suppress("DEPRECATION") vibrator.vibrate(pattern, -1)
        }
    }

    companion object {
        const val ACTION_CONNECT = "com.neermithran.range.CONNECT"
        const val ACTION_START = "com.neermithran.range.START"
        const val ACTION_STOP = "com.neermithran.range.STOP"
        private const val CHANNEL = "range"
        private const val NOTIFICATION_ID = 1

        fun describe(e: Exception): String = when (e) {
            is ApiError -> e.message ?: "Gateway error ${e.code}"
            is java.net.UnknownHostException -> "No internet, or the link is not ready yet"
            is java.net.SocketTimeoutException -> "The gateway did not answer in time"
            else -> e.message ?: e.javaClass.simpleName
        }
    }
}
