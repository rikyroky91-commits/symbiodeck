package it.rikyr.jarvisxr.magia

import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * La freccia del mouse virtuale **libera nello spazio** (richiesta dell'utente, 2026-11-27: "deve poter passare da
 * finestra a finestra"): è una direzione dal tuo occhio, fissa nella stanza (girare la testa non la sposta), che il mouse
 * fa ruotare. Dove la direzione incontra un pannello o lo schermo del PC, la freccia è lì sopra; se non incontra niente
 * resta sospesa nel vuoto e si continua a muoverla verso la finestra accanto. Logica pura, prove in app/src/test.
 *
 * Mondo del visore: Y in su; per uno sguardo orizzontale [h] la destra è (h.z, 0, -h.x) (vedi `spalla()` in Gesti).
 */
object Puntatore {
  /** Radianti per punto del mouse: a un metro 1 punto ≈ 0,6 mm, come i pannelli (1500 punti per metro). */
  const val RAD_PER_PUNTO = 0.00062f
  /** Quanto in su e in giù al massimo (75°). */
  const val BECCHEGGIO = 1.31f
  /** La freccia non scappa dietro le spalle: al massimo 62° dallo sguardo, poi viene trascinata da esso. */
  const val CONO = 1.08f

  /** [dir] ruotata di [dx] punti verso destra e [dy] punti verso il basso (come lo schermo). */
  fun ruota(dir: V, dx: Float, dy: Float, k: Float = RAD_PER_PUNTO): V {
    val d = dir.unitario()
    val orizzontale = sqrt(d.x * d.x + d.z * d.z)
    var h = if (orizzontale < 1e-4f) V(0f, 0f, 1f) else V(d.x / orizzontale, 0f, d.z / orizzontale)
    val destra = V(h.z, 0f, -h.x)
    val a = dx * k
    h = h * cos(a) + destra * sin(a)
    val beccheggio = (asin(d.y.coerceIn(-1f, 1f)) - dy * k).coerceIn(-BECCHEGGIO, BECCHEGGIO)
    return (h * cos(beccheggio) + V(0f, 1f, 0f) * sin(beccheggio)).unitario()
  }

  /** [dir] riportata dentro il cono di [massimo] radianti attorno a [sguardo]. */
  fun nelCono(dir: V, sguardo: V, massimo: Float = CONO): V {
    val d = dir.unitario()
    val g = sguardo.unitario()
    val c = d.dot(g)
    if (c >= cos(massimo)) return d
    val lato = d - g * c
    val l = lato.lunghezza()
    if (l < 1e-4f) return g
    return (g * cos(massimo) + lato * (sin(massimo) / l)).unitario()
  }
}
