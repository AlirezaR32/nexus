package io.nexus.cinema.core

import android.content.Context

/** Persistence for the cinema session. Tokens are stored in the app's private
 * SharedPreferences (MODE_PRIVATE), never in logs or source code. */
interface TokenStore {
    var baseUrl: String
    var accessToken: String
    var refreshToken: String
    var deviceId: String
    var username: String
    fun clearSession()
    fun clearAll()
}

class PrefsTokenStore(context: Context) : TokenStore {
    private val prefs = context.applicationContext
        .getSharedPreferences("nexus_cinema", Context.MODE_PRIVATE)

    override var baseUrl: String
        get() = prefs.getString(KEY_BASE, "") ?: ""
        set(value) = prefs.edit().putString(KEY_BASE, value.trim()).apply()

    override var accessToken: String
        get() = prefs.getString(KEY_ACCESS, "") ?: ""
        set(value) = prefs.edit().putString(KEY_ACCESS, value).apply()

    override var refreshToken: String
        get() = prefs.getString(KEY_REFRESH, "") ?: ""
        set(value) = prefs.edit().putString(KEY_REFRESH, value).apply()

    override var deviceId: String
        get() = prefs.getString(KEY_DEVICE, "") ?: ""
        set(value) = prefs.edit().putString(KEY_DEVICE, value).apply()

    override var username: String
        get() = prefs.getString(KEY_USER, "") ?: ""
        set(value) = prefs.edit().putString(KEY_USER, value).apply()

    override fun clearSession() {
        prefs.edit()
            .remove(KEY_ACCESS)
            .remove(KEY_REFRESH)
            .remove(KEY_DEVICE)
            .remove(KEY_USER)
            .apply()
    }

    override fun clearAll() {
        prefs.edit().clear().apply()
    }

    private companion object {
        const val KEY_BASE = "base_url"
        const val KEY_ACCESS = "access_token"
        const val KEY_REFRESH = "refresh_token"
        const val KEY_DEVICE = "device_id"
        const val KEY_USER = "username"
    }
}
