package it.rikyr.jarvisxr

import android.util.Log
import com.meta.spatial.core.Vector3
import com.meta.spatial.runtime.Scene
import kotlin.math.cos
import kotlin.math.sin

/**
 * Mani finte per bacchetta e mouse virtuale (adb: am start ... --ez prova_magia true). Copione di ~18 s con la
 * fondina sul polso sinistro: bacchetta presa, un cerchio, rimessa via al polso, mouse preso, usato, rimesso via.
 * "prova magia: ..." dice cosa ci si aspetta nel registro. In prova non si scattano foto e non si ritaglia niente.
 */
class ProvaMagia(private val scene: Scene) {
  private val inizio = System.currentTimeMillis()
  private val testa = scene.getViewerPose().t
  private val avanti = scene.getViewerPose().forward().let { Vector3(it.x, 0f, it.z).normalize() }
  private val destra = scene.getViewerPose().right().let { Vector3(it.x, 0f, it.z).normalize() }
  private val su = Vector3(0f, 1f, 0f)
  private val palmo = testa + avanti * 0.4f - su * 0.38f - destra * 0.1f
  private var detto = ""

  private enum class Forma { APERTA, PIZZICO }

  private fun croce(a: Vector3, b: Vector3) = Vector3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x)

  /** I 9 giunti di Gesti per una mano col palmo in [centro], rivolto verso [normale], dita verso [dita]. */
  private fun mano(dx: Boolean, centro: Vector3, normale: Vector3, dita: Vector3, forma: Forma = Forma.APERTA): List<Vector3> {
    val f = dita.normalize()
    val n = normale.normalize()
    val lato = (if (dx) croce(n, f) else croce(f, n)).normalize()
    val polso = centro - f * 0.07f
    val punte = listOf(0.025f, 0.008f, -0.01f, -0.028f).map { polso + f * 0.18f + lato * it }
    val pollice = if (forma == Forma.PIZZICO) punte[0] + lato * 0.008f else polso + lato * 0.07f + f * 0.06f
    return listOf(polso, centro, pollice) + punte + listOf(polso + f * 0.09f + lato * 0.025f, polso + f * 0.08f - lato * 0.03f)
  }

  private fun passo(nome: String) {
    if (nome != detto) { detto = nome; Log.i("JarvisXR", "prova magia: $nome") }
  }

  private fun tra(t: Double, a: Double, b: Double) = ((t - a) / (b - a)).coerceIn(0.0, 1.0).toFloat()

  /** La mano destra rivolta in giù con la punta fra pollice e indice in [punto]. */
  private fun destraA(punto: Vector3, forma: Forma = Forma.APERTA) = mano(true, punto - avanti * 0.11f, su * -1f, avanti, forma)

  fun mano(i: Int): List<Vector3>? {
    val t = (System.currentTimeMillis() - inizio) / 1000.0
    val sinistra = mano(false, palmo, su * -1f, avanti)              // girata in giù, come quando guardi l'orologio
    val polso = palmo - avanti * 0.07f
    val base = polso + su * 0.09f
    val bacchetta = base - destra * 0.055f
    val topo = base + destra * 0.055f
    val lontano = polso + destra * 0.45f + su * 0.05f
    val davanti = testa + avanti * 0.42f - su * 0.12f + destra * 0.1f
    fun verso(a: Vector3, b: Vector3, t0: Double, t1: Double) = a + (b - a) * tra(t, t0, t1)
    if (i == 0) return sinistra
    return when {
      t < 1.0 -> null
      t < 2.0 -> { passo("verso il polso (atteso: fondina sul polso)"); destraA(verso(lontano, bacchetta, 1.0, 1.8)) }
      t < 2.6 -> { passo("prende la bacchetta (atteso: bacchetta in mano)"); destraA(bacchetta, if (t < 2.2) Forma.APERTA else Forma.PIZZICO) }
      t < 3.4 -> destraA(verso(bacchetta, davanti, 2.6, 3.3), Forma.PIZZICO)
      t < 4.0 -> mano(true, davanti, -avanti, su)
      t < 6.6 -> {
        passo("cerchio (atteso: la bacchetta scrive, disegno)")
        val a = (tra(t, 4.2, 6.4) * 2 * Math.PI).toFloat()
        mano(true, davanti + destra * (0.07f * cos(a)) + su * (0.07f * sin(a)), -avanti, su, Forma.PIZZICO)
      }
      t < 7.2 -> mano(true, davanti, -avanti, su)
      t < 8.6 -> { passo("torna al polso (atteso: oggetto rimesso via)"); destraA(verso(davanti, polso + su * 0.04f, 7.2, 7.8)) }
      t < 9.4 -> destraA(verso(polso + su * 0.04f, lontano, 8.6, 9.2))
      t < 10.4 -> { passo("prende il mouse (atteso: mouse in mano)"); destraA(verso(lontano, topo, 9.4, 10.0)) }
      t < 11.0 -> destraA(topo, if (t < 10.6) Forma.APERTA else Forma.PIZZICO)
      t < 15.0 -> {
        passo("mouse sul tavolo")
        mano(true, davanti - su * 0.2f + destra * (0.12f * sin(t * 2).toFloat()), su * -1f, avanti)
      }
      t < 15.6 -> destraA(verso(davanti - su * 0.2f, lontano, 15.0, 15.5))
      t < 17.0 -> { passo("rimette via il mouse (atteso: oggetto rimesso via)"); destraA(verso(lontano, polso + su * 0.04f, 15.6, 16.2)) }
      t < 18.0 -> destraA(lontano)
      else -> { passo("finita"); null }
    }
  }
}
