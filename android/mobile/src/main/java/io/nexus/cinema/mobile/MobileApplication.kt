package io.nexus.cinema.mobile

import android.app.Application
import coil.Coil
import io.nexus.cinema.core.PrefsTokenStore
import io.nexus.cinema.core.nexusImageLoader

class MobileApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        Coil.setImageLoader(nexusImageLoader(this, PrefsTokenStore(this)))
    }
}
