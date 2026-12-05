package it.rikyr.jarvisxr

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import java.util.concurrent.Executors
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.sin

/**
 * I bip brevi di Jarvis XR (bip() in web/xr.js): un'onda che sale del 25 % e si spegne, a ogni tocco, all'inizio e
 * alla fine del parlato, ai gesti. Su un filo a parte, mai sul filo della scena.
 */
object Suoni {
  private const val FREQ = 44100
  private val filo = Executors.newSingleThreadExecutor { r -> Thread(r, "bip").apply { isDaemon = true } }

  fun bip(freq: Float, durata: Float, volume: Float) {
    filo.execute {
      runCatching {
        val n = (FREQ * (durata + 0.02f)).toInt()
        val pcm = ShortArray(n)
        var fase = 0.0
        val k = ln(0.0001 / volume) / durata          // come exponentialRampToValueAtTime(0.0001, durata)
        for (i in 0 until n) {
          val t = i.toDouble() / FREQ
          val f = freq * Math.pow(1.25, (t / durata).coerceAtMost(1.0))
          fase += 2 * Math.PI * f / FREQ
          val g = if (t <= durata) volume * exp(k * t) else 0.0
          pcm[i] = (sin(fase) * g * 32767 * 3).coerceIn(-32767.0, 32767.0).toInt().toShort()
        }
        val traccia = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(FREQ)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setTransferMode(AudioTrack.MODE_STATIC)
            .setBufferSizeInBytes(n * 2)
            .build()
        traccia.write(pcm, 0, n)
        traccia.play()
        Thread.sleep(((durata + 0.05f) * 1000).toLong())
        traccia.release()
      }
    }
  }

  fun tocco() = bip(1300f, 0.04f, 0.05f)
  fun inizio() = bip(880f, 0.07f, 0.06f)
  fun fine() = bip(620f, 0.08f, 0.06f)
  fun lasciato() = bip(300f, 0.06f, 0.04f)
  fun canestro() { bip(660f, 0.1f, 0.07f); filo.execute { Thread.sleep(40) }; bip(990f, 0.16f, 0.07f) }
  fun mancato() = bip(220f, 0.18f, 0.06f)
  fun gesto() = bip(520f, 0.1f, 0.06f)
}
