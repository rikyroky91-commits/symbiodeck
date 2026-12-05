package it.rikyr.jarvisxr.magia

import android.net.Uri
import android.util.Log
import com.meta.spatial.core.Color4
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.Vector3
import com.meta.spatial.runtime.AlphaMode
import com.meta.spatial.runtime.Scene
import com.meta.spatial.toolkit.Material
import com.meta.spatial.toolkit.Mesh
import com.meta.spatial.toolkit.MeshCollision
import com.meta.spatial.toolkit.Scale
import com.meta.spatial.toolkit.Sphere
import com.meta.spatial.toolkit.Transform
import com.meta.spatial.toolkit.Visible
import it.rikyr.jarvisxr.Disposizione
import it.rikyr.jarvisxr.Suoni
import it.rikyr.jarvisxr.Tocchi
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/** Una mano come la vede [it.rikyr.jarvisxr.Gesti] a questo fotogramma. */
class ManoVista(val valida: Boolean, val palmo: Vector3, val normale: Vector3, val polso: Vector3, val pollice: Vector3,
                val indice: Vector3, val medio: Vector3, val anulare: Vector3, val nocca: Vector3, val pinza: Boolean,
                val pugno: Boolean)

/** Un pannello che la bacchetta può ritagliare e il mouse virtuale può usare. */
class Superficie(val id: Int, val posa: Pose, val larghezza: Float, val altezza: Float, val tipo: Tipo,
                 /** l'immagine dentro il pannello (sinistra, alto, larghezza, altezza in frazioni), per il ritaglio */
                 val immagine: FloatArray?, val fonte: Map<String, String>,
                 /** per le superfici non piane (schermo curvo): (occhio, punta) → (u, v, distanza) detto dall'SDK */
                 val raggio: ((V, V) -> Triple<Float, Float, Float>?)? = null) {
  fun colpisci(occhio: V, punta: V): Triple<Float, Float, Float>? = if (raggio != null) raggio.invoke(occhio, punta)
      else Mira.colpisci(occhio, punta, Mira.Piano(V(posa.t.x, posa.t.y, posa.t.z), posa.right().let { V(it.x, it.y, it.z) },
          posa.up().let { V(it.x, it.y, it.z) }, larghezza, altezza))
  enum class Tipo { SCHERMO_PC, IMMAGINE, PANNELLO }
}

/** Il disegno finito: dove cade (superficie e punti 0..1 sulla sua immagine) oppure la stanza (punti nel mondo). */
class Disegno(val superficie: Superficie?, val punti: List<Pair<Float, Float>>, val stanza: List<Pair<V, V>>)

/** Il PC dietro lo schermo di Moonlight: movimenti relativi e tasti, come un mouse vero. */
interface MousePc {
  /** La freccia in (u, v) dello schermo (0..1): il cursore del PC va lì. */
  fun posiziona(u: Float, v: Float)
  fun muovi(dx: Int, dy: Int)
  fun tasto(destro: Boolean, giu: Boolean)
  fun scorri(quanto: Int)
}

/**
 * Bacchetta magica e mouse virtuale (richiesta dell'utente, 2026-11-27).
 *
 * **Fondina** ([Fondina]), come in Half-Life: Alyx: la destra va al polso sinistro → sopra il polso compaiono bacchetta e
 * mouse; chiudi la mano (pizzico o pugno) su quello che vuoi. Per rimetterlo via: riporta la mano al polso sinistro.
 * - **Bacchetta**: pollice e indice uniti = la punta scrive con la luce; lascia = fatto. Il disegno si ritaglia da quello
 *   che hai dietro la punta, visto dal tuo occhio: schermo del PC, finestra, foto, o la stanza.
 * - **Mouse**: la freccia segue l'indice ([MouseIndice]), indice sul pollice o sul mouse = clic, due volte = destro; muove una freccia **libera nello spazio** ([Puntatore]): passa da
 *   una finestra all'altra e sullo schermo del PC in Moonlight, dove muove il cursore vero del PC.
 */
class Strumenti(private val scene: Scene, private val mondo: Mondo) {
  interface Mondo {
    fun superfici(): List<Superficie>
    /** Il mouse del PC, se lo schermo in Moonlight è visibile. */
    fun mousePc(): MousePc?
    fun tocco(id: Int, u: Float, v: Float, azione: Int)          // MotionEvent.ACTION_DOWN / MOVE / UP
    fun rotella(id: Int, u: Float, v: Float, quanto: Float)
    /** La freccia passa sopra il pannello [id] (u, v), o ne esce (u < 0). */
    fun sopra(id: Int, u: Float, v: Float) {}
    fun disegnato(d: Disegno)
    /** Il raggio occhio→punta è sulla scheda della bacchetta (lì il pizzico preme, non scrive). */
    fun sullaScheda(occhio: Vector3, punta: Vector3): Boolean
    /** Con un oggetto in mano i pannelli non si spostano e le mani non cliccano da sole. */
    fun impegna(si: Boolean)
    fun avviso(testo: String)
  }

