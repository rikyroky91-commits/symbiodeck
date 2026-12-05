package it.rikyr.jarvisxr

import android.util.Log
import com.limelight.nvstream.NvConnection
import com.limelight.nvstream.input.MouseButtonPacket
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Lut
import com.meta.spatial.core.SystemManager
import com.meta.spatial.runtime.ButtonBits
import com.meta.spatial.runtime.HitInfo
import com.meta.spatial.runtime.InputListener
import com.meta.spatial.runtime.Scene
import com.meta.spatial.runtime.SceneObject
import com.meta.spatial.toolkit.SceneObjectSystem

/**
 * Il cinema e l'input sullo schermo del PC.
 * - Stanza oscurata come in Jarvis XR (buio 94 %, penombra 70 %, stanza): qui si scurisce la passthrough stessa con
 *   una tabella colori (lo schermo del PC è un livello del compositore e resta pieno).
 * - Puntare lo schermo = mouse del PC (come Moonlight XR), vedi MouseSulPc; il mouse vero del PC spegne le mani
 *   ([mouseDelPc]). Il punto colpito arriva in coordinate della texture.
 */
object Cinema {
  val LUCI = floatArrayOf(0.06f, 0.3f, 1f)       // buio, penombra, stanza
  val BUIO = floatArrayOf(0.94f, 0.7f, 0f)        // opacità della cupola scura (come Jarvis XR)
  val NOMI_LUCI = arrayOf("☾ BUIO", "◐ PENOMBRA", "☀ STANZA")

  fun luce(scene: Scene, fattore: Float) {
    val t = Lut()
    for (r in 0..15) for (g in 0..15) for (b in 0..15) {
      t.setMapping(r, g, b, (r * 17 * fattore).toInt(), (g * 17 * fattore).toInt(), (b * 17 * fattore).toInt())
    }
    runCatching { scene.setPassthroughLUT(t) }.onFailure { Log.w(TAG, "passthrough: ${it.message}") }
  }

  /**
   * La cupola scura attorno a te (come quella di Jarvis XR): una sfera nera semitrasparente vista da dentro, che copre la
   * stanza della passthrough ma non i pannelli (più vicini). Insieme alla tabella colori della passthrough, così la
   * stanza si scurisce anche se il sistema ignora la tabella. [opacita] 0 = niente cupola.
   */
  private var cupolaEntita: Entity? = null

  fun cupola(scene: Scene, opacita: Float) {
    val c = cupolaEntita ?: Entity.create(listOf(
        com.meta.spatial.toolkit.Mesh(android.net.Uri.parse("mesh://sphere"), hittable = com.meta.spatial.toolkit.MeshCollision.NoCollision),
        com.meta.spatial.toolkit.Sphere(8f),
        com.meta.spatial.toolkit.Transform(com.meta.spatial.core.Pose()),
        com.meta.spatial.toolkit.Scale(com.meta.spatial.core.Vector3(-1f, 1f, 1f)),   // girata: si vede da dentro
        com.meta.spatial.toolkit.Visible(false),
    )).also { cupolaEntita = it }
    c.setComponent(com.meta.spatial.toolkit.Material().apply {
      baseColor = com.meta.spatial.core.Color4(0f, 0f, 0f, opacita)
      unlit = true
      alphaMode = com.meta.spatial.runtime.AlphaMode.TRANSLUCENT.mode
    })
    c.setComponent(com.meta.spatial.toolkit.Transform(com.meta.spatial.core.Pose(scene.getViewerPose().t)))
    c.setComponent(com.meta.spatial.toolkit.Visible(opacita > 0.01f))
  }

  /** La cupola resta centrata sulla testa (la chiama il sorvegliante). */
  fun seguiTesta(scene: Scene) {
    val c = cupolaEntita ?: return
    if (c.tryGetComponent<com.meta.spatial.toolkit.Visible>()?.isVisible == true) {
      c.setComponent(com.meta.spatial.toolkit.Transform(com.meta.spatial.core.Pose(scene.getViewerPose().t)))
    }
  }

