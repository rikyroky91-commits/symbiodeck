package it.rikyr.jarvisxr.streaming

import android.content.Context
import com.limelight.nvstream.jni.MoonBridge

/**
 * Le impostazioni dello schermo del PC, quelle di Moonlight XR che contano nel visore: risoluzione, fotogrammi,
 * bitrate, codec, HDR, audio, e come appare lo schermo (grandezza, distanza, curvo, 3D). Restano salvate nel visore.
 */
data class ImpostazioniSchermo(
    val larghezza: Int = 2560,
    val altezza: Int = 1440,
    val fps: Int = 90,
    val bitrateMbps: Int = 80,
    val codec: String = "auto",      // auto, h264, hevc, av1
    val hdr: Boolean = false,
    val audio: String = "stereo",    // stereo, 5.1, 7.1
    val metri: Float = 2.0f,         // larghezza dello schermo nella stanza
    val distanza: Float = 1.6f,      // da te, in metri
    val curvo: Boolean = false,
    val stereo: String = "2d",       // 2d, 3d (2D → 3D come Moonlight XR, vedi Stereo3D), sbs (fianco a fianco), tab (sopra e sotto)
    val separazione: Int = 6,        // 2D → 3D: millesimi della larghezza (6 = ZipDepth in Moonlight XR)
    val convergenza: Int = 50,       // 2D → 3D: 0..100, 50 = lo schermo
    // comandi immagine di Moonlight XR
    val luminosita: Int = 0,         // −50..50
    val contrasto: Int = 100,        // 50..150
    val gamma: Int = 100,            // 50..200
    val saturazione: Int = 100,      // 0..200
) {
  val immagine get() = Stereo3D.Immagine(luminosita, contrasto, gamma, saturazione)

  /** Serve il renderer (2D → 3D, oppure i comandi immagine non neutri). */
  val conRenderer get() = stereo == "3d" || !immagine.neutra

  val altezzaMetri get() = metri * altezza / larghezza

  val audioMoonlight
    get() = when (audio) {
      "5.1" -> MoonBridge.AUDIO_CONFIGURATION_51_SURROUND
      "7.1" -> MoonBridge.AUDIO_CONFIGURATION_71_SURROUND
      else -> MoonBridge.AUDIO_CONFIGURATION_STEREO
    }

  fun salva(c: Context) {
    c.getSharedPreferences("schermo", Context.MODE_PRIVATE).edit()
        .putInt("larghezza", larghezza).putInt("altezza", altezza).putInt("fps", fps).putInt("bitrate", bitrateMbps)
        .putString("codec", codec).putBoolean("hdr", hdr).putString("audio", audio).putFloat("metri", metri)
        .putFloat("distanza", distanza).putBoolean("curvo", curvo).putString("stereo", stereo)
        .putInt("separazione", separazione).putInt("convergenza", convergenza)
        .putInt("luminosita", luminosita).putInt("contrasto", contrasto).putInt("gamma", gamma)
        .putInt("saturazione", saturazione).apply()
  }

  companion object {
    val RISOLUZIONI = listOf(1280 to 720, 1920 to 1080, 2560 to 1440, 3840 to 2160)
    val FPS = listOf(60, 72, 90, 120)
    val BITRATE = listOf(20, 40, 60, 80, 100, 150)
    val CODEC = listOf("auto", "h264", "hevc", "av1")
    val AUDIO = listOf("stereo", "5.1", "7.1")
    val STEREO = listOf("2d", "3d", "sbs", "tab")

    fun leggi(c: Context): ImpostazioniSchermo {
      val p = c.getSharedPreferences("schermo", Context.MODE_PRIVATE)
      val d = ImpostazioniSchermo()
      return ImpostazioniSchermo(
          p.getInt("larghezza", d.larghezza), p.getInt("altezza", d.altezza), p.getInt("fps", d.fps),
          p.getInt("bitrate", d.bitrateMbps), p.getString("codec", d.codec) ?: d.codec, p.getBoolean("hdr", d.hdr),
          p.getString("audio", d.audio) ?: d.audio, p.getFloat("metri", d.metri), p.getFloat("distanza", d.distanza),
          p.getBoolean("curvo", d.curvo), p.getString("stereo", d.stereo) ?: d.stereo,
          p.getInt("separazione", d.separazione), p.getInt("convergenza", d.convergenza),
          p.getInt("luminosita", d.luminosita), p.getInt("contrasto", d.contrasto), p.getInt("gamma", d.gamma),
          p.getInt("saturazione", d.saturazione),
      )
    }
  }
}
