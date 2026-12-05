package it.rikyr.jarvisxr

import android.content.Context
import androidx.compose.runtime.mutableStateOf
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.Vector2
import com.meta.spatial.core.Vector3
import com.meta.spatial.isdk.IsdkPanelDimensions
import com.meta.spatial.toolkit.Scale
import org.json.JSONArray
import org.json.JSONObject

/**
 * Finestre ancorate (richiesta dell'utente, 2026-11-27): col 📌 acceso le finestre stanno **in un punto della stanza**
 * (spazio STAGE del visore, che non si sposta col "ricentra") e a ogni avvio dell'app tornano lì, con la grandezza che
 * avevano. Anche quelle aperte (cartelle, foto, finestre e schermi del PC, lo schermo in Moonlight) si **riaprono** da
 * sole: quelle che avevi spostato al loro posto, le altre a ventaglio come sempre. Lo STAGE è legato ai confini del visore: ridisegnandoli i posti cambiano, e si rimettono a mano.
 */
class Ancore(context: Context) {
  private val prefs = context.getSharedPreferences("ancore", Context.MODE_PRIVATE)
  val attive = mutableStateOf(prefs.getBoolean("attive", false))
  private val posti = runCatching { JSONObject(prefs.getString("posti", "{}") ?: "{}") }.getOrDefault(JSONObject())
  private var salvato = posti.toString()
  private val lontane = mutableSetOf<String>()   // in questo avvio il loro posto è altrove: non si sovrascrive

  fun accendi(si: Boolean) {
    attive.value = si
    prefs.edit().putBoolean("attive", si).apply()
  }

  /** Dimentica tutti i posti (quando si riancora si riparte da dove sono le finestre adesso). */
  fun svuota() {
    for (k in posti.keys().asSequence().toList()) posti.remove(k)
    lontane.clear()
    scrivi()
  }

  fun ha(chiave: String) = posti.has(chiave)

  fun ricorda(chiave: String, e: Entity) {
    if (chiave in lontane) return
    posti.put(chiave, posaDi(e))
  }

  /** Posizione, rotazione, scala e misure di un pannello, da salvare. */
  fun posaDi(e: Entity): JSONArray {
    val p = e.posa()
    val a = JSONArray()
    for (v in floatArrayOf(p.t.x, p.t.y, p.t.z, p.q.x, p.q.y, p.q.z, p.q.w, e.scala().x)) a.put(arrotonda(v))
    e.tryGetComponent<IsdkPanelDimensions>()?.dimensions?.takeIf { it.x > 0f }?.let { a.put(arrotonda(it.x)); a.put(arrotonda(it.y)) }
    return a
  }

  /** Rimette un pannello come diceva [posaDi]. */
  fun applica(e: Entity, a: JSONArray) {
    if (a.length() < 8) return
    fun f(i: Int) = a.getDouble(i).toFloat()
    Disposizione.posa(e, Pose(Vector3(f(0), f(1), f(2)), Quaternion(f(6), f(3), f(4), f(5))))
    e.setComponent(Scale(Vector3(f(7))))
    if (a.length() >= 10) e.tryGetComponent<IsdkPanelDimensions>()?.let { d ->
      d.dimensions = Vector2(f(8), f(9)); e.setComponent(d)
    }
  }

  // ---- le finestre aperte, da riaprire al prossimo avvio (cartelle, foto, finestre e schermi del PC, Moonlight)
  private var aperteSalvate = prefs.getString("aperte", "[]") ?: "[]"

  fun aperte(): JSONArray = runCatching { JSONArray(aperteSalvate) }.getOrDefault(JSONArray())

  fun salvaAperte(a: JSONArray) {
    val testo = a.toString()
    if (testo == aperteSalvate) return
    aperteSalvate = testo
    prefs.edit().putString("aperte", testo).apply()
  }

  /** Scrive su disco, solo se è cambiato qualcosa. */
  fun scrivi() {
    val testo = posti.toString()
    if (testo == salvato) return
    salvato = testo
    prefs.edit().putString("posti", testo).apply()
  }

  /**
   * Rimette l'entità al suo posto salvato. False se non ce n'è uno, o se è a più di [LONTANO] metri da [testa] (sei in
   * un'altra stanza, o i confini sono cambiati): allora vale la disposizione normale.
   */
  fun rimetti(chiave: String, e: Entity, testa: Vector3): Boolean {
    val a = posti.optJSONArray(chiave) ?: return false
    if (a.length() < 8) return false
    fun f(i: Int) = a.getDouble(i).toFloat()
    val pos = Vector3(f(0), f(1), f(2))
    if ((pos - testa).length() > LONTANO) { lontane.add(chiave); return false }
    lontane.remove(chiave)
    applica(e, a)
    return true
  }

  private fun arrotonda(v: Float) = Math.round(v * 100_000) / 100_000.0

  companion object {
    const val LONTANO = 6f
  }
}
