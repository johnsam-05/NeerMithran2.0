package com.neermithran.range

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.location.Location
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.util.Locale

class MainActivity : Activity() {

    private val ui = Handler(Looper.getMainLooper())
    private lateinit var linkInput: EditText
    private lateinit var connectButton: Button
    private lateinit var bigStatus: TextView
    private lateinit var details: TextView
    private lateinit var startButton: Button
    private lateinit var stopButton: Button
    private lateinit var batteryButton: Button
    private lateinit var track: TrackView
    private var pendingConnect = false

    private val dp get() = resources.displayMetrics.density

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(buildUi())
        val prefs = getSharedPreferences("range", Context.MODE_PRIVATE)
        linkInput.setText(prefs.getString("link", ""))
    }

    override fun onResume() {
        super.onResume()
        ui.post(refresher)
    }

    override fun onPause() {
        super.onPause()
        ui.removeCallbacks(refresher)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) pickUpCopiedLink()
    }

    // ---- layout ------------------------------------------------------------------
    private fun buildUi(): View {
        val pad = (16 * dp).toInt()
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
            setBackgroundColor(Color.rgb(245, 247, 242))
        }
        column.addView(TextView(this).apply {
            text = "NeerMithran Range"
            textSize = 24f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.rgb(16, 48, 43))
        })
        column.addView(TextView(this).apply {
            text = "Send /rangetest to the farm bot, copy the link it sends, then come back here."
            setTextColor(Color.rgb(80, 95, 90))
            setPadding(0, (4 * dp).toInt(), 0, (12 * dp).toInt())
        })

        linkInput = EditText(this).apply {
            hint = "https://….trycloudflare.com/?t=…"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            isSingleLine = true
            textSize = 13f
        }
        column.addView(linkInput)
        val linkRow = row()
        linkRow.addView(button("Paste link") { pasteLink() }, weight())
        connectButton = button("Connect") { connect() }
        linkRow.addView(connectButton, weight())
        column.addView(linkRow)

        bigStatus = TextView(this).apply {
            textSize = 22f
            setTypeface(typeface, Typeface.BOLD)
            gravity = Gravity.CENTER
            setPadding(pad, pad, pad, pad)
            setTextColor(Color.WHITE)
        }
        column.addView(bigStatus, LinearLayout.LayoutParams(-1, -2).apply { topMargin = (12 * dp).toInt() })
        details = TextView(this).apply {
            textSize = 16f
            setTextColor(Color.rgb(20, 30, 28))
            setPadding(0, (10 * dp).toInt(), 0, (10 * dp).toInt())
            setLineSpacing(4 * dp, 1f)
        }
        column.addView(details)

        val actions = row()
        startButton = button("Set receiver here\n& Start") { confirmStart() }
        stopButton = button("Stop test") { confirmStop() }
        actions.addView(startButton, weight())
        actions.addView(stopButton, weight())
        column.addView(actions)

        batteryButton = button("Allow running with the screen off") { askBatteryExemption() }
        column.addView(batteryButton)

        track = TrackView(this)
        column.addView(track, LinearLayout.LayoutParams(-1, -2).apply { topMargin = (12 * dp).toInt() })
        column.addView(TextView(this).apply {
            text = "Green: a packet was heard here · Red: nothing heard · Grey: just now · " +
                "Dark dot: receiver · Blue: you"
            textSize = 12f
            setTextColor(Color.rgb(80, 95, 90))
            setPadding(0, (6 * dp).toInt(), 0, 0)
        })
        return ScrollView(this).apply { addView(column) }
    }

    private fun row() = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }

    private fun weight() = LinearLayout.LayoutParams(0, -2, 1f)

    private fun button(label: String, onClick: () -> Unit) = Button(this).apply {
        text = label
        isAllCaps = false
        setOnClickListener { onClick() }
    }

    // ---- link ----------------------------------------------------------------------
    private fun pickUpCopiedLink() {
        val clip = (getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).primaryClip ?: return
        if (clip.itemCount == 0) return
        val text = clip.getItemAt(0).coerceToText(this)?.toString() ?: return
        val parsed = Api.parseLink(text) ?: return
        val link = "${parsed.first}/?t=${parsed.second}"
        if (link != linkInput.text.toString()) {
            linkInput.setText(link)
            Toast.makeText(this, "Link from Telegram found", Toast.LENGTH_SHORT).show()
        }
    }

    private fun pasteLink() {
        val clip = (getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).primaryClip
        val text = clip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(this)?.toString()
        val parsed = Api.parseLink(text)
        if (parsed == null) {
            Toast.makeText(this, "No range-test link in the clipboard. Copy it from Telegram first.", Toast.LENGTH_LONG).show()
            return
        }
        linkInput.setText("${parsed.first}/?t=${parsed.second}")
    }

    private fun connect() {
        val parsed = Api.parseLink(linkInput.text.toString())
        if (parsed == null) {
            Toast.makeText(this, "That is not a range-test link. Send /rangetest to the bot.", Toast.LENGTH_LONG).show()
            return
        }
        getSharedPreferences("range", Context.MODE_PRIVATE).edit()
            .putString("link", "${parsed.first}/?t=${parsed.second}").apply()
        State.baseUrl = parsed.first
        State.token = parsed.second
        State.lastError = null
        if (!hasPermissions()) {
            pendingConnect = true
            requestPermissions(neededPermissions(), 1)
            return
        }
        startRangeService(RangeService.ACTION_CONNECT)
    }

    private fun neededPermissions(): Array<String> {
        val list = arrayListOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) list.add(Manifest.permission.POST_NOTIFICATIONS)
        return list.toTypedArray()
    }

    private fun hasPermissions() =
        checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (pendingConnect && hasPermissions()) {
            pendingConnect = false
            startRangeService(RangeService.ACTION_CONNECT)
        } else if (!hasPermissions()) {
            Toast.makeText(this, "The app needs precise location to measure the distance.", Toast.LENGTH_LONG).show()
        }
    }

    private fun startRangeService(action: String) {
        val intent = Intent(this, RangeService::class.java).setAction(action)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(intent) else startService(intent)
    }

    // ---- test ----------------------------------------------------------------------
    private fun confirmStart() {
        if (!State.serviceRunning) {
            Toast.makeText(this, "Connect first.", Toast.LENGTH_SHORT).show()
            return
        }
        val fix = State.currentFix
        if (fix == null) {
            Toast.makeText(this, "Waiting for GPS. Stand in the open for a moment.", Toast.LENGTH_LONG).show()
            return
        }
        AlertDialog.Builder(this)
            .setTitle("Start the test here?")
            .setMessage(String.format(Locale.US,
                "Stand right next to the receiver (Node B).\nGPS accuracy now: ±%.0f m.\n\n" +
                    "This spot becomes the receiver's location for the whole test.", fix.acc))
            .setPositiveButton("Start") { _, _ -> startRangeService(RangeService.ACTION_START) }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun confirmStop() {
        if (!State.serviceRunning) return
        AlertDialog.Builder(this)
            .setTitle("Stop the test?")
            .setMessage("The gateway keeps every point; the summary goes to Telegram.")
            .setPositiveButton("Stop") { _, _ -> startRangeService(RangeService.ACTION_STOP) }
            .setNegativeButton("Keep going", null)
            .show()
    }

    @SuppressLint("BatteryLife")
    private fun askBatteryExemption() {
        try {
            startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
        } catch (e: Exception) {
            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        }
    }

    // ---- screen refresh ------------------------------------------------------------
    private val refresher = object : Runnable {
        override fun run() {
            render()
            ui.postDelayed(this, 1000)
        }
    }

    private fun render() {
        val s: JSONObject? = State.status
        val running = State.serviceRunning
        val active = s?.optBoolean("active") == true
        val fix = State.currentFix
        val (label, color) = when {
            !running -> "Not connected" to Color.rgb(110, 120, 118)
            s == null -> "Connecting…" to Color.rgb(110, 120, 118)
            !active -> "Connected · ready" to Color.rgb(27, 115, 133)
            else -> when (s.optString("link")) {
                "up" -> "LINK UP" to Color.rgb(34, 140, 80)
                "weak" -> "LINK WEAK" to Color.rgb(214, 150, 30)
                "lost" -> "LINK LOST" to Color.rgb(200, 55, 50)
                else -> "Waiting for packets" to Color.rgb(110, 120, 118)
            }
        }
        bigStatus.text = label
        bigStatus.background = GradientDrawable().apply { setColor(color); cornerRadius = 12 * dp }

        val lines = ArrayList<String>()
        val home = s?.optJSONObject("home")
        if (active && home != null && fix != null) {
            val out = FloatArray(1)
            Location.distanceBetween(home.getDouble("lat"), home.getDouble("lon"), fix.lat, fix.lon, out)
            lines.add(String.format(Locale.US, "Distance from receiver: %.0f m", out[0]))
        }
        if (s != null && active) {
            if (!s.isNull("last_dbm")) lines.add("Signal: ${s.optInt("last_dbm")} dBm")
            val far = s.optDouble("farthest_heard_m")
            if (!far.isNaN()) lines.add(String.format(Locale.US, "Farthest point heard: %.0f m", far))
            val age = s.optDouble("last_packet_age_s")
            if (!age.isNaN()) lines.add(String.format(Locale.US, "Last packet: %.0f s ago", age))
            lines.add("Packets heard: ${s.optInt("packets")} of ~${s.optInt("expected")}")
        }
        if (fix != null) {
            val ageS = (System.currentTimeMillis() - fix.t) / 1000
            lines.add(String.format(Locale.US, "GPS: ±%.0f m%s", fix.acc, if (ageS > 10) " ($ageS s old)" else ""))
        } else if (running) {
            lines.add("GPS: searching…")
        }
        val unsent = State.unsentCount()
        if (unsent > 5) lines.add("Waiting to upload $unsent GPS points (no internet?)")
        State.lastError?.let { lines.add("⚠ $it") }
        details.text = lines.joinToString("\n")

        connectButton.text = if (running) "Reconnect" else "Connect"
        startButton.isEnabled = running
        stopButton.isEnabled = running
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        batteryButton.visibility = if (pm.isIgnoringBatteryOptimizations(packageName)) View.GONE else View.VISIBLE

        if (home != null) {
            track.homeLat = home.getDouble("lat")
            track.homeLon = home.getDouble("lon")
        } else if (!active) {
            track.homeLat = Double.NaN
        }
        track.fixes = State.track()
        track.packets = State.packets()
        track.current = fix
        track.invalidate()
    }
}