  enum class Stato { NIENTE, BACCHETTA, MOUSE }

  var stato = Stato.NIENTE
    private set
  private var statoDa = 0L
  private val fondina = Fondina()
  private val mouse = MouseIndice()
  private var fondinaVisibile = 0f

  /** Mani occupate: gli altri gesti aspettano (oggetto in mano, o la destra alla fondina sul polso). */
  val impegnate: Boolean get() = stato != Stato.NIENTE || fondinaVisibile > 0.4f
  /** La destra va verso il polso sinistro: Jarvis (palmo in su) non deve partire. */
  var maniVicine = false
    private set

  // ---------------------------------------------------------------- modelli
  private fun modello(nome: String) = Entity.create(listOf(
      Mesh(Uri.parse("apk:///modelli/$nome.glb"), hittable = MeshCollision.NoCollision),
      Transform(Pose()), Scale(Vector3(1f)), Visible(false)))

  private fun luce(raggio: Float, colore: Color4) = Entity.create(listOf(
      Mesh(Uri.parse("mesh://sphere"), hittable = MeshCollision.NoCollision), Sphere(raggio),
      Material().apply { baseColor = colore; unlit = true; alphaMode = AlphaMode.TRANSLUCENT.mode },
      Transform(Pose()), Scale(Vector3(1f)), Visible(false)))

  private val bacchetta by lazy { modello("bacchetta") }
  private val topo by lazy { modello("mouse") }
  private val freccia by lazy { modello("freccia") }
  private val punta by lazy { luce(0.007f, Color4(1f, 0.93f, 0.7f, 0.95f)) }
  private val alone by lazy { luce(0.018f, Color4(0.5f, 0.8f, 1f, 0.28f)) }
  private val scintille by lazy { List(14) { luce(0.0028f, Color4(1f, 0.85f, 0.45f, 0.9f)) } }
  private val mirino by lazy { luce(0.009f, Color4(1f, 0.72f, 0.2f, 0.95f)) }
  private val mirinoNo by lazy { luce(0.007f, Color4(0.6f, 0.65f, 0.7f, 0.7f)) }
  private val inchiostro by lazy { List(MAX_INCHIOSTRO) { luce(0.0042f, Color4(0.75f, 0.92f, 1f, 0.95f)) } }
  /** Un alone morbido ogni [OGNI_ALONE] punti: il tratto sembra luce che si spande, non perline. */
  private val aloniInchiostro by lazy { List(MAX_INCHIOSTRO / OGNI_ALONE + 1) { luce(0.012f, Color4(0.6f, 0.5f, 1f, 0.2f)) } }

  /** Il colore del materiale di una luce (una volta per punto, non a ogni fotogramma). */
  private fun colora(e: Entity, c: Color4) =
      e.setComponent(Material().apply { baseColor = c; unlit = true; alphaMode = AlphaMode.TRANSLUCENT.mode })

  private fun mostra(e: Entity, si: Boolean) = e.setComponent(Visible(si))
  private fun metti(e: Entity, pos: Vector3, q: Quaternion = Quaternion(), scala: Float = 1f) {
    Disposizione.posa(e, Pose(pos, q))
    e.setComponent(Scale(Vector3(scala)))
  }

  private fun v(p: Vector3) = V(p.x, p.y, p.z)

  /** La rotazione che porta +Y del modello (la sua lunghezza) lungo [d]. */
  private fun lungo(d: Vector3): Quaternion {
    val n = d.normalize()
    val w = 1f + n.y
    if (w < 1e-4f) return Quaternion(0f, 1f, 0f, 0f)
    // asse = y × d
    val x = n.z
    val z = -n.x
    val l = sqrt(w * w + x * x + z * z)
    return Quaternion(w / l, x / l, 0f, z / l)
  }

  /** La rotazione che porta +Y su [y] e +Z il più vicino possibile a [z]. */
  private fun assi(y: Vector3, z: Vector3): Quaternion {
    val b = v(y).unitario()
    val c = (v(z) - b * v(z).dot(b)).unitario()
    if (c.lunghezza() < 0.5f) return lungo(y)
    val a = b.cross(c)
    // matrice con colonne a, b, c → quaternione
    val tr = a.x + b.y + c.z
    return if (tr > 0f) {
      val s = sqrt(tr + 1f) * 2f
      Quaternion(s / 4f, (b.z - c.y) / s, (c.x - a.z) / s, (a.y - b.x) / s)
    } else if (a.x > b.y && a.x > c.z) {
      val s = sqrt(1f + a.x - b.y - c.z) * 2f
      Quaternion((b.z - c.y) / s, s / 4f, (b.x + a.y) / s, (c.x + a.z) / s)
    } else if (b.y > c.z) {
      val s = sqrt(1f + b.y - a.x - c.z) * 2f
      Quaternion((c.x - a.z) / s, (b.x + a.y) / s, s / 4f, (c.y + b.z) / s)
    } else {
      val s = sqrt(1f + c.z - a.x - b.y) * 2f
      Quaternion((a.y - b.x) / s, (c.x + a.z) / s, (c.y + b.z) / s, s / 4f)
    }
  }

