package it.rikyr.jarvisxr

import android.util.Log
import com.meta.spatial.core.Vector3
import com.meta.spatial.runtime.Scene

/**
 * Mani finte per provare i gesti senza nessuno col visore in testa (adb: am start ... --ez prova_gesti true).
 * Un copione di ~27 s muove due scheletri di mano attorno alla testa: palmo in su (Jarvis ascolta) e pugno, due mani
 * che si chiudono e si riaprono, scaccia, sfoglia e spingi davanti al pannello davanti, presa, palla di carta con tiro a
 * canestro, mani giunte. Il registro deve mostrare
 * "gesto: ..." per ogni passo ("prova gesti: passo ..." dice cosa ci si aspetta). Durante la prova il microfono non
 * si accende (l'attività ne tiene conto).
 */
class ProvaGesti(scene: Scene, private val pannelloDavanti: () -> Vector3?) {
  private val inizio = System.currentTimeMillis()
  private val testa: Vector3
  private val avanti: Vector3
  private val destra: Vector3
  private val su = Vector3(0f, 1f, 0f)
  private var passoDetto = ""
  var finita = false
    private set

  init {
    val t = scene.getViewerPose()
    testa = t.t
    avanti = t.forward().let { Vector3(it.x, 0f, it.z) }.let { if (it.length() < 1e-3f) Vector3(0f, 0f, -1f) else it.normalize() }
    destra = Vector3(-avanti.z, 0f, avanti.x)
  }

  private enum class Forma { APERTA, PUGNO, PIZZICO }

