package io.nexus.cinema.core

import java.util.Locale

object Format {
    fun duration(seconds: Double?): String {
        if (seconds == null || seconds <= 0 || seconds.isNaN()) return "—"
        val total = seconds.toInt()
        val h = total / 3600
        val m = (total % 3600) / 60
        return if (h > 0) "${h}h ${m}m" else "${m}m"
    }

    fun position(seconds: Double): String {
        val total = seconds.coerceAtLeast(0.0).toInt()
        val h = total / 3600
        val m = (total % 3600) / 60
        val s = total % 60
        return if (h > 0) {
            String.format(Locale.US, "%d:%02d:%02d", h, m, s)
        } else {
            String.format(Locale.US, "%02d:%02d", m, s)
        }
    }

    fun size(bytes: Long): String {
        if (bytes <= 0) return "—"
        val units = arrayOf("B", "KB", "MB", "GB", "TB")
        var value = bytes.toDouble()
        var index = 0
        while (value >= 1024 && index < units.lastIndex) {
            value /= 1024
            index++
        }
        return if (value >= 100 || index == 0 || value == value.toLong().toDouble()) {
            "${value.toInt()} ${units[index]}"
        } else {
            String.format(Locale.US, "%.1f %s", value, units[index])
        }
    }

    fun rating(value: Double?): String =
        if (value == null || value <= 0) "—" else String.format(Locale.US, "%.1f", value)
}