  // ---------------------------------------------------------------- ciclo
  fun passo(sinistra: ManoVista, destra: ManoVista) {
    val ora = System.currentTimeMillis()
    val polsoS = sinistra.polso.takeIf { sinistra.valida }?.let { v(it) }
    val palmoS = sinistra.palmo.takeIf { sinistra.valida }?.let { v(it) }
    val presa = if (destra.valida) v((destra.pollice + destra.indice) * 0.5f) else null
    val chiusa = destra.valida && (destra.pinza || destra.pugno)
    val lato = v(scene.getViewerPose().right().let { Vector3(it.x, 0f, it.z).normalize() })
    // con il mouse in mano e un tasto giù, o mentre disegni, non si rimette via per sbaglio
    val f = fondina.passo(ora, polsoS, palmoS, presa, chiusa, lato, inMano = stato != Stato.NIENTE,
        ferma = scrive || mouse.tastoGiu)
    maniVicine = f.vicine
    fondinaVisibile = f.visibile
    mostraFondina(f, ora)
    when (f.evento) {
      Fondina.Evento.BACCHETTA -> prendi(Stato.BACCHETTA, ora)
      Fondina.Evento.MOUSE -> prendi(Stato.MOUSE, ora)
      Fondina.Evento.RIPONI -> {
        Log.i(TAG, "gesto: oggetto rimesso via")
        mettiVia()
        Suoni.bip(300f, 0.14f, 0.06f)
      }
      Fondina.Evento.NIENTE -> {}
    }
    when (stato) {
      Stato.BACCHETTA -> usaBacchetta(ora, destra)
      Stato.MOUSE -> usaMouse(ora, destra)
      Stato.NIENTE -> {}
    }
    // il pizzico di chi prende, scrive o fa la rotella non deve premere i pulsanti che ha davanti
    if (scrive || stato == Stato.MOUSE || fondinaVisibile > 0.4f) Tocchi.blocca()
    aggiornaInchiostro(ora)
    usaMouseEsterno(ora)
  }

  /** Rimette via tutto (anche quando l'app va in pausa o compare una conferma): nessun tasto del PC resta giù. */
  fun mettiVia() {
    if (stato == Stato.MOUSE) {
      esegui(mouse.lascia())
      sotto?.takeIf { it.tipo != Superficie.Tipo.SCHERMO_PC }?.let { mondo.sopra(it.id, -1f, -1f) }
    }
    val avevo = stato != Stato.NIENTE
    stato = Stato.NIENTE
    scrive = false
    tratto.clear()
    sotto = null
    premutoSu = null
    ultimoPalmo = null
    if (avevo) {
      for (e in listOf(bacchetta, topo, freccia, punta, alone, mirino, mirinoNo) + scintille) mostra(e, false)
      spegniInchiostro()
      mondo.impegna(false)
      fondina.azzera()
    }
  }

  // ---------------------------------------------------------------- la fondina sul polso sinistro
  private val luceFondina by lazy { luce(0.03f, Color4(1f, 0.8f, 0.35f, 0.35f)) }
  private var fondinaMostrata = false
  private var fondinaSpiegata = false

  /** Bacchetta e mouse in piccolo sopra il polso sinistro, che crescono mentre la destra arriva; quello a portata brilla. */
  private fun mostraFondina(f: Fondina.Stato, ora: Long) {
    if (stato != Stato.NIENTE || f.visibile < 0.02f) {
      if (fondinaMostrata) {
        if (stato == Stato.NIENTE) { mostra(bacchetta, false); mostra(topo, false) }
        mostra(luceFondina, false)
        fondinaMostrata = false
      }
      return
    }
    if (!fondinaMostrata) Log.i(TAG, "gesto: fondina sul polso")
    fondinaMostrata = true
    if (!fondinaSpiegata && f.visibile > 0.8f) {
      fondinaSpiegata = true
      mondo.avviso("✨ Chiudi la mano sulla bacchetta o sul mouse per prenderli")
    }
    val k = f.visibile * f.visibile * (3f - 2f * f.visibile)
    val giro = (ora % 5000) / 5000f * (2f * Math.PI.toFloat())
    val su = Vector3(0f, 1f, 0f)
    val b = Vector3(f.bacchetta.x, f.bacchetta.y, f.bacchetta.z)
    val m = Vector3(f.mouse.x, f.mouse.y, f.mouse.z)
    // la bacchetta in piedi, centrata sul suo posto (l'origine del modello è l'impugnatura, il centro 9,5 cm più su)
    val sb = 0.5f * SCALA_BACCHETTA * k * (if (f.vicino == 0) 1.25f else 1f)
    metti(bacchetta, b - su * (0.095f * sb), Quaternion(cos(giro / 2), 0f, sin(giro / 2), 0f), sb)
    val sm = 0.85f * k * (if (f.vicino == 1) 1.25f else 1f)
    metti(topo, m, assi(Vector3(sin(giro), 0f, cos(giro)), su), sm)
    mostra(bacchetta, true); mostra(topo, true)
    if (f.vicino >= 0) {
      metti(luceFondina, if (f.vicino == 0) b else m, scala = 1f + 0.15f * sin(ora / 120f))
      mostra(luceFondina, true)
    } else mostra(luceFondina, false)
  }

