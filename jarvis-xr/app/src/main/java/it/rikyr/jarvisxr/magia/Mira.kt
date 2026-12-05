package it.rikyr.jarvisxr.magia

import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.tan

/**
 * Dove cade quello che disegni con la bacchetta. La regola è la mira: la riga va **dal tuo occhio attraverso la punta**
 * e continua fino a quello che stai cerchiando (uno schermo, un pannello, un oggetto della stanza). Logica pura.
 */
object Mira {
  /** Un piano rettangolare: centro, assi unitari (destra e su visti da chi guarda), misure in metri. */
  class Piano(val centro: V, val destra: V, val su: V, val larghezza: Float, val altezza: Float)

  /** Il punto (u, v in 0..1 se dentro; v verso il basso) dove la riga occhio→punta incontra il piano, e la distanza. */
  fun colpisci(occhio: V, punta: V, p: Piano): Triple<Float, Float, Float>? {
    val dir = (punta - occhio).unitario()
    val n = p.destra.cross(p.su).unitario()
    val den = dir.dot(n)
    if (kotlin.math.abs(den) < 0.05f) return null
    val t = (p.centro - occhio).dot(n) / den
    if (t < 0.05f || t > 8f) return null
    val l = occhio + dir * t - p.centro
    return Triple(l.dot(p.destra) / p.larghezza + 0.5f, 0.5f - l.dot(p.su) / p.altezza, t)
  }

  /**
   * La telecamera del visore rispetto alla testa. [posizione] e [rotazione] (quaternione x, y, z, w) sono
   * LENS_POSE_TRANSLATION e LENS_POSE_ROTATION di Android (riferimento del visore: x destra, y su, z verso di te);
   * [fx], [fy], [cx], [cy] la calibrazione in pixel dell'immagine di [larghezza] × [altezza].
   */
  class Telecamera(val posizione: V, val rotazione: FloatArray?, val fx: Float, val fy: Float, val cx: Float,
                   val cy: Float, val larghezza: Int, val altezza: Int) {
    /** Assi della telecamera (destra, giù, avanti) espressi come (destra, su, avanti) della testa. */
    val assi: Triple<V, V, V> = assiDa(rotazione)
  }

  /** Le telecamere della passthrough guardano un po' in basso: se la calibrazione non c'è o non torna, si usa questo. */
  const val INCLINAZIONE = 11.0

  private fun predefiniti(): Triple<V, V, V> {
    val a = Math.toRadians(INCLINAZIONE)
    val s = sin(a).toFloat()
    val c = cos(a).toFloat()
    return Triple(V(1f, 0f, 0f), V(0f, -c, -s), V(0f, -s, c))
  }

  private fun assiDa(q: FloatArray?): Triple<V, V, V> {
    if (q == null || q.size < 4) return predefiniti()
    val (x, y, z, w) = q
    if (x * x + y * y + z * z + w * w < 0.5f) return predefiniti()
    // R porta dal riferimento del visore a quello della telecamera: i suoi assi nel visore sono le righe di R
    val righe = arrayOf(
        V(1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
        V(2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
        V(2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)),
    )
    // dal riferimento di Android (z verso di te) a (destra, su, avanti)
    fun testa(v: V) = V(v.x, v.y, -v.z)
    val destra = testa(righe[0])
    var giu = testa(righe[1])
    var avanti = testa(righe[2])
    if (destra.x < 0.7f || avanti.z < 0.7f || giu.y > -0.7f) return predefiniti()
    // guardano in giù, non in su: se il verso della rotazione è l'altro, si specchia l'inclinazione
    if (avanti.y > 0.03f) {
      avanti = V(avanti.x, -avanti.y, avanti.z)
      giu = V(giu.x, giu.y, -giu.z)
    }
    return Triple(destra, giu, avanti)
  }

  /** La testa al momento della foto: posizione e assi unitari nel mondo. */
  class Testa(val posizione: V, val destra: V, val su: V, val avanti: V)

  /**
   * La punta disegnata a [punta] (mondo), vista dall'occhio, in coordinate 0..1 dell'immagine della telecamera. Si
   * immagina l'oggetto un po' oltre la punta (la distanza vera non si sa; l'errore di parallasse è di pochi gradi).
   */
  fun nellaFoto(punta: V, testaMentreDisegni: V, testa: Testa, t: Telecamera): Pair<Float, Float>? {
    val dalOcchio = punta - testaMentreDisegni
    val oltre = (dalOcchio.lunghezza() * 2f).coerceIn(0.5f, 2.2f)
    val bersaglio = testaMentreDisegni + dalOcchio.unitario() * oltre
    fun mondo(v: V) = testa.destra * v.x + testa.su * v.y + testa.avanti * v.z
    // LENS_POSE_TRANSLATION: z verso di te, quindi avanti è −z
    val centro = testa.posizione + mondo(V(t.posizione.x, t.posizione.y, -t.posizione.z))
    val d = bersaglio - centro
    val (destra, giu, avanti) = t.assi
    val zc = d.dot(mondo(avanti))
    if (zc < 0.05f) return null
    val u = t.fx * d.dot(mondo(destra)) / zc + t.cx
    val v = t.fy * d.dot(mondo(giu)) / zc + t.cy
    return u / t.larghezza to v / t.altezza
  }

  /** Calibrazione di riserva quando il visore non la dà: campo orizzontale di circa 82°. */
  fun focaleStimata(larghezza: Int) = (larghezza / 2f / tan(Math.toRadians(41.0))).toFloat()
}
