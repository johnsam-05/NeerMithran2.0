package com.neermithran.range

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.util.AttributeSet
import android.view.View
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min

/**
 * The walk seen from above: the receiver in the middle, rings every 50 m
 * (or 100 m on long walks), and each GPS point coloured by whether a packet
 * was heard there.
 */
class TrackView @JvmOverloads constructor(context: Context, attrs: AttributeSet? = null) : View(context, attrs) {

    var homeLat = Double.NaN
    var homeLon = Double.NaN
    var fixes: List<Fix> = emptyList()
    var packets: List<Long> = emptyList()
    var current: Fix? = null

    private val density = resources.displayMetrics.density
    private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; color = Color.rgb(190, 200, 195); strokeWidth = 1.2f * density
    }
    private val label = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.rgb(90, 105, 100); textSize = 11f * density }
    private val dot = Paint(Paint.ANTI_ALIAS_FLAG)
    private val heard = Color.rgb(34, 160, 90)
    private val missed = Color.rgb(214, 69, 65)
    private val pending = Color.rgb(170, 175, 175)
    private val home = Color.rgb(16, 48, 43)
    private val me = Color.rgb(27, 115, 133)

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val w = MeasureSpec.getSize(widthMeasureSpec)
        setMeasuredDimension(w, w)   // square
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        canvas.drawColor(Color.rgb(245, 247, 242))
        val cx = width / 2f
        val cy = height / 2f
        if (homeLat.isNaN()) {
            label.textAlign = Paint.Align.CENTER
            canvas.drawText("Press Start next to the receiver", cx, cy, label)
            return
        }
        val kx = 111320.0 * cos(Math.toRadians(homeLat))
        val ky = 110540.0
        fun dx(f: Fix) = (f.lon - homeLon) * kx
        fun dy(f: Fix) = (f.lat - homeLat) * ky

        var reach = 50.0
        for (f in fixes) reach = max(reach, max(abs(dx(f)), abs(dy(f))))
        current?.let { reach = max(reach, max(abs(dx(it)), abs(dy(it)))) }
        val step = if (reach > 300) 100.0 else 50.0
        val rings = ceil(reach / step).toInt()
        val scale = (min(width, height) / 2f - 14 * density) / (rings * step).toFloat()

        label.textAlign = Paint.Align.LEFT
        for (i in 1..rings) {
            val r = (i * step).toFloat() * scale
            canvas.drawCircle(cx, cy, r, ring)
            canvas.drawText("${(i * step).toInt()} m", cx + 3 * density, cy - r + 12 * density, label)
        }

        val lastPacket = packets.lastOrNull() ?: 0L
        val newest = fixes.lastOrNull()?.t ?: 0L
        for (f in fixes) {
            dot.color = when {
                wasHeard(f.t) -> heard
                newest - f.t < 8000 && f.t > lastPacket -> pending   // too recent to judge
                else -> missed
            }
            canvas.drawCircle(cx + (dx(f) * scale).toFloat(), cy - (dy(f) * scale).toFloat(), 3.2f * density, dot)
        }
        dot.color = home
        canvas.drawCircle(cx, cy, 6f * density, dot)
        current?.let {
            dot.color = me
            canvas.drawCircle(cx + (dx(it) * scale).toFloat(), cy - (dy(it) * scale).toFloat(), 6f * density, dot)
        }
    }

    /** A packet arrived within 3 s of this GPS point. */
    private fun wasHeard(t: Long): Boolean {
        var lo = 0
        var hi = packets.size
        while (lo < hi) {
            val mid = (lo + hi) / 2
            if (packets[mid] < t - 3000) lo = mid + 1 else hi = mid
        }
        return lo < packets.size && packets[lo] <= t + 3000
    }
}