  private fun prendi(cosa: Stato, ora: Long) {
    stato = cosa
    statoDa = ora
    vistaDa = ora
    primaVolta = true
    prontoMouse = false
    mondo.impegna(true)
    mostra(luceFondina, false)
    mostra(bacchetta, cosa == Stato.BACCHETTA)
    mostra(topo, cosa == Stato.MOUSE)
    Suoni.bip(if (cosa == Stato.BACCHETTA) 880f else 700f, 0.12f, 0.07f)
    Log.i(TAG, "gesto: " + if (cosa == Stato.BACCHETTA) "bacchetta in mano" else "mouse in mano")
    if (cosa == Stato.BACCHETTA) {
      prontaAScrivere = false
      mondo.avviso("🪄 Unisci pollice e indice per scrivere con la luce: cerchia quello che vuoi sapere")
    } else {
      puntaDoveGuardi()
      mondo.avviso("🖱 La freccia segue il tuo indice · indice sul pollice (o sul mouse) = clic, due volte = destro, " +
          "tieni chiuso = trascini")
    }
  }

  // ---------------------------------------------------------------- bacchetta
  private var posizione = Vector3(0f)
  private var direzione = Vector3(0f, 1f, 0f)
  private var primaVolta = true
  private var prontaAScrivere = false      // il pizzico con cui l'hai presa non scrive
  private var scrive = false
  private var ignora = false
  private val tratto = mutableListOf<Pair<V, V>>()     // (punta, occhio)
  private var vistaDa = 0L

  private fun usaBacchetta(ora: Long, m: ManoVista) {
    if (!m.valida) {
      if (scrive && ora - vistaDa > 350) finisciTratto(ora)
      if (ora - vistaDa > 1500) for (e in listOf(bacchetta, punta, alone, mirino, mirinoNo) + scintille) mostra(e, false)
      return
    }
    val salto = ora - vistaDa > 300
    vistaDa = ora
    val presa = (m.pollice + m.nocca) * 0.5f
    val verso = (m.nocca - m.polso).normalize()
    if (primaVolta || salto || ora - statoDa < 60) { posizione = presa; direzione = verso; primaVolta = false }
    else {
      posizione += (presa - posizione) * 0.55f
      direzione = (direzione + (verso - direzione) * 0.35f).normalize()
    }
    val cima = posizione + direzione * LUNGHEZZA
    metti(bacchetta, posizione, lungo(direzione), SCALA_BACCHETTA)
    mostra(bacchetta, true)
    val t = ora / 1000f
    val pulsa = if (scrive) 1.6f + 0.35f * sin(t * 22) else 1f + 0.18f * sin(t * 3)
    metti(punta, cima, scala = pulsa); mostra(punta, true)
    metti(alone, cima, scala = pulsa * if (scrive) 1.5f else 1f); mostra(alone, true)
    // scintille che girano e cadono dalla punta
    for ((i, s) in scintille.withIndex()) {
      val fase = ((t * (if (scrive) 1.9f else 0.7f)) + i / scintille.size.toFloat()) % 1f
      val a = i * 2.4f + t
      val r = (if (scrive) 0.045f else 0.022f) * fase
      metti(s, cima + Vector3(cos(a) * r, sin(a * 1.7f) * r - 0.04f * fase * fase, sin(a) * r),
          scala = (1f - fase) * if (scrive) 1.4f else 0.8f)
      mostra(s, true)
    }

    mira(cima)
    if (!m.pinza) { prontaAScrivere = true; ignora = false }
    val occhio = scene.getViewerPose().t
    if (m.pinza && prontaAScrivere && !scrive && !ignora && ora - statoDa > 500) {
      if (mondo.sullaScheda(occhio, cima)) ignora = true      // pizzico su un pulsante della scheda
      else {
        scrive = true
        spegniInchiostro()
        tratto.clear()
        Suoni.bip(1500f, 0.09f, 0.035f)
        Log.i(TAG, "gesto: la bacchetta scrive")
      }
    }
    if (scrive) {
      if (!m.pinza) finisciTratto(ora)
      else {
        val p = v(cima)
        val ultimo = tratto.lastOrNull()?.first
        if (ultimo == null || (p - ultimo).lunghezza() > PASSO) {
          if (tratto.size < MAX_INCHIOSTRO) {
            val k = tratto.size
            val e = inchiostro[k]
            // i colori scorrono lungo il tratto: azzurro, blu, viola, rosa, arancio e di nuovo azzurro
            val c = Arcobaleno.colore(k / 46f)
            colora(e, Color4(c[0], c[1], c[2], 0.95f))
            metti(e, cima); mostra(e, true)
            if (k % OGNI_ALONE == 0) aloniInchiostro[k / OGNI_ALONE].let {
              colora(it, Color4(c[0], c[1], c[2], 0.22f)); metti(it, cima); mostra(it, true)
            }
            if (k % 6 == 0) colora(alone, Color4(c[0], c[1], c[2], 0.32f))       // la punta prende il colore del tratto
            tratto += p to v(occhio)
          }
        }
      }
    }
  }

