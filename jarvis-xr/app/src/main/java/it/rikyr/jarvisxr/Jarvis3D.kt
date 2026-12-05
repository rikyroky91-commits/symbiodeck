package it.rikyr.jarvisxr

import android.net.Uri
import com.meta.spatial.core.Color4
import com.meta.spatial.core.ComponentBase
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.Vector3
import com.meta.spatial.runtime.AlphaMode
import com.meta.spatial.toolkit.Box
import com.meta.spatial.toolkit.Material
import com.meta.spatial.toolkit.Mesh
import com.meta.spatial.toolkit.MeshCollision
import com.meta.spatial.toolkit.Scale
import com.meta.spatial.toolkit.Sphere
import com.meta.spatial.toolkit.Transform
import com.meta.spatial.toolkit.TransformParent
import com.meta.spatial.toolkit.Visible
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Jarvis in 3D (richiesta dell'utente, 2026-11-26: "deve essere in 3D così ha più senso"): la sfera non è più un
 * disegno piatto ma un oggetto vero nella stanza, che si vede girare da ogni lato. Nucleo luminoso che respira e
 * cresce con la voce, alone, icosaedro che gira su due assi, due anelli, un'orbita inclinata e le barre della voce,
 * del colore dello stato (come la sfera di Jarvis XR). Con la sentinella del tablet attiva diventa rossa e l'alone
 * pulsa come una sirena. Segue il pannello della sfera (che resta per la scritta dello stato e per "tieni e parla"):
 * dove sposti la sfera, anche sul palmo, va Jarvis.
 */
class Jarvis3D {
  private class Parte(val e: Entity, val alfa: Float, val bianco: Boolean = false)

  private val parti = mutableListOf<Parte>()
  private val radice = Entity.create(listOf(Transform(Pose()), Scale(Vector3(1f))))
  private val perno = { Entity.create(listOf(Transform(Pose()), TransformParent(radice))) }
  private val ico = perno()
  private val anello1 = perno()
  private val anello2 = perno()
  private val orbita = perno()
  private val barre = mutableListOf<Entity>()
  private var nucleo: Entity
  private var alone: Entity
  private var visibile = false
  private var coloreAttuale = Color4(0f, 0f, 0f, 0f)
  private val inizio = System.currentTimeMillis()

  private fun materiale(c: Color4, alfa: Float, bianco: Boolean) = Material().apply {
    val b = if (bianco) 0.55f else 0f
    baseColor = Color4(c.red + (1f - c.red) * b, c.green + (1f - c.green) * b, c.blue + (1f - c.blue) * b, alfa)
    unlit = true
    if (alfa < 0.99f) alphaMode = AlphaMode.TRANSLUCENT.mode
  }

  private fun pezzo(padre: Entity, forma: ComponentBase, mesh: String, posa: Pose, alfa: Float, bianco: Boolean = false): Entity {
    val e = Entity.create(listOf(
        Mesh(Uri.parse(mesh), hittable = MeshCollision.NoCollision), forma, materiale(COLORE_RIPOSO, alfa, bianco),
        Transform(posa), TransformParent(padre), Visible(false),
    ))
    parti += Parte(e, alfa, bianco)
    return e
  }

  private fun sfera(padre: Entity, r: Float, pos: Vector3, alfa: Float, bianco: Boolean = false) =
      pezzo(padre, Sphere(r), "mesh://sphere", Pose(pos), alfa, bianco)

  /** Un'asta da [a] a [b] (spigolo, pezzo d'anello). */
  private fun asta(padre: Entity, a: Vector3, b: Vector3, spessore: Float, alfa: Float): Entity {
    val d = b - a
    val l = d.length()
    val mezzo = Vector3(spessore, spessore, l / 2f)
    return pezzo(padre, Box(-mezzo, mezzo), "mesh://box", Pose((a + b) * 0.5f, Quaternion.lookRotation(d.normalize())), alfa)
  }

  /** Arco nel piano XY del perno: da [da] a [a] gradi, raggio [r], in [n] pezzi. */
  private fun arco(padre: Entity, r: Float, da: Float, a: Float, n: Int, spessore: Float, alfa: Float) {
    for (k in 0 until n) {
      val t0 = Math.toRadians((da + (a - da) * k / n).toDouble())
      val t1 = Math.toRadians((da + (a - da) * (k + 0.8) / n).toDouble())
      asta(padre, Vector3((cos(t0) * r).toFloat(), (sin(t0) * r).toFloat(), 0f),
          Vector3((cos(t1) * r).toFloat(), (sin(t1) * r).toFloat(), 0f), spessore, alfa)
    }
  }

  init {
    // misure come la sfera 2D (raggio di riferimento R = 0,134 m: il pannello è 0,32 × 0,34)
    alone = sfera(radice, 0.165f, Vector3(0f), 0.13f)
    nucleo = sfera(radice, 0.046f, Vector3(0f), 0.95f, bianco = true)
    sfera(radice, 0.03f, Vector3(0f), 1f, bianco = true).also { }   // cuore bianco
    // icosaedro: 30 spigoli e 12 vertici
    val v = ICOSAEDRO.map { Vector3(it[0] * 0.068f, it[1] * 0.068f, it[2] * 0.068f) }
    for (i in v.indices) for (j in i + 1 until v.size) if ((v[i] - v[j]).length() < 0.068f * 1.1f) asta(ico, v[i], v[j], 0.0016f, 0.9f)
    for (p in v) sfera(ico, 0.0045f, p, 0.95f, bianco = true)
    // anelli come quelli disegnati: uno lungo 250°, l'altro a due archi, in senso opposto
    arco(anello1, 0.084f, 0f, 250f, 22, 0.0028f, 1f)
    arco(anello2, 0.108f, 40f, 160f, 10, 0.002f, 0.65f)
    arco(anello2, 0.108f, 220f, 310f, 8, 0.002f, 0.65f)
    // orbita inclinata: puntini
    for (k in 0 until 18) {
      val t = 2 * Math.PI * k / 18
      sfera(orbita, 0.0032f, Vector3((cos(t) * 0.098f).toFloat(), (sin(t) * 0.098f).toFloat(), 0f), 0.6f)
    }
    // barre della voce tutt'attorno, nel piano del pannello
    for (k in 0 until 32) {
      val t = 2 * Math.PI * k / 32
      val dir = Vector3(cos(t).toFloat(), sin(t).toFloat(), 0f)
      val e = pezzo(radice, Box(Vector3(-0.0018f, -0.0018f, 0f), Vector3(0.0018f, 0.0018f, 0.012f)), "mesh://box",
          Pose(dir * 0.124f, Quaternion.lookRotation(dir)), 0.75f)
      barre += e
    }
  }

  private fun asse(x: Float, y: Float, z: Float, gradi: Double): Quaternion {
    val r = Math.toRadians(gradi) / 2
    val n = sqrt(x * x + y * y + z * z)
    val s = (sin(r) / n).toFloat()
    return Quaternion(cos(r).toFloat(), x * s, y * s, z * s)
  }

  private fun per(a: Quaternion, b: Quaternion) = Quaternion(
      a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z,
      a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y,
      a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
      a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w)

  private fun mostra(si: Boolean) {
    if (si == visibile) return
    visibile = si
    for (p in parti) p.e.setComponent(Visible(si))
  }

  private fun colora(c: Color4) {
    if (c == coloreAttuale) return
    coloreAttuale = c
    for (p in parti) p.e.setComponent(materiale(c, p.alfa, p.bianco))
  }

  /**
   * A ogni fotogramma: [posa] e [scala] del pannello della sfera (null = nascosto), stato di Jarvis, livello della voce
   * (0..1), sentinella attiva/armata, emergenza.
   */
  fun passo(posa: Pose?, scala: Float, stato: String, livello: Float, allarme: Boolean, armata: Boolean, emergenza: Boolean) {
    if (posa == null) { mostra(false); return }
    val ms = System.currentTimeMillis() - inizio
    colora(when {
      allarme -> ROSSO
      emergenza -> AMBRA
      else -> COLORI[stato] ?: COLORE_RIPOSO
    })
    // il centro del disegno era un po' sopra il centro del pannello (sotto c'è la scritta)
    val centro = posa.t + posa.q.times(Vector3(0f, 0.02f * scala, 0f))
    radice.setComponent(Transform(Disposizione.sana(Pose(centro, posa.q))))
    radice.setComponent(Scale(Vector3(scala)))
    val giro = (ms % 9000) / 9000.0 * 360.0
    ico.setComponent(Transform(Pose(Vector3(0f), per(asse(1f, 0f, 0f, giro * 0.37 + 20), asse(0f, 1f, 0f, giro)))))
    anello1.setComponent(Transform(Pose(Vector3(0f), per(asse(1f, 0f, 0f, 18.0), asse(0f, 0f, 1f, giro)))))
    anello2.setComponent(Transform(Pose(Vector3(0f), per(asse(1f, 0f, 0f, -24.0), asse(0f, 0f, 1f, -giro * 1.6)))))
    orbita.setComponent(Transform(Pose(Vector3(0f), per(asse(0f, 0f, 1f, 30.0), per(asse(1f, 0f, 0f, 72.0), asse(0f, 0f, 1f, giro * 0.6))))))
    val l = livello.coerceIn(0f, 1f)
    val respiro = 0.99f + 0.07f * sin(ms / 1800.0 * Math.PI).toFloat()
    nucleo.setComponent(Scale(Vector3(respiro + l * 0.35f)))
    val lampo = if (allarme) 0.5f + 0.5f * sin(ms / (if (armata) 260.0 else 520.0) * Math.PI).toFloat() else 0f
    alone.setComponent(Scale(Vector3(1f + 0.35f * lampo)))
    for ((k, b) in barre.withIndex()) {
      val onda = 0.5f + 0.5f * sin(k * 2 * Math.PI / 32 * 3 + giro / 20).toFloat()
      b.setComponent(Scale(Vector3(1f, 1f, 0.3f + l * 2.6f * onda)))
    }
    mostra(true)
  }

  companion object {
    private fun c(argb: Long) = Color4(((argb shr 16) and 255) / 255f, ((argb shr 8) and 255) / 255f, (argb and 255) / 255f, 1f)
    // gli stessi colori della sfera 2D (COLORI in Sfera.kt, come web/xr.js)
    val COLORE_RIPOSO = c(0xFF39D5FF)
    val ROSSO = c(0xFFFF2634)
    val AMBRA = c(0xFFFFB341)
    val COLORI = mapOf(
        "riposo" to COLORE_RIPOSO, "ascolto" to c(0xFF8FF0FF), "seguito" to c(0xFF8FF0FF), "penso" to AMBRA,
        "lavoro" to AMBRA, "parlo" to c(0xFF4DFFB8), "conferma" to c(0xFFFF5468), "spento" to c(0xFF56606C),
    )

    private val ICOSAEDRO: List<FloatArray> = run {
      val f = ((1 + sqrt(5.0)) / 2).toFloat()
      val n = sqrt(1 + f * f)
      listOf(
          floatArrayOf(-1f, f, 0f), floatArrayOf(1f, f, 0f), floatArrayOf(-1f, -f, 0f), floatArrayOf(1f, -f, 0f),
          floatArrayOf(0f, -1f, f), floatArrayOf(0f, 1f, f), floatArrayOf(0f, -1f, -f), floatArrayOf(0f, 1f, -f),
          floatArrayOf(f, 0f, -1f), floatArrayOf(f, 0f, 1f), floatArrayOf(-f, 0f, -1f), floatArrayOf(-f, 0f, 1f),
      ).map { v -> floatArrayOf(v[0] / n, v[1] / n, v[2] / n) }
    }
  }
}
