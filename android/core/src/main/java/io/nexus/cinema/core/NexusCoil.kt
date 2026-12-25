package io.nexus.cinema.core

import android.content.Context
import coil.ImageLoader
import coil.decode.SvgDecoder
import okhttp3.OkHttpClient

/**
 * Coil image loader that sends the cinema bearer token with poster and backdrop
 * requests. The server protects `/media/{id}/poster` with the cinema login, so
 * images fail with 401 unless the token is attached. The SVG decoder renders
 * the server's generated placeholder covers for titles without artwork.
 */
fun nexusImageLoader(context: Context, store: TokenStore): ImageLoader =
    ImageLoader.Builder(context)
        .okHttpClient {
            OkHttpClient.Builder()
                .addInterceptor { chain ->
                    val token = store.accessToken
                    val request = if (token.isNotBlank()) {
                        chain.request().newBuilder()
                            .header("Authorization", "Bearer $token")
                            .build()
                    } else {
                        chain.request()
                    }
                    chain.proceed(request)
                }
                .build()
        }
        .components { add(SvgDecoder.Factory()) }
        .crossfade(true)
        .build()