  private var inchiostroFino = 0L
  private var ultimoMirino = 0L

  /**
   * Il mirino: dove cade la riga occhio → punta sul pannello più vicino. Oro = lì si ritaglia (schermo del PC,
   * finestra, foto); grigio = un pannello di Jarvis (non si ritaglia); niente = la stanza (foto dalla telecamera).
   * Così si vede prima di disegnare cosa verrà preso. Ogni 3 fotogrammi basta.
   */
  private fun mira(cima: Vector3) {
    val ora = System.currentTimeMillis()
    if (ora - ultimoMirino < 40) return
    ultimoMirino = ora
    val occhio = v(scene.getViewerPose().t)
    val p = v(cima)
    val dir = (p - occhio).unitario()
    var meglio: Pair<Superficie, Float>? = null
    for (s in mondo.superfici()) {
      val c = s.colpisci(occhio, p) ?: continue
      val area = s.immagine ?: floatArrayOf(0f, 0f, 1f, 1f)
      val x = (c.first - area[0]) / area[2]
      val y = (c.second - area[1]) / area[3]
      if (c.first in 0f..1f && c.second in 0f..1f && (meglio == null || c.third < meglio.second)) {
        meglio = (if (x in 0f..1f && y in 0f..1f) s else Superficie(s.id, s.posa, s.larghezza, s.altezza,
            Superficie.Tipo.PANNELLO, null, emptyMap())) to c.third
      }
    }
    val (s, t) = meglio ?: run { mostra(mirino, false); mostra(mirinoNo, false); return }
    val punto = occhio + dir * (t - 0.01f)          // un centimetro davanti al vetro
    val buono = s.tipo != Superficie.Tipo.PANNELLO
    val e = if (buono) mirino else mirinoNo
    metti(e, Vector3(punto.x, punto.y, punto.z), scala = if (scrive) 1.3f else 1f + 0.15f * sin(ora / 160f))
    mostra(e, true)
    mostra(if (buono) mirinoNo else mirino, false)
  }

  private var ultimaOnda = 0L
  private var lampoDa = 0L          // il disegno è finito e preso: il tratto si accende e si chiude (stile Apple Intelligence)

  /**
   * L'effetto del tratto: un'onda di luce che corre lungo i colori mentre disegni; quando hai finito e il disegno è
   * preso, l'onda accelera, tutto si gonfia di luce e poi si spegne dal primo punto all'ultimo, come una scia che si
   * chiude. Solo la scala cambia a ogni fotogramma (i colori si danno una volta), ~35 volte al secondo.
   */
  private fun aggiornaInchiostro(ora: Long) {
    if (inchiostroFino != 0L && ora > inchiostroFino && !scrive) { spegniInchiostro(); return }
    val n = tratto.size
    if (n == 0 || ora - ultimaOnda < 28) return
    ultimaOnda = ora
    val t = ora / 1000f
    val lampo = if (lampoDa == 0L) -1f else (ora - lampoDa) / 1000f
    for (i in 0 until n) {
      val forma = Arcobaleno.onda(i, n, t, lampo)
      metti(inchiostro[i], tratto[i].first.let { Vector3(it.x, it.y, it.z) }, scala = forma)
      if (i % OGNI_ALONE == 0) aloniInchiostro[i / OGNI_ALONE].let {
        metti(it, tratto[i].first.let { p -> Vector3(p.x, p.y, p.z) }, scala = forma * (if (lampo >= 0f) 1.4f else 1f))
      }
    }
  }

  private fun spegniInchiostro() {
    inchiostroFino = 0L
    lampoDa = 0L
    for (e in inchiostro) mostra(e, false)
    for (e in aloniInchiostro) mostra(e, false)
    if (!scrive) tratto.clear()
  }

  private fun finisciTratto(ora: Long) {
    scrive = false
    inchiostroFino = ora + 2500
    colora(alone, Color4(0.5f, 0.8f, 1f, 0.28f))
    val punti = tratto.toList()
    var lungo = 0f
    for (i in 1 until punti.size) lungo += (punti[i].first - punti[i - 1].first).lunghezza()
    if (punti.size < 4 || lungo < 0.05f) { spegniInchiostro(); Log.i(TAG, "disegno troppo corto"); return }
    Suoni.bip(990f, 0.18f, 0.07f)
    lampoDa = ora
    inchiostroFino = ora + (Arcobaleno.DURATA_LAMPO * 1000).toLong()
    val d = bersaglioDelDisegno(punti)
    Log.i(TAG, "gesto: disegno di ${punti.size} punti su " + (d?.superficie?.tipo?.name ?: if (d != null) "stanza" else "niente"))
    if (d != null) mondo.disegnato(d)
  }