  private fun croce(a: Vector3, b: Vector3) = Vector3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x)

  /** I 9 giunti di Gesti.giuntiMano: polso, palmo, punte (pollice, indice, medio, anulare, mignolo), base indice e mignolo. */
  private fun mano(dx: Boolean, centro: Vector3, normale: Vector3, dita: Vector3, forma: Forma): List<Vector3> {
    val f = dita.normalize()
    val n = normale.normalize()
    val lato = (if (dx) croce(n, f) else croce(f, n)).normalize()   // verso il pollice (palmo = n, come Gesti)
    val polso = centro - f * 0.07f
    val lunghe = if (forma == Forma.PUGNO) 0.06f else 0.18f   // pinza: dita distese, pollice sull'indice
    val punte = listOf(0.025f, 0.008f, -0.01f, -0.028f).map { polso + f * lunghe + lato * it + (if (forma == Forma.PUGNO) n * 0.02f else Vector3(0f)) }
    // pizzico: la punta del pollice tocca quella dell'indice, le altre dita restano aperte
    val pollice = if (forma == Forma.PIZZICO) punte[0] + lato * 0.008f else polso + lato * 0.07f + f * 0.06f
    return listOf(polso, centro, pollice) + punte + listOf(polso + f * 0.09f + lato * 0.025f, polso + f * 0.08f - lato * 0.03f)
  }

  private fun passo(nome: String) {
    if (nome != passoDetto) { passoDetto = nome; Log.i("JarvisXR", "prova gesti: passo $nome") }
  }

  // il punto di partenza di un passo, preso una volta: il pannello si muove mentre lo tieni
  private var punto: Vector3? = null
  private fun fermo(p: Vector3?): Vector3? = punto ?: p?.also { punto = it }
  private fun libera() { punto = null }

  private fun tra(t: Double, a: Double, b: Double) = ((t - a) / (b - a)).coerceIn(0.0, 1.0).toFloat()

  /** Per Gesti.finte: la mano [i] (0 sinistra, 1 destra) adesso, o null se non c'è. */
  fun mano(i: Int): List<Vector3>? {
    val t = (System.currentTimeMillis() - inizio) / 1000.0
    // 20,5–23,5 s: presa col pizzico tenuto (aggiunta il 2026-11-26), poi il resto del copione 3 s più tardi
    if (t >= 20.5 && t < 23.5) return pizzico(i == 1, t)
    return copione(i, if (t >= 23.5) t - 3.0 else t)
  }

  /** Pizzica la finestra davanti in un punto qualsiasi (in alto a destra), tieni fermo, spostala a sinistra, lascia. */
  private fun pizzico(dx: Boolean, t: Double): List<Vector3>? {
    if (t < 21.0 || t >= 23.0) { libera(); return null }
    passo("presa col pizzico (atteso: presa col pizzico)")
    val c = fermo(pannelloDavanti()) ?: return null
    if (!dx) return null
    val dove = c + destra * 0.25f + su * 0.15f - avanti * 0.03f - destra * (0.2f * tra(t, 21.8, 22.4))
    val forma = if (t < 22.7) Forma.PIZZICO else Forma.APERTA
    // la punta dell'indice (dita in su) cade nel punto [dove]
    return mano(true, dove - su * 0.11f, -avanti, su, forma)
  }

  private fun copione(i: Int, t: Double): List<Vector3>? {
    val dx = i == 1
    val pannello = pannelloDavanti()
    return when {
      t < 1.0 -> null
      t < 4.7 -> {   // palmo in su fermo davanti, poi pugno: Jarvis ascolta, smette, e lo porti 30 cm a destra
        passo("parla (atteso: palmo in su, fine ascolto, Jarvis preso in mano, lasciato dove l'hai messo)")
        if (!dx) null
        else {
          val qui = testa + avanti * 0.4f - su * 0.25f + destra * (0.05f + 0.3f * tra(t, 3.0, 3.8))
          when {
            t < 2.8 -> mano(true, qui, su, avanti, Forma.APERTA)
            t < 4.0 -> mano(true, qui, su, avanti, Forma.PUGNO)
            else -> mano(true, qui, destra, avanti, Forma.APERTA)   // si apre di taglio: lo lasci lì
          }
        }
      }
      t < 5.0 -> null
      t < 7.0 -> {   // due mani aperte, palmi uno verso l'altro, da larghe a unite
        passo("raccogli")
        val d = 0.75f - 0.63f * tra(t, 5.5, 5.9)
        val c = testa + avanti * 0.35f - su * 0.2f
        if (dx) mano(true, c + destra * (d / 2), -destra, avanti, Forma.APERTA)
        else mano(false, c - destra * (d / 2), destra, avanti, Forma.APERTA)
      }
      t < 7.5 -> null
      t < 9.5 -> {   // da unite a larghe
        passo("espandi")
        val d = 0.12f + 0.68f * tra(t, 8.0, 8.4)
        val c = testa + avanti * 0.35f - su * 0.2f
        if (dx) mano(true, c + destra * (d / 2), -destra, avanti, Forma.APERTA)
        else mano(false, c - destra * (d / 2), destra, avanti, Forma.APERTA)
      }
      t < 10.5 -> null
      t < 12.0 -> {  // mano aperta che passa veloce da destra a sinistra, lontano dai pannelli
        passo("scaccia")
        if (!dx) null
        else mano(true, testa + avanti * 0.25f - su * 0.3f + destra * (0.3f - 0.5f * tra(t, 11.0, 11.3)), -destra, su, Forma.APERTA)
      }
      t < 13.0 -> null
      t < 14.5 -> {  // davanti al pannello davanti: passa di lato
        passo("sfoglia")
        if (!dx || pannello == null) null
        else {
          val base = pannello - avanti * 0.25f
          mano(true, base + destra * (0.15f - 0.3f * tra(t, 13.5, 13.7)), -destra, su, Forma.APERTA)
        }
      }
      t < 15.0 -> null
      t < 17.0 -> {  // palmo verso il pannello, spinto in avanti
        libera()
        passo("spingi")
        if (!dx || pannello == null) null
        else mano(true, pannello - avanti * (0.45f - 0.25f * tra(t, 15.5, 15.68).toFloat()), avanti, su, Forma.APERTA)
      }
      t < 17.5 -> null
      t < 20.0 -> {  // mano aperta sul pannello davanti, poi chiusa (non sulla maniglia): lo prende e lo sposta di lato
        passo("presa (atteso: presa a mano piena)")
        val c = fermo(pannello)
        if (!dx || c == null) null
        else if (t > 19.3) mano(true, c + destra * 0.25f - avanti * 0.3f, -avanti, su, Forma.APERTA)   // aperta: lasciato
        else mano(true, (c - avanti * 0.05f) + destra * (0.25f * tra(t, 18.3, 19.0)), -avanti, su,
            if (t < 18.0) Forma.APERTA else Forma.PUGNO)
      }
      t < 20.5 -> { libera(); null }
      t < 23.0 -> {  // prendi la cartella col pizzico, chiudi la mano a pugno: palla di carta (richiesta del 2026-11-26)
        passo("palla (atteso: presa col pizzico, palla di carta)")
        val c = fermo(pannello) ?: return null
        if (!dx) return null
        val dove = c + destra * 0.1f - avanti * 0.03f
        val petto = testa + avanti * 0.35f - su * 0.25f + destra * 0.12f
        val pugno = dove - su * 0.11f
        when {
          t < 21.2 -> mano(true, dove - su * 0.11f, -avanti, su, Forma.PIZZICO)
          t < 22.2 -> mano(true, pugno, -avanti, su, Forma.PUGNO)
          else -> mano(true, pugno + (petto - pugno) * tra(t, 22.3, 22.9), -avanti, su, Forma.PUGNO)
        }
      }
      t < 24.0 -> {  // tiro verso il canestro (30° a destra): la mano corre in su e in avanti e si apre
        passo("tiro (atteso: tiro, canestro)")
        val petto = testa + avanti * 0.35f - su * 0.25f + destra * 0.12f
        if (!dx) null
        else {
          val verso = (avanti * 0.866f + destra * 0.5f).normalize()
          val k = tra(t, 23.0, 23.12)
          mano(true, petto + verso * (0.3f * k) + su * (0.25f * k), -avanti, su,
              if (t < 23.12) Forma.PUGNO else Forma.APERTA)
        }
      }
      t < 25.0 -> null
      t < 27.0 -> {  // mani giunte davanti al petto, dita in su
        passo("mani giunte (atteso: mani giunte)")
        val c = testa + avanti * 0.3f - su * 0.3f
        if (dx) mano(true, c + destra * 0.03f, -destra, su, Forma.APERTA)
        else mano(false, c - destra * 0.03f, destra, su, Forma.APERTA)
      }
      else -> {
        if (!finita) { finita = true; Log.i("JarvisXR", "prova gesti: finita") }
        null
      }
    }
  }
}
