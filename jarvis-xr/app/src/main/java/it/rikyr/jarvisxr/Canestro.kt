package it.rikyr.jarvisxr

import android.net.Uri
import com.meta.spatial.core.Color4
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.Vector3
import com.meta.spatial.runtime.AlphaMode
import com.meta.spatial.runtime.Scene
import com.meta.spatial.toolkit.Box
import com.meta.spatial.toolkit.Material
import com.meta.spatial.toolkit.Mesh
import com.meta.spatial.toolkit.MeshCollision
import com.meta.spatial.toolkit.Transform
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin

/**
 * Il canestro da basket per le palle di carta (prima era un cestino): ferro arancione, retina, tabellone con il
 * quadrato e palo, vicino a te (1,3 m, 30° a destra, il ferro sopra gli occhi e sopra la fila dei pannelli). Non intercetta il raggio delle
 * mani. Canestro = la palla scende dall'alto dentro il ferro; il tabellone la fa rimbalzare.
 */
class Canestro(private val scene: Scene) {
  private val pezzi = mutableListOf<Entity>()
  var centro = Vector3(0f); private set
  private var verso = Vector3(0f, 0f, -1f)   // da te verso il canestro (orizzontale)
  private var lato = Vector3(1f, 0f, 0f)
  var visibile = false; private set
  var segnati = 0

  private fun dot(a: Vector3, b: Vector3) = a.x * b.x + a.y * b.y + a.z * b.z

  private fun pezzo(mezzo: Vector3, colore: Color4, posa: Pose) {
    pezzi += Entity.create(listOf(
        Mesh(Uri.parse("mesh://box"), hittable = MeshCollision.NoCollision),
        Box(-mezzo, mezzo),
        Material().apply {
          baseColor = colore
          unlit = true
          if (colore !== ARANCIO && colore !== PALO) alphaMode = AlphaMode.TRANSLUCENT.mode
        },
        Transform(posa),
    ))
  }

  fun mostra() {
    nascondi()
    val testa = scene.getViewerPose()
    val avanti = testa.forward().let { Vector3(it.x, 0f, it.z).normalize() }
    val destra = Vector3(-avanti.z, 0f, avanti.x)
    val a = Math.toRadians(30.0)
    verso = (avanti * cos(a).toFloat() + destra * sin(a).toFloat()).normalize()
    lato = Vector3(-verso.z, 0f, verso.x)
    val su = Vector3(0f, 1f, 0f)
    val p = testa.t + verso * DISTANZA
    centro = Vector3(p.x, testa.t.y + 0.25f, p.z)
    val q = Quaternion.lookRotationAroundY(verso)

    // il ferro: 24 tasselli lungo il cerchio
    for (k in 0 until 24) {
      val t = 2 * Math.PI * k / 24
      val pos = centro + lato * (cos(t).toFloat() * RAGGIO) + verso * (sin(t).toFloat() * RAGGIO)
      val tangente = lato * (-sin(t).toFloat()) + verso * cos(t).toFloat()
      pezzo(Vector3(0.011f, 0.011f, 0.03f), ARANCIO, Pose(pos, Quaternion.lookRotationAroundY(tangente)))
    }
    // la retina: fili bianchi che scendono
    for (k in 0 until 12) {
      val t = 2 * Math.PI * k / 12
      val pos = centro + lato * (cos(t).toFloat() * RAGGIO * 0.82f) + verso * (sin(t).toFloat() * RAGGIO * 0.82f) - su * 0.15f
      pezzo(Vector3(0.004f, 0.15f, 0.004f), RETE, Pose(pos, q))
    }
    // tabellone dietro il ferro, con il quadrato arancione e il supporto
    val tab = centro + verso * (RAGGIO + 0.1f) + su * 0.22f
    pezzo(Vector3(0.45f, 0.3f, 0.012f), TABELLONE, Pose(tab, q))
    val quadro = centro + verso * (RAGGIO + 0.085f) + su * 0.12f
    pezzo(Vector3(0.15f, 0.008f, 0.004f), ARANCIO, Pose(quadro + su * 0.1f, q))
    pezzo(Vector3(0.15f, 0.008f, 0.004f), ARANCIO, Pose(quadro - su * 0.1f, q))
    pezzo(Vector3(0.008f, 0.1f, 0.004f), ARANCIO, Pose(quadro + lato * 0.15f, q))
    pezzo(Vector3(0.008f, 0.1f, 0.004f), ARANCIO, Pose(quadro - lato * 0.15f, q))
    pezzo(Vector3(0.02f, 0.01f, 0.05f), ARANCIO, Pose(centro + verso * (RAGGIO + 0.05f), q))
    // palo da terra
    val base = tab + verso * 0.12f
    val alto = tab.y
    pezzo(Vector3(0.035f, alto / 2f, 0.035f), PALO, Pose(Vector3(base.x, alto / 2f, base.z), q))
    visibile = true
  }

  fun nascondi() {
    pezzi.forEach { runCatching { it.destroy() } }
    pezzi.clear()
    visibile = false
  }

  /** La palla, passando da [prima] a [ora], è scesa dentro il ferro? */
  fun dentro(prima: Vector3, ora: Vector3): Boolean {
    if (!visibile || prima.y < centro.y || ora.y >= centro.y) return false
    val f = (prima.y - centro.y) / (prima.y - ora.y)
    val x = prima.x + (ora.x - prima.x) * f
    val z = prima.z + (ora.z - prima.z) * f
    return hypot(x - centro.x, z - centro.z) < RAGGIO - 0.02f
  }

  /** Rimbalzo sul tabellone: la nuova velocità (uguale se non lo tocca). */
  fun rimbalzo(p: Vector3, v: Vector3): Vector3 {
    if (!visibile) return v
    val piano = centro + verso * (RAGGIO + 0.1f)
    val d = dot(p - piano, verso)
    val vn = dot(v, verso)
    if (vn <= 0f || d < -0.06f || d > 0.04f) return v
    if (Math.abs(dot(p - piano, lato)) > 0.45f || Math.abs(p.y - (centro.y + 0.22f)) > 0.3f) return v
    return v - verso * (vn * 1.65f)   // torna indietro e perde un po' di slancio
  }

  companion object {
    const val RAGGIO = 0.2f
    const val DISTANZA = 1.3f
    private val ARANCIO = Color4(1f, 0.45f, 0.1f, 1f)
    private val RETE = Color4(1f, 1f, 1f, 0.75f)
    private val TABELLONE = Color4(0.85f, 0.95f, 1f, 0.35f)
    private val PALO = Color4(0.25f, 0.28f, 0.32f, 1f)
  }
}