  // ---------------------------------------------------------------- chi muove il cursore del PC
  /**
   * Mouse del PC: hai mosso il mouse vero (il PC lo dice nel flusso, vedi mouse_vero.py nel pannello) e le mani nel
   * visore non muovono più il cursore, se no mani e mouse se lo contendono e diventa inusabile. Tornano le mani con le
   * mani giunte (gesto "preghiera"), col grilletto del controller sullo schermo o col pulsante della barra.
   */
  val mouseDelPc = androidx.compose.runtime.mutableStateOf(false)
  /** Bacchetta o mouse virtuale in mano: il raggio delle mani non tocca più lo schermo del PC. */
  @Volatile var maniOccupate = false

  /** Avviso e suono quando cambia chi comanda il cursore (lo mette l'attività). */
  var suCambio: ((Boolean) -> Unit)? = null

  fun usaMouseDelPc(si: Boolean) {
    if (mouseDelPc.value == si) return
    mouseDelPc.value = si
    Log.i(TAG, if (si) "schermo: mouse del PC, mani spente" else "schermo: mani e controller di nuovo sul PC")
    suCambio?.invoke(si)
  }

  /** Aggancia il mouse del PC allo schermo; riprova finché l'oggetto della scena non esiste. */
  fun agganciaInput(systemManager: SystemManager, schermo: Entity, larghezza: Int, altezza: Int, conn: () -> NvConnection?,
                    riprova: (Runnable) -> Unit) {
    val so = systemManager.findSystem<SceneObjectSystem>().getSceneObject(schermo)
    if (so == null) {
      riprova(Runnable { agganciaInput(systemManager, schermo, larghezza, altezza, conn, riprova) })
      return
    }
    so.thenAccept { it.addInputListener(MouseSulPc(larghezza, altezza, conn)) }
  }

  /**
   * Il raggio sullo schermo = mouse del PC (come Moonlight XR).
   * - Controller: grilletto = clic sinistro, A/X = destro, levetta su/giù = rotella (come prima).
   * - Mani: il cursore è filtrato (il tremolio della mano si ferma, i movimenti grandi passano subito). Il pizzico fa il
   *   clic **dove puntavi prima di pizzicare** (chiudere le dita sposta il raggio verso il basso: era il clic impreciso)
   *   e il cursore resta fermo finché non sposti la mano di un bel pezzo (allora è un trascinamento). Pizzico lungo e
   *   fermo (0,7 s) = clic destro. Gli altri "pulsanti" delle mani non fanno niente (davano il clic destro per sbaglio).
   * - Con due mani sullo schermo comanda una sola: quella che ha pizzicato per ultima.
   */
  private class MouseSulPc(val w: Int, val h: Int, val conn: () -> NvConnection?) : InputListener {
    private var primo = true
    private var ultimaRotella = 0L
    private val puntatore = PuntatoreMano()          // filtro, clic fermo, clic destro (logica provata in app/src/test)
    private var sorgente: Entity? = null
    private var ultimoDaSorgente = 0L
    private var inviatoX = -1
    private var inviatoY = -1
    private var bitVisti = 0

    private fun manda(c: NvConnection, x: Float, y: Float) {
      val px = (x.coerceIn(0f, 1f) * w).toInt()
      val py = (y.coerceIn(0f, 1f) * h).toInt()
      if (px == inviatoX && py == inviatoY) return
      inviatoX = px; inviatoY = py
      c.sendMousePosition(px.toShort(), py.toShort(), w.toShort(), h.toShort())
    }

    private fun esegui(c: NvConnection, eventi: List<PuntatoreMano.Evento>) {
      for (e in eventi) when (e) {
        is PuntatoreMano.Evento.Muovi -> manda(c, e.x, e.y)
        PuntatoreMano.Evento.GiuSinistro -> c.sendMouseButtonDown(MouseButtonPacket.BUTTON_LEFT)
        PuntatoreMano.Evento.SuSinistro -> c.sendMouseButtonUp(MouseButtonPacket.BUTTON_LEFT)
        PuntatoreMano.Evento.ClicDestro -> {
          c.sendMouseButtonDown(MouseButtonPacket.BUTTON_RIGHT)
          c.sendMouseButtonUp(MouseButtonPacket.BUTTON_RIGHT)
          Suoni.bip(520f, 0.05f, 0.04f)
        }
      }
    }