  /** Il pannello dietro il disegno (almeno il 60 % dei punti, il più vicino), se no la stanza. */
  private fun bersaglioDelDisegno(punti: List<Pair<V, V>>): Disegno? {
    var meglio: Superficie? = null
    var meglioPunti: List<Pair<Float, Float>> = emptyList()
    var meglioDistanza = Float.MAX_VALUE
    for (s in mondo.superfici()) {
      val area = s.immagine ?: floatArrayOf(0f, 0f, 1f, 1f)
      val dentro = mutableListOf<Pair<Float, Float>>()
      var quanti = 0
      var distanza = 0f
      for ((p, occhio) in punti) {
        val c = s.colpisci(occhio, p) ?: continue
        val x = (c.first - area[0]) / area[2]
        val y = (c.second - area[1]) / area[3]
        dentro += x to y
        if (x in -0.1f..1.1f && y in -0.1f..1.1f) { quanti++; distanza += c.third }
      }
      if (quanti < punti.size * 0.6f) continue
      distanza /= quanti
      if (distanza < meglioDistanza) { meglio = s; meglioPunti = dentro; meglioDistanza = distanza }
    }
    val s = meglio ?: return Disegno(null, emptyList(), punti)
    if (s.tipo == Superficie.Tipo.PANNELLO) {
      mondo.avviso("Quel pannello non si ritaglia: cerchia lo schermo del PC, una finestra, una foto o un oggetto vero")
      return null
    }
    return Disegno(s, meglioPunti, punti)
  }

  // ---------------------------------------------------------------- mouse virtuale
  private var ultimoPalmo: Vector3? = null
  private var prontoMouse = false
  private var diagDa = 0L
  private var accX = 0f
  private var accSu = 0f
  /** Dove puntava la freccia negli ultimi istanti: il clic la riporta dov'era prima che il dito partisse. */
  private val storia = ArrayDeque<Pair<Long, V>>()
  /** Dove punta la freccia dal tuo occhio (fissa nella stanza, vedi [Puntatore]). */
  private var direzioneFreccia = V(0f, 0f, 1f)
  private var distanzaFreccia = 1.2f
  /** La superficie sotto la freccia (null = nel vuoto) e il punto (u, v) su di essa. */
  private var sotto: Superficie? = null
  private var u = 0.5f
  private var vv = 0.5f
  private var premutoSu: Superficie? = null     // con un tasto giù la freccia resta su quella superficie (trascinare)
  private var mandatoU = -1f
  private var mandatoV = -1f

  private fun usaMouse(ora: Long, m: ManoVista) {
    if (!m.valida) {
      if (ora - vistaDa > 250) esegui(mouse.lascia())
      if (ora - vistaDa > 1500) mostra(topo, false)
      aggiornaFreccia()
      return
    }
    vistaDa = ora
    if (!prontoMouse) {
      if (m.pinza || m.pugno) {
        metti(topo, m.palmo + m.normale * 0.024f, assi((m.nocca - m.polso).normalize(), m.normale)); mostra(topo, true)
        aggiornaFreccia()
        return
      }
      prontoMouse = true
      ultimoPalmo = null
    }
    val testa = scene.getViewerPose()
    val destra = testa.right().let { Vector3(it.x, 0f, it.z).normalize() }
    // il mouse sta nel palmo, il muso verso le nocche
    val muso = (m.nocca - m.polso).normalize()
    val centroMouse = m.palmo + m.normale * 0.024f
    metti(topo, centroMouse, assi(muso, m.normale))
    mostra(topo, true)
    // la freccia segue la punta dell'indice: destra/sinistra rispetto a dove guardi e su/giù; lo spostamento si somma
    // negli assi di adesso, così girare la testa da sola non muove la freccia
    val prima = ultimoPalmo
    ultimoPalmo = m.indice
    if (prima != null) {
      val d = m.indice - prima
      if (d.length() < 0.15f) {
        accX += d.x * destra.x + d.z * destra.z
        accSu += d.y
      }
    }
    esegui(mouse.passo(ora, MouseIndice.Dati(accX, accSu, (m.indice - m.pollice).length(), (m.indice - centroMouse).length())))
    aggiornaFreccia()
    if (ora - diagDa > 1000) {
      diagDa = ora
      Log.i(TAG, "mouse diag: ${mouse.diagPunti.toInt()} punti, clic ${mouse.diagClic}, " +
          "indice-pollice ${"%.1f".format((m.indice - m.pollice).length() * 100)} cm, " +
          "indice-mouse ${"%.1f".format((m.indice - centroMouse).length() * 100)} cm, sotto ${sotto?.id ?: "vuoto"}")
      mouse.diagPunti = 0f; mouse.diagClic = 0
    }
  }

  /** Appena preso: la freccia parte da dove guardi. */
  private fun puntaDoveGuardi() {
    direzioneFreccia = v(scene.getViewerPose().forward()).unitario()
    sotto = null; premutoSu = null; mandatoU = -1f
    cercaSotto()
  }

