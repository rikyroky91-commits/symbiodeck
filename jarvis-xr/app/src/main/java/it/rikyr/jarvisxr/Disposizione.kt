package it.rikyr.jarvisxr

import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.Vector3
import com.meta.spatial.runtime.Scene
import com.meta.spatial.toolkit.Transform
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin

/**
 * Dove stanno i pannelli attorno a te, come DEFAULT e disposizioneIniziale() in web/xr.js: angolo (gradi, negativo
 * a sinistra), distanza (m) e altezza rispetto agli occhi; ogni pannello si gira verso la testa.
 */
/** Letture sicure: un componente mai messo su un'entità fa lanciare getComponent (e spegneva i gesti). */
fun Entity.visibile(): Boolean = tryGetComponent<com.meta.spatial.toolkit.Visible>()?.isVisible ?: true
fun Entity.scala(): Vector3 = tryGetComponent<com.meta.spatial.toolkit.Scale>()?.scale ?: Vector3(1f)
fun Entity.posa(): Pose = tryGetComponent<Transform>()?.transform ?: Pose()

object Disposizione {
  data class Posto(val angolo: Float, val distanza: Float, val sopraOcchi: Float)

  /** Posizione nel mondo di un posto attorno alla testa, girata verso di essa. */
  /** Solo per le foto di prova col visore appoggiato (adb --ez sguardo true): i pannelli lungo lo sguardo vero. */
  @Volatile var seguiSguardo = false

  fun posa(scene: Scene, p: Posto): Pose {
    val testa = scene.getViewerPose()
    if (seguiSguardo) {
      val a = Math.toRadians(p.angolo.toDouble()).toFloat()
      val locale = Vector3(sin(a) * p.distanza, p.sopraOcchi, -cos(a) * p.distanza)
      val pos = testa.t + testa.q.times(locale)
      return Pose(pos, Quaternion.lookRotation((pos - testa.t).normalize()))
    }
    val avanti = testa.forward()
    val yaw = atan2(avanti.x, -avanti.z)                // 0 = guardi verso -Z
    val a = Math.toRadians(p.angolo.toDouble()).toFloat() + yaw
    val occhi = testa.t.y.coerceIn(1.0f, 2.0f)
    val pos = Vector3(testa.t.x + sin(a) * p.distanza, occhi + p.sopraOcchi, testa.t.z - cos(a) * p.distanza)
    return Pose(pos, Quaternion.lookRotationAroundY(pos - testa.t))
  }

  fun metti(scene: Scene, e: Entity, p: Posto) = e.setComponent(Transform(sana(posa(scene, p))))

  /**
   * Una posa che il compositore accetta: rotazione di lunghezza esattamente 1 e niente NaN. Con una rotazione appena
   * fuori (es. letta arrotondata dalla disposizione salvata) il Quest rifiuta ogni fotogramma (XR_ERROR_POSE_INVALID)
   * e si vede tutto nero (successo il 2026-11-25).
   */
  fun sana(p: Pose): Pose {
    val q = p.q
    val n = Math.sqrt((q.w * q.w + q.x * q.x + q.y * q.y + q.z * q.z).toDouble()).toFloat()
    val t = p.t
    val tOk = t.x.isFinite() && t.y.isFinite() && t.z.isFinite()
    val qOk = n.isFinite() && n > 1e-4f
    return Pose(if (tOk) t else Vector3(0f, 1.5f, -1f),
        if (qOk) Quaternion(q.w / n, q.x / n, q.y / n, q.z / n) else Quaternion())
  }

  /** Mette una posa su un'entità passando sempre da [sana]. */
  fun posa(e: Entity, p: Pose) = e.setComponent(Transform(sana(p)))

  /** Stessa posizione, girata verso la testa (solo attorno all'asse verticale). */
  fun versoTesta(scene: Scene, pos: Vector3): Pose = Pose(pos, Quaternion.lookRotationAroundY(pos - scene.getViewerPose().t))

  /** L'ancora della scena (centraAncora in xr.js): sotto la testa, sul pavimento, girata come lo sguardo. */
  fun ancora(scene: Scene): Pose {
    val testa = scene.getViewerPose()
    return Pose(Vector3(testa.t.x, 0f, testa.t.z), testa.removePitchAndRoll().q)
  }

  /** Imbardata dello sguardo, in radianti (0 = verso -Z). */
  fun imbardata(scene: Scene): Float = scene.getViewerPose().forward().let { atan2(it.x, -it.z) }

  /** La testa è tracciata? (a inizio sessione la posa può essere ancora l'origine) */
  fun testaPronta(scene: Scene): Boolean = scene.getViewerPose().t.y > 0.3f
}
