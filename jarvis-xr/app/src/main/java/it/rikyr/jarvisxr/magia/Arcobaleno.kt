package it.rikyr.jarvisxr.magia

import kotlin.math.exp

/**
 * I colori del tratto della bacchetta, nello stile di Apple Intelligence (richiesta dell'utente, 2026-11-27): azzurro,
 * blu, viola, rosa, arancio, che sfumano l'uno nell'altro e scorrono. Logica pura (prove in app/src/test); gli stessi
 * colori li usa la scheda del ritaglio ([it.rikyr.jarvisxr.pannelli.SchedaBacchetta]) per il bordo che gira.
 */
object Arcobaleno {
  /** RGB 0..1. */
  val COLORI = arrayOf(
      floatArrayOf(0.27f, 0.83f, 1.00f),   // #45D3FF azzurro
      floatArrayOf(0.03f, 0.58f, 1.00f),   // #0894FF blu
      floatArrayOf(0.79f, 0.35f, 0.87f),   // #C959DD viola
      floatArrayOf(1.00f, 0.18f, 0.33f),   // #FF2E54 rosa
      floatArrayOf(1.00f, 0.56f, 0.02f),   // #FF9004 arancio
  )

  /** Secondi dell'effetto finale (il tratto si accende e si chiude). */
  const val DURATA_LAMPO = 1.3f

  /** Il colore in [x] (un giro intero ogni 1,0), sfumato fra i cinque e richiuso su sé stesso. */
  fun colore(x: Float): FloatArray {
    val n = COLORI.size
    val p = ((x % 1f) + 1f) % 1f * n
    val i = p.toInt() % n
    val f = p - p.toInt()
    val k = f * f * (3f - 2f * f)
    val a = COLORI[i]
    val b = COLORI[(i + 1) % n]
    return FloatArray(3) { a[it] + (b[it] - a[it]) * k }
  }

  /**
   * La scala del punto [i] di [n] al tempo [t] (secondi): un'onda di luce che corre lungo il tratto. Con [lampo] ≥ 0
   * (secondi dalla fine del disegno) l'onda accelera, il tratto si gonfia e poi si spegne dal primo punto all'ultimo.
   */
  fun onda(i: Int, n: Int, t: Float, lampo: Float = -1f): Float {
    val velocita = if (lampo >= 0f) 3.2f else 1.3f
    val fase = (((i / 40f - t * velocita) % 1f) + 1f) % 1f
    val d = (fase - 0.5f) * 7f
    val picco = exp(-d * d)
    val acceso = 0.85f + 0.8f * picco
    if (lampo < 0f) return acceso
    val gonfia = (lampo / 0.25f).coerceIn(0f, 1f)
    val fronte = ((lampo - 0.55f) / 0.6f) * 1.2f
    val spento = ((fronte - i / n.coerceAtLeast(1).toFloat()) * 6f).coerceIn(0f, 1f)
    return (acceso + 0.9f * gonfia) * (1f - spento)
  }
}