    override fun onInput(receiver: SceneObject, hitInfo: HitInfo, sourceOfInput: Entity, changed: Int, clicked: Int,
                         downTime: Long): Boolean {
      val c = conn() ?: return false
      val uv = hitInfo.textureCoordinate
      if (primo) { primo = false; Log.i(TAG, "schermo: prima coordinata ${uv.x}, ${uv.y} (0,0 = in alto a sinistra?)") }
      val mano = sourceOfInput.tryGetComponent<com.meta.spatial.toolkit.Controller>()?.type ==
          com.meta.spatial.toolkit.ControllerType.HAND
      val sinistro = ButtonBits.ButtonTriggerL or ButtonBits.ButtonTriggerR
      if (mano && maniOccupate) { esegui(c, puntatore.lascia()); return true }
      if (mouseDelPc.value) {
        // comanda il mouse vero; il grilletto del controller sullo schermo ridà il cursore al visore
        if (!mano && changed and sinistro != 0 && clicked and sinistro != 0) usaMouseDelPc(false)
        else { esegui(c, puntatore.lascia()); return false }
      }
      return if (mano) mano(c, uv.x, uv.y, sourceOfInput, changed, clicked, sinistro)
          else controller(c, uv.x, uv.y, changed, clicked, sinistro)
    }

    private fun controller(c: NvConnection, x: Float, y: Float, changed: Int, clicked: Int, sinistro: Int): Boolean {
      manda(c, x, y)
      val destro = ButtonBits.ButtonA or ButtonBits.ButtonX
      if (changed and sinistro != 0) {
        if (clicked and sinistro != 0) c.sendMouseButtonDown(MouseButtonPacket.BUTTON_LEFT) else c.sendMouseButtonUp(MouseButtonPacket.BUTTON_LEFT)
      }
      if (changed and destro != 0) {
        if (clicked and destro != 0) c.sendMouseButtonDown(MouseButtonPacket.BUTTON_RIGHT) else c.sendMouseButtonUp(MouseButtonPacket.BUTTON_RIGHT)
      }
      val ora = System.currentTimeMillis()
      if (ora - ultimaRotella > 60) {
        val su = ButtonBits.ButtonThumbLU or ButtonBits.ButtonThumbRU
        val giu = ButtonBits.ButtonThumbLD or ButtonBits.ButtonThumbRD
        if (clicked and su != 0) { c.sendMouseHighResScroll(60); ultimaRotella = ora }
        else if (clicked and giu != 0) { c.sendMouseHighResScroll(-60); ultimaRotella = ora }
      }
      return true
    }

    private fun mano(c: NvConnection, x: Float, y: Float, s: Entity, changed: Int, clicked: Int, sinistro: Int): Boolean {
      val ora = System.currentTimeMillis()
      val inizia = changed and sinistro != 0 && clicked and sinistro != 0
      val finisce = changed and sinistro != 0 && clicked and sinistro == 0
      // una mano sola comanda: l'altra prende il posto solo se pizzica o se la prima tace da 250 ms
      if (sorgente != s) {
        if (sorgente != null && ora - ultimoDaSorgente < 250 && !inizia) return true
        esegui(c, puntatore.lascia())
        sorgente = s
      }
      if (ora - ultimoDaSorgente > 400) esegui(c, puntatore.lascia())   // la mano era sparita
      ultimoDaSorgente = ora
      if (clicked != 0 && clicked != bitVisti) { bitVisti = clicked; Log.i(TAG, "schermo: mano, pulsanti 0x${Integer.toHexString(clicked)}") }
      esegui(c, puntatore.punto(ora, x, y, inizia, finisce))
      return true
    }
  }

  private const val TAG = "JarvisXR"
}
