package it.rikyr.jarvisxr.magia

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Base64
import android.util.Log
import it.rikyr.jarvisxr.jarvis.Fotocamera
import it.rikyr.jarvisxr.jarvis.Jarvis
import java.net.URLEncoder
import java.util.Locale

/** Il disegno diventa un ritaglio sul PC (POST /jarvis/bacchetta/ritaglio). Bloccante: da un thread a parte. */
object Ritaglio {
  class Fatto(val id: String, val anteprima: Bitmap?)

  private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")

  private fun percorso(parametri: Map<String, String>, punti: List<Pair<Float, Float>>): String {
    val p = punti.joinToString(";") { String.format(Locale.US, "%.4f,%.4f", it.first, it.second) }
    return "/jarvis/bacchetta/ritaglio?" + (parametri + ("punti" to p)).entries.joinToString("&") { "${it.key}=${enc(it.value)}" }
  }

  private fun manda(jarvis: Jarvis, indirizzo: String, corpo: ByteArray): Fatto {
    val r = jarvis.postBinarioJson(indirizzo, corpo, "image/jpeg")
    val jpeg = Base64.decode(r.optString("anteprima"), Base64.DEFAULT)
    return Fatto(r.getString("id"), BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size))
  }

  /** Schermo del PC, finestra o foto: l'immagine la prende il PC. */
  fun pannello(jarvis: Jarvis, d: Disegno): Fatto = manda(jarvis, percorso(d.superficie!!.fonte, d.punti), ByteArray(0))

  /**
   * La stanza: una foto dalla telecamera del visore e il disegno riportato sulla foto. [testa] va chiamata subito dopo
   * lo scatto (dov'era la testa nella foto).
   */
  fun stanza(contesto: Context, jarvis: Jarvis, d: Disegno, testa: () -> Mira.Testa): Fatto {
    val k = Fotocamera.calibrazione(contesto)
    val jpeg = Fotocamera.scatta(contesto)
    val adesso = testa()
    val misure = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size, misure)
    val w = misure.outWidth
    val h = misure.outHeight
    val t = telecamera(k, w, h)
    val punti = d.stanza.mapNotNull { (punta, occhio) -> Mira.nellaFoto(punta, occhio, adesso, t) }
    val dentro = punti.count { it.first in -0.1f..1.1f && it.second in -0.1f..1.1f }
    Log.i(Jarvis.TAG, "bacchetta, stanza: foto ${w}x$h, punti nella foto $dentro/${d.stanza.size}, " +
        "calibrazione ${k.intrinseci != null}, rotazione ${k.rotazione?.joinToString()}, posizione ${k.posizione?.joinToString()}")
    if (punti.size < 2 || dentro < d.stanza.size / 2) throw IllegalStateException(
        "quello che hai cerchiato è fuori dalla telecamera: guardalo bene in faccia e rifai il cerchio")
    return manda(jarvis, percorso(mapOf("fonte" to "stanza"), punti), jpeg)
  }

  /** La calibrazione vale sul sensore: si riporta alla foto (ritagliata al centro se le proporzioni cambiano). */
  private fun telecamera(k: Fotocamera.Calibrazione, w: Int, h: Int): Mira.Telecamera {
    val pos = k.posizione?.takeIf { it.size >= 3 }?.let { V(it[0], it[1], it[2]) } ?: V(0f, 0f, 0f)
    val i = k.intrinseci?.takeIf { it.size >= 4 && it[0] > 0f && it[1] > 0f }
    if (i == null || k.sensoreLargo <= 0 || k.sensoreAlto <= 0) {
      val f = Mira.focaleStimata(w)
      return Mira.Telecamera(pos, k.rotazione, f, f, w / 2f, h / 2f, w, h)
    }
    val s = maxOf(w.toFloat() / k.sensoreLargo, h.toFloat() / k.sensoreAlto)
    return Mira.Telecamera(pos, k.rotazione, i[0] * s, i[1] * s, (i[2] - k.sensoreLargo / 2f) * s + w / 2f,
        (i[3] - k.sensoreAlto / 2f) * s + h / 2f, w, h)
  }
}
