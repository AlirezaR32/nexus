package io.nexus.cinema.mobile

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import io.nexus.cinema.core.NexusCinemaTheme
import io.nexus.cinema.core.PrefsTokenStore

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = PrefsTokenStore(this)
        setContent {
            NexusCinemaTheme {
                var tick by remember { mutableIntStateOf(0) }
                key(tick) {
                    MobileRoot(store = store, onChange = { tick++ })
                }
            }
        }
    }
}
