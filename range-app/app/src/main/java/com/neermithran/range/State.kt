package com.neermithran.range

import org.json.JSONObject

/** One GPS position from the phone. [t] is GPS time in ms. */
data class Fix(val t: Long, val lat: Double, val lon: Double, val acc: Float)

/**
 * Everything the screen shows, shared between the background service and the
 * activity. All access goes through the synchronized helpers.
 */
object State {
    @Volatile var baseUrl: String? = null
    @Volatile var token: String? = null

    /** Last reply from the gateway (see /range/status), or null before the first one. */
    @Volatile var status: JSONObject? = null
    @Volatile var lastError: String? = null
    @Volatile var lastContactMs: Long = 0
    @Volatile var serviceRunning = false
    /** Newest GPS position, kept even before a test starts (Start uses it as the receiver's location). */
    @Volatile var currentFix: Fix? = null

    private val fixes = ArrayList<Fix>()
    private val packetTimes = ArrayList<Long>()   // gateway time (ms) of each packet heard
    private var unsent = ArrayList<Fix>()

    @Synchronized fun addFix(fix: Fix) {
        fixes.add(fix)
        unsent.add(fix)
        if (unsent.size > 3000) unsent = ArrayList(unsent.takeLast(3000))
    }

    @Synchronized fun takeUnsent(): List<Fix> {
        val out = unsent
        unsent = ArrayList()
        return out
    }

    /** Put fixes back after a failed upload, oldest first. */
    @Synchronized fun putBack(batch: List<Fix>) {
        val merged = ArrayList<Fix>(batch.size + unsent.size)
        merged.addAll(batch)
        merged.addAll(unsent)
        unsent = if (merged.size > 3000) ArrayList(merged.takeLast(3000)) else merged
    }

    @Synchronized fun unsentCount(): Int = unsent.size

    @Synchronized fun latestFix(): Fix? = fixes.lastOrNull()

    @Synchronized fun track(): List<Fix> = ArrayList(fixes)

    @Synchronized fun addPackets(times: List<Long>) {
        for (t in times) if (packetTimes.isEmpty() || t > packetTimes.last()) packetTimes.add(t)
    }

    @Synchronized fun lastPacketTime(): Long? = packetTimes.lastOrNull()

    @Synchronized fun packets(): List<Long> = ArrayList(packetTimes)

    @Synchronized fun clearTrack() {
        fixes.clear()
        unsent.clear()
        packetTimes.clear()
    }
}