  /**
   * La superficie più vicina sotto la freccia. Con un tasto giù si resta su quella dove l'hai premuto (u, v fermi al
   * bordo se esci), come un mouse vero che trascina fuori dalla finestra.
   */
  private fun cercaSotto() {
    val occhio = v(scene.getViewerPose().t)
    val punta = occhio + direzioneFreccia
    val tenuta = premutoSu
    if (tenuta != null) {
      val s = mondo.superfici().firstOrNull { it.id == tenuta.id } ?: run { premutoSu = null; return cercaSotto() }
      val c = s.colpisci(occhio, punta)
      if (c != null) { u = c.first.coerceIn(0f, 1f); vv = c.second.coerceIn(0f, 1f); distanzaFreccia = c.third }
      sotto = s
      return
    }
    var meglio: Superficie? = null
    var colpo: Triple<Float, Float, Float>? = null
    for (s in mondo.superfici()) {
      if (s.tipo == Superficie.Tipo.SCHERMO_PC && mondo.mousePc() == null) continue
      val c = s.colpisci(occhio, punta) ?: continue
      if (c.first in 0f..1f && c.second in 0f..1f && c.third > 0.1f && (colpo == null || c.third < colpo.third)) {
        meglio = s; colpo = c
      }
    }
    val prima = sotto
    if (prima != null && prima.id != meglio?.id) {
      if (prima.tipo != Superficie.Tipo.SCHERMO_PC) mondo.sopra(prima.id, -1f, -1f)   // la freccia esce dal pannello
      Log.i(TAG, "mouse: esce da ${prima.id}")
    }
    if (meglio != null && meglio.id != prima?.id) {
      Log.i(TAG, "mouse: su " + if (meglio.tipo == Superficie.Tipo.SCHERMO_PC) "schermo del PC" else "pannello ${meglio.id}")
      Suoni.bip(1100f, 0.02f, 0.02f)
      mandatoU = -1f
    }
    sotto = meglio
    if (colpo != null) { u = colpo.first; vv = colpo.second; distanzaFreccia = colpo.third }
  }

  /** Dopo ogni movimento: chi c'è sotto, la posizione al PC o il passaggio sul pannello, e la freccia disegnata. */
  private fun aggiornaFreccia() {
    val testa = scene.getViewerPose()
    direzioneFreccia = Puntatore.nelCono(direzioneFreccia, v(testa.forward()))
    cercaSotto()
    val s = sotto
    if (s != null && (kotlin.math.abs(u - mandatoU) > 1e-4f || kotlin.math.abs(vv - mandatoV) > 1e-4f)) {
      mandatoU = u; mandatoV = vv
      if (s.tipo == Superficie.Tipo.SCHERMO_PC) mondo.mousePc()?.posiziona(u, vv)
      else if (premutoSu != null) mondo.tocco(s.id, u, vv, android.view.MotionEvent.ACTION_MOVE)
      else mondo.sopra(s.id, u, vv)
    }
    disegnaFreccia(testa)
  }

  /**
   * La freccia: appoggiata sul pannello che c'è sotto, o sospesa nel vuoto e girata verso di te. Sullo schermo del PC
   * non si disegna: lì c'è il cursore vero del PC, nella stessa posizione. Più lontana = più grande, così si legge.
   */
  private fun disegnaFreccia(testa: Pose) {
    val s = sotto
    if (s?.tipo == Superficie.Tipo.SCHERMO_PC) { mostra(freccia, false); return }
    val scala = distanzaFreccia.coerceIn(0.6f, 3f)
    if (s != null) {
      val verso = s.posa.q.times(Vector3(0f, 0f, 1f))
      val p = s.posa.t + s.posa.right() * ((u - 0.5f) * s.larghezza) + s.posa.up() * ((0.5f - vv) * s.altezza) - verso * 0.006f
      metti(freccia, p, s.posa.q, scala)
    } else {
      val occhio = v(testa.t)
      val p = occhio + direzioneFreccia * distanzaFreccia
      metti(freccia, Vector3(p.x, p.y, p.z),
          assi(Vector3(0f, 1f, 0f), Vector3(direzioneFreccia.x, direzioneFreccia.y, direzioneFreccia.z)), scala)
    }
    mostra(freccia, true)
  }

  private fun esegui(eventi: List<MouseIndice.Evento>) {
    val ora = System.currentTimeMillis()
    for (e in eventi) when (e) {
      is MouseIndice.Evento.Muovi -> {
        direzioneFreccia = Puntatore.ruota(direzioneFreccia, e.dx.toFloat(), e.dy.toFloat())
        cercaSotto()
      }
      is MouseIndice.Evento.Riavvolgi -> {
        storia.lastOrNull { it.first <= ora - e.ms }?.let { direzioneFreccia = it.second; cercaSotto() }
      }
      is MouseIndice.Evento.Tasto -> {
        Log.i(TAG, "mouse: tasto " + (if (e.destro) "destro" else "sinistro") + (if (e.giu) " giù" else " su") +
            " su " + (sotto?.id ?: "vuoto"))
        tasto(e.destro, e.giu)
      }
    }
    storia.addLast(ora to direzioneFreccia)
    while (storia.size > 2 && ora - storia.first().first > 600) storia.removeFirst()
  }

  // ---------------------------------------------------------------- il mouse "sul tavolo" di Meta (o uno vero)
  /**
   * Meta Surface Inputs (richiesta dell'utente, 27/11): con la mano sul tavolo il sistema crea un mouse vero ("Surface
   * Touchpad", movimenti relativi a 120 Hz già lisciati, tocco = clic). Se i suoi eventi arrivano all'app muovono la
   * **stessa freccia** del mouse virtuale, senza prenderlo dalla fondina: da una finestra all'altra e sul PC.
   * Gli eventi arrivano dal thread dell'interfaccia; si usano qui, nel ciclo dei gesti.
   */
  sealed interface Esterno {
    class Muovi(val dx: Float, val dy: Float) : Esterno
    class Tasto(val destro: Boolean, val giu: Boolean) : Esterno
    class Rotella(val quanto: Float) : Esterno
  }
  private val esterni = java.util.concurrent.ConcurrentLinkedQueue<Esterno>()
  @Volatile private var esternoDa = 0L
  private var esternoAttivo = false
  private var tastoEsterno = false

  fun mouseEsterno(e: Esterno) {
    if (esterni.size < 400) esterni.add(e)
    esternoDa = System.currentTimeMillis()
  }

  private fun usaMouseEsterno(ora: Long) {
    if (esterni.isEmpty() && !esternoAttivo) return
    if (stato == Stato.BACCHETTA) { esterni.clear(); return }
    if (!esternoAttivo && stato == Stato.NIENTE) {
      esternoAttivo = true
      puntaDoveGuardi()
      Log.i(TAG, "mouse: arriva il mouse sul tavolo di Meta")
    }
    while (true) {
      when (val e = esterni.poll() ?: break) {
        is Esterno.Muovi -> {
          direzioneFreccia = Puntatore.ruota(direzioneFreccia, e.dx * PUNTI_PER_CONTEGGIO, e.dy * PUNTI_PER_CONTEGGIO)
          cercaSotto()
        }
        is Esterno.Tasto -> { tastoEsterno = e.giu; tasto(e.destro, e.giu) }
        is Esterno.Rotella -> {
          val s = sotto ?: continue
          if (s.tipo == Superficie.Tipo.SCHERMO_PC) mondo.mousePc()?.scorri((e.quanto * 120).toInt())
          else mondo.rotella(s.id, u, vv, e.quanto)
        }
      }
    }
    if (stato == Stato.MOUSE) { esternoAttivo = false; return }     // col mouse in mano la freccia la disegna lui
    // fermo da 6 s e senza tasti giù: la freccia sparisce
    if (ora - esternoDa > 6000 && !tastoEsterno) {
      esternoAttivo = false
      sotto?.takeIf { it.tipo != Superficie.Tipo.SCHERMO_PC }?.let { mondo.sopra(it.id, -1f, -1f) }
      sotto = null
      mostra(freccia, false)
      return
    }
    aggiornaFreccia()
  }

  private fun tasto(destro: Boolean, giu: Boolean) {
    if (!giu) {
      val s = premutoSu ?: return
      if (s.tipo == Superficie.Tipo.SCHERMO_PC) mondo.mousePc()?.tasto(destro, false)
      else if (!destro) mondo.tocco(s.id, u, vv, android.view.MotionEvent.ACTION_UP)
      premutoSu = null
      return
    }
    val s = sotto
    if (s == null) { Suoni.bip(420f, 0.03f, 0.02f); return }     // clic nel vuoto
    Suoni.bip(1300f, 0.025f, 0.03f)
    if (s.tipo == Superficie.Tipo.SCHERMO_PC) {
      val pc = mondo.mousePc() ?: return
      pc.posiziona(u, vv)
      pc.tasto(destro, true)
      premutoSu = s
      return
    }
    if (destro) { mondo.avviso("Sui pannelli di Jarvis c'è solo il clic sinistro"); return }
    premutoSu = s
    mondo.tocco(s.id, u, vv, android.view.MotionEvent.ACTION_DOWN)
  }

  companion object {
    private const val TAG = "JarvisXR"
    /** Punti della freccia per ogni conteggio del mouse di Meta (≈ 0,07° ciascuno: una passata decisa ≈ 60°). */
    const val PUNTI_PER_CONTEGGIO = 2.0f
    const val SCALA_BACCHETTA = 0.82f     // un po' più piccola del modello (richiesta dell'utente, 27/11)
    const val LUNGHEZZA = 0.272f * SCALA_BACCHETTA   // dall'impugnatura alla punta (vedi strumenti/modelli.py)
    const val PASSO = 0.006f
    const val MAX_INCHIOSTRO = 220
    const val OGNI_ALONE = 3
    private const val PC = -100
  }
}
