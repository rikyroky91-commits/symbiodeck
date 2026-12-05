package it.rikyr.jarvisxr

import android.net.Uri
import com.meta.spatial.core.Color4
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.SpatialSDKExperimentalAPI
import com.meta.spatial.core.Vector3
import com.meta.spatial.runtime.AlphaMode
import com.meta.spatial.runtime.ControllerPose
import com.meta.spatial.runtime.JointType
import com.meta.spatial.runtime.Scene
import com.meta.spatial.runtime.SkeletonJoint
import com.meta.spatial.isdk.IsdkGrabState
import com.meta.spatial.isdk.IsdkGrabbable
import com.meta.spatial.toolkit.Material
import com.meta.spatial.toolkit.Mesh
import com.meta.spatial.toolkit.MeshCollision
import com.meta.spatial.toolkit.Scale
import com.meta.spatial.toolkit.Sphere
import com.meta.spatial.toolkit.Transform
import com.meta.spatial.toolkit.Visible
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.hypot

/**
 * I gesti con le mani vere del Quest (dallo scheletro delle mani), quelli di Jarvis XR nel browser più quelli "alla
 * Iron Man / Minority Report":
 * - **presa a mano piena**: chiudi la mano su un pannello (in qualsiasi punto) o **puntandolo da lontano**: il pannello
 *   segue la mano (avvicina/allontana la mano per tirarlo o spingerlo); due mani chiuse = grandezza;
 * - **palla di carta**: con tutte e due le mani chiuse sul pannello, schiaccialo (mani unite) → diventa una pallina in
 *   mano e compare il canestro; lanciala aprendo la mano mentre tiri: canestro = il pannello si chiude;
 * - **mani giunte** (come in preghiera, dita in su) → le mani tornano a comandare il PC dopo il mouse vero;
 * - **scaccia via** (mano aperta, veloce, di lato, lontano dai pannelli) → riordina; nel cinema → esci;
 * - **sfoglia** (mano aperta che passa di lato davanti al pannello davanti a te) → foto dopo/prima, o il pannello dopo;
 * - **spingi** (palmo aperto spinto avanti verso il pannello davanti) → nel cinema, schermo grande;
 * - **palmo in su, fermo** davanti a te → Jarvis ti ascolta (come tenere la sfera); chiudi la mano o girala → invia;
 * - **due mani che si chiudono** (da larghe a unite) → raccogli tutti i pannelli; **che si aprono** → riaprili;
 * - **zoom a due mani**: tieni un pannello per la maniglia e pizzica con tutte e due le mani;
 * - **lancio**: un pannello lasciato in corsa vola più in là.
 * Le punte delle dita brillano (mani olografiche). Va chiamato a ogni fotogramma ([passo]).
 */
@OptIn(SpatialSDKExperimentalAPI::class)
class Gesti(private val scene: Scene, private val a: Azioni) {
  interface Azioni {
    fun pannelli(): Map<Int, Entity>          // pannelli che si possono prendere, per id
    fun davanti(): Int?                       // il pannello dinamico davanti a te (se c'è)
    fun inCinema(): Boolean
    fun riordina()
    fun esciCinema()
    fun butta(id: Int)
    fun avviso(testo: String)
    fun parla(inizia: Boolean)
    fun raccogli()
    fun espandi()
    fun sfoglia(id: Int, verso: Int)
    fun spingi(id: Int)
    fun preghiera()                           // mani giunte
    fun soloPreghiera(): Boolean = false      // mouse del PC: dei gesti a due mani vale solo "mani giunte"
    fun appallottolabile(id: Int): Boolean = true
    fun pizzicabile(id: Int): Boolean = true  // si prende col pizzico tenuto (no: sfera e schermo del PC, dove il pizzico serve)
    fun sfera(): Entity? = null               // Jarvis: col palmo in su vola sopra la mano
    fun schermoCinema(): Int? = null          // nel cinema: lo schermo grande (si prende anche senza colpirlo col raggio)
    fun annullaParla() {}                     // Jarvis partito mentre andavi a pescare: la registrazione si butta
  }

  /** Bacchetta magica e mouse virtuale: finché hanno le mani, gli altri gesti aspettano. */
  var magia: it.rikyr.jarvisxr.magia.Strumenti? = null

  private fun vista(m: Mano): it.rikyr.jarvisxr.magia.ManoVista {
    val z = Vector3(0f)
    return it.rikyr.jarvisxr.magia.ManoVista(m.valida, m.palmo, m.normale, m.polso, m.pollice, m.indice,
        m.punte[2] ?: z, m.punte[3] ?: z, m.nocca, m.pinza, m.chiusa)
  }

  private val giunti = mutableListOf<ControllerPose>()
  private val scheletro = mutableListOf<SkeletonJoint>()

  private class Mano(val destra: Boolean) {
    val polsi = ArrayDeque<Pair<Long, Vector3>>()   // palmo negli ultimi 400 ms
    var valida = false
    var vista = 0L                                   // ultimo fotogramma con la mano
    var aperta = false
    var chiusa = false                               // pugno, con isteresi (non si apre per un fotogramma storto)
    var pugno = 0                                    // fotogrammi di fila con la mano chiusa
    var apertaDa = 0L                                // ultima volta che la mano era aperta (la presa parte chiudendola)
    var pinza = false
    var pinzaDa = 0L                                 // quando è cominciato il pizzico
    var polso = Vector3(0f)
    var palmo = Vector3(0f)
    var normale = Vector3(0f)                       // esce dal palmo
    var pollice = Vector3(0f)
    var indice = Vector3(0f)
    var nocca = Vector3(0f)                          // base dell'indice
    val punte = arrayOfNulls<Vector3>(5)
    var carica = 0f                                  // palmo in su: da 0 a 1, poi Jarvis ascolta
    var rapporto = 0f                                // punte/nocca (diagnostica del pugno)
    var rif = 1.6f                                   // rapporto della mano ben aperta (sale subito, scende piano)
    var prontaDa = 0L                                // ultima volta col palmo in su pronto (Jarvis non torna subito)
    var giuDa = 0L                                   // da quando il palmo non è più in su (mentre ascolta)
    var persaDa = 0L                                 // da quando la mano non si vede (mentre ascolta)
    var chiude = 0                                   // fotogrammi di fila che si sta chiudendo (mentre ascolta)
  }
  private val mani = arrayOf(Mano(false), Mano(true))
  private var ultimoGesto = 0L
  private var parlaCon: Mano? = null
  private var parlaRif = 1.6f                        // quanto era aperta la mano quando Jarvis ha cominciato ad ascoltare
  private var parlaDa = 0L
  /** Jarvis preso in mano: chiudi la mano col Jarvis sul palmo e lo porti dove vuoi; lo lasci aprendola. */
  private var jarvisPreso: Mano? = null
  private var jarvisPresoDa = Vector3(0f)
  private var fineParla = 0L
  private val distanzeMani = ArrayDeque<Pair<Long, Float>>()

  // pannelli presi per la maniglia (ISDK): storia delle posizioni (per la velocità al rilascio)
  private val presi = mutableMapOf<Int, ArrayDeque<Pair<Long, Vector3>>>()
  private class Volo(var v: Vector3)
  private val voli = mutableMapOf<Int, Volo>()
  private val canestro = Canestro(scene)
  private class Zoom(val id: Int, val d0: Float, val s0: Float)
  private var zoom: Zoom? = null
  private var ultimo = System.nanoTime()

  /** Un pannello è in mano o in volo (non è il momento di salvare la disposizione). */
  fun occupato() = presi.isNotEmpty() || voli.isNotEmpty() || palla != null || zoom != null || prese.isNotEmpty() ||
      casaSfera != null || jarvisPreso != null

  private fun dot(a: Vector3, b: Vector3) = a.x * b.x + a.y * b.y + a.z * b.z
  private fun croce(a: Vector3, b: Vector3) = Vector3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x)

  // ---------------------------------------------------------------- presa a mano piena, da vicino o da lontano
  /**
   * La presa parte quando chiudi la mano (era aperta da poco) e c'è un pannello: sotto il palmo (fino a 20 cm), oppure
   * lungo il raggio che va dalla spalla alla mano (presa a distanza, come le finestre del Quest ma da qualsiasi punto).
   * Da lontano il pannello resta sul raggio: muovi la mano e lo sposti; avvicinala o allontanala da te e lo tiri o lo
   * spingi (4 volte il movimento). Con tutte e due le mani chiuse sullo stesso pannello lo ingrandisci o rimpicciolisci;
   * schiacciato tra le mani unite diventa una palla di carta.
   */
  private class Presa(val id: Int, var scarto: Vector3, var lungo: Float, val braccio0: Float, val misura0: Float,
                      var ultima: Vector3, val storia: ArrayDeque<Pair<Long, Vector3>> = ArrayDeque(),
                      val pizzico: Boolean = false)
  /** Pizzico appena cominciato su una finestra: diventa presa se resta fermo [ATTESA_PIZZICO] ms. */
  private class Candidato(val id: Int, val da: Long, val punto: Vector3, val vicino: Boolean)
  private val candidati = arrayOfNulls<Candidato>(2)
  /** Finestra appena lasciata (pizzico o maniglia): se la mano si chiude a pugno subito dopo, diventa una palla. */
  private class Lasciata(val id: Int, val da: Long, val dove: Vector3, val scala: Scale)
  private val lasciate = arrayOfNulls<Lasciata>(2)
  private var lasciataIsdk: Lasciata? = null
  private val prese = mutableMapOf<Int, Presa>()          // per mano (0 sinistra, 1 destra)
  private class Scala(val id: Int, val d0: Float, val s0: Float)
  private var scala: Scala? = null

  private fun spalla(m: Mano): Vector3 {
    val t = scene.getViewerPose()
    val av = t.forward().let { Vector3(it.x, 0f, it.z) }.let { if (it.length() < 1e-3f) Vector3(0f, 0f, -1f) else it.normalize() }
    // destra del corpo: quella dell'SDK (sguardo su +Z → destra +X). Prima era (−z, x), cioè la sinistra, e il raggio
    // della presa da lontano partiva dalla spalla sbagliata
    val dx = Vector3(av.z, 0f, -av.x)
    return t.t + Vector3(0f, -0.18f, 0f) + dx * (if (m.destra) 0.17f else -0.17f)
  }

  private fun dimensioni(e: Entity): Vector3? {
    val d = e.tryGetComponent<com.meta.spatial.isdk.IsdkPanelDimensions>()?.dimensions ?: return null
    val sc = e.scala().x
    return Vector3(d.x * sc, d.y * sc, 0f)
  }

  /** Il pannello sotto il palmo: dentro il suo rettangolo (con un margine) e a meno di [profondita] (20 cm). */
  private fun pannelloSotto(p: Vector3, profondita: Float = 0.2f): Pair<Int, Entity>? {
    var meglio: Pair<Int, Entity>? = null
    var vicino = Float.MAX_VALUE
    for ((id, e) in a.pannelli()) {
      if (!e.visibile()) continue
      val posa = e.posa()
      val dim = dimensioni(e) ?: continue
      val l = posa.q.inverse().times(p - posa.t)
      if (abs(l.x) <= dim.x / 2 + 0.07f && abs(l.y) <= dim.y / 2 + 0.07f && abs(l.z) < profondita && abs(l.z) < vicino) {
        vicino = abs(l.z)
        meglio = id to e
      }
    }
    return meglio
  }

  /** Il pannello puntato dalla mano (raggio spalla → [o], il palmo o il pizzico) e quanto è lontano lungo il raggio. */
  private fun pannelloPuntato(m: Mano, o: Vector3 = m.palmo): Triple<Int, Entity, Pair<Vector3, Float>>? {
    val dir = (o - spalla(m)).let { if (it.length() < 1e-3f) return null else it.normalize() }
    var meglio: Triple<Int, Entity, Pair<Vector3, Float>>? = null
    for ((id, e) in a.pannelli()) {
      if (!e.visibile()) continue
      val posa = e.posa()
      val dim = dimensioni(e) ?: continue
      val n = posa.q.times(Vector3(0f, 0f, 1f))
      val den = dot(dir, n)
      if (abs(den) < 0.05f) continue
      val t = dot(posa.t - o, n) / den
      if (t < 0.05f || t > 6f) continue
      val colpo = o + dir * t
      val l = posa.q.inverse().times(colpo - posa.t)
      if (abs(l.x) <= dim.x / 2 + 0.04f && abs(l.y) <= dim.y / 2 + 0.04f && (meglio == null || t < meglio.third.second)) {
        meglio = Triple(id, e, colpo to t)
      }
    }
    return meglio
  }

  /** Dove il raggio del palmo incontra il piano del pannello (per prenderlo da lontano senza salti), o null. */
  private fun lungoRaggio(m: Mano, e: Entity): Pair<Vector3, Float>? {
    val dir = (m.palmo - spalla(m)).let { if (it.length() < 1e-3f) return null else it.normalize() }
    val posa = e.posa()
    val n = posa.q.times(Vector3(0f, 0f, 1f))
    val den = dot(dir, n)
    if (abs(den) < 0.05f) return null
    val t = dot(posa.t - m.palmo, n) / den
    return if (t < 0.05f || t > 6f) null else (m.palmo + dir * t) to t
  }

  /**
   * Presa col pizzico, da qualsiasi punto della finestra (vicino col dito o da lontano col raggio): pizzica e tieni
   * fermo [ATTESA_PIZZICO] ms (bip), poi muovi la mano. Un pizzico breve resta un tocco e un pizzico che si sposta
   * subito resta uno scorrimento dentro la finestra. Con le due mani sulla stessa finestra: grandezza.
   */
  private fun presaPizzico(i: Int, m: Mano, adesso: Long, alzata: Boolean): Presa? {
    if (!m.valida || !m.pinza || parlaCon != null || palla != null || adesso - fineParla < 800) { candidati[i] = null; return null }
    val pp = (m.pollice + m.indice) * 0.5f
    var c = candidati[i]
    if (c == null) {
      if (adesso - m.pinzaDa > 120) return null          // solo un pizzico appena cominciato
      val vicino = pannelloSotto(pp, 0.08f)?.takeIf { a.pizzicabile(it.first) }
      val lontano = if (vicino == null && alzata) pannelloPuntato(m, pp)?.takeIf { a.pizzicabile(it.first) } else null
      val id = vicino?.first ?: lontano?.first ?: return null
      c = Candidato(id, adesso, pp, vicino != null)
      candidati[i] = c
      m.pinzaDa = 0L                                       // un candidato per pizzico
    }
    val e = a.pannelli()[c.id] ?: run { candidati[i] = null; return null }
    if ((pp - c.punto).length() > 0.03f) { candidati[i] = null; return null }   // si muove subito: scorre dentro
    // la seconda mano sulla stessa finestra non aspetta: è per la grandezza
    val secondaMano = prese.values.any { it.id == c.id }
    if (!secondaMano && adesso - c.da < ATTESA_PIZZICO) return null
    candidati[i] = null
    if (c.id in voli || preso(e)) return null
    val raggio = if (c.vicino) null else lungoRaggio(m, e)
    return if (raggio == null) Presa(c.id, e.posa().t - m.palmo, 0f, 0f, 0f, e.posa().t, pizzico = true)
    else Presa(c.id, e.posa().t - raggio.first, raggio.second, (m.palmo - spalla(m)).length(), 0f, e.posa().t, pizzico = true)
  }

  private fun presaManoPiena() {
    val adesso = System.currentTimeMillis()
    val testa = scene.getViewerPose().t
    for ((i, m) in mani.withIndex()) {
      val presa = prese[i]
      if (presa == null && jarvisPreso === m) continue
      if (presa == null) {
        // finestra appena lasciata dal pizzico o dalla maniglia e mano che si chiude a pugno: palla di carta
        val l = lasciate[i]?.takeIf { adesso - it.da < 450 } ?: lasciataIsdk?.takeIf { adesso - it.da < 450 &&
            (m.palmo - it.dove).length() < 0.6f }
        if (l != null && m.valida && m.chiusa && palla == null && a.appallottolabile(l.id)) {
          val e = a.pannelli()[l.id]
          if (e != null && e.visibile()) {
            voli.remove(l.id)
            lasciate[i] = null; lasciataIsdk = null
            android.util.Log.i("JarvisXR", "palla da lasciata: mano ${i} chiusa ${mani[i].chiusa} rapporto ${mani[i].rapporto} pinza ${mani[i].pinza}"); appallottola(l.id, e, setOf(i), l.scala)
            continue
          }
        }
        val alzataP = m.palmo.y > testa.y - 0.42f && (m.palmo - spalla(m)).length() > 0.25f && !a.soloPreghiera()
        val nuova = presaPizzico(i, m, adesso, alzataP)
        if (nuova != null) {
          prese[i] = nuova
          Tocchi.blocca()
          android.util.Log.i("JarvisXR", "gesto: presa col pizzico" + if (nuova.lungo > 0f) " (da lontano, %.1f m)".format(nuova.lungo) else "")
          Suoni.bip(620f, 0.05f, 0.04f)
          continue
        }
        // si prende chiudendo la mano (non passando con un pugno già chiuso sopra un pannello)
        if (!m.valida || !m.chiusa || m.pugno < 2 || adesso - m.apertaDa > 600 || parlaCon != null || palla != null ||
            adesso - fineParla < 800) continue
        val vicino = pannelloSotto(m.palmo)
        // da lontano solo col braccio alzato verso il pannello: la mano sul mouse o appoggiata sul tavolo non prende niente
        val alzata = m.palmo.y > testa.y - 0.42f && (m.palmo - spalla(m)).length() > 0.25f && !a.soloPreghiera()
        val nuovaP = (if (vicino != null) {
          val (id, e) = vicino
          if (id in voli || preso(e)) null else Presa(id, e.posa().t - m.palmo, 0f, 0f, 0f, e.posa().t)
        } else if (!alzata) null else pannelloPuntato(m)?.let { (id, e, colpo) ->
          if (id in voli || preso(e)) null
          else Presa(id, e.posa().t - colpo.first, colpo.second, (m.palmo - spalla(m)).length(), 0f, e.posa().t)
        })
        // nel cinema lo schermo grande si prende col braccio alzato anche se il raggio non lo colpisce: curvo, il piano
        // usato per il raggio non passa dalla sua superficie e né la presa né lo zoom a due mani lo trovavano
        // (2026-11-26). Vale anche col mouse del PC: lì le mani sono sul tavolo, il braccio alzato è voluto
        ?: if (m.palmo.y > testa.y - 0.42f && (m.palmo - spalla(m)).length() > 0.25f) a.schermoCinema()?.let { id ->
          val e = a.pannelli()[id]?.takeIf { it.visibile() && id !in voli && !preso(it) } ?: return@let null
          val dir = (m.palmo - spalla(m)).normalize()
          val lungo = (e.posa().t - m.palmo).length()
          Presa(id, e.posa().t - (m.palmo + dir * lungo), lungo, (m.palmo - spalla(m)).length(), 0f, e.posa().t)
        } else null
        if (nuovaP == null) continue
        prese[i] = nuovaP
        m.apertaDa = 0L
        android.util.Log.i("JarvisXR", "gesto: presa a mano piena" + if (nuovaP.lungo > 0f) " (da lontano, %.1f m)".format(nuovaP.lungo) else "")
        Suoni.bip(500f, 0.05f, 0.04f)
        continue
      }
      val e = a.pannelli()[presa.id]
      if (presa.pizzico) Tocchi.blocca()         // il rilascio del pizzico non deve premere il pulsante sotto le dita
      // tieni la finestra col pizzico e chiudi la mano a pugno: palla di carta in quella mano
      if (e != null && presa.pizzico && m.valida && m.chiusa && palla == null && a.appallottolabile(presa.id) &&
          prese.values.count { it.id == presa.id } == 1) {
        android.util.Log.i("JarvisXR", "palla da pizzico: mano ${i} chiusa ${mani[i].chiusa} rapporto ${mani[i].rapporto} pinza ${mani[i].pinza}"); appallottola(presa.id, e, setOf(i), e.tryGetComponent<Scale>() ?: Scale(Vector3(1f)))
        continue
      }
      if (e == null || !m.valida || (if (presa.pizzico) !m.pinza else !m.chiusa) || palla?.id == presa.id) {
        // lasciato: si gira verso di te; se la mano correva, vola
        prese.remove(i)
        // se l'altra mano lo tiene ancora, scala resta: quella mano riparte da dov'è il pannello (vedi sotto)
        if (scala?.id == presa.id && prese.values.none { it.id == presa.id }) scala = null
        ultimoGesto = adesso       // la mano che lascia un pannello non deve far partire altri gesti
        m.polsi.clear()
        if (e != null && presa.pizzico) lasciate[i] = Lasciata(presa.id, adesso, e.posa().t, e.tryGetComponent<Scale>() ?: Scale(Vector3(1f)))
        if (e != null && palla?.id != presa.id) {
          val v = velocita(presa.storia)
          if (v.length() > 1.1f && prese.values.none { it.id == presa.id }) voli[presa.id] = Volo(v * 1.6f)
          else Disposizione.posa(e, Disposizione.versoTesta(scene, e.posa().t))
          Suoni.lasciato()
        }
        continue
      }
      // due mani sullo stesso pannello: grandezza; schiacciato tra le mani: palla di carta
      val altra = prese.entries.firstOrNull { it.key != i && it.value.id == presa.id }
      if (altra != null) {
        if (i != 1) continue                      // la coppia la gestisce la mano destra
        val d = (m.palmo - mani[altra.key].palmo).length()
        val sc = scala?.takeIf { it.id == presa.id } ?: Scala(presa.id, maxOf(d, 0.05f), e.scala().x).also { scala = it }
        if (d < 0.11f && sc.d0 > 0.22f && !presa.pizzico && !altra.value.pizzico && a.appallottolabile(presa.id)) {
          android.util.Log.i("JarvisXR", "palla da due mani: mano ${i} chiusa ${mani[i].chiusa} rapporto ${mani[i].rapporto} pinza ${mani[i].pinza}"); appallottola(presa.id, e, setOf(0, 1), Scale(Vector3(sc.s0)))
          continue
        }
        e.setComponent(Scale(Vector3((sc.s0 * d / sc.d0).coerceIn(0.3f, 4f))))
        if (presa.lungo == 0f) {
          val centro = (m.palmo + mani[altra.key].palmo) * 0.5f
          Disposizione.posa(e, Pose(centro, Quaternion.lookRotationAroundY(centro - testa)))
        }
        presa.ultima = e.posa().t
        altra.value.ultima = e.posa().t
        continue
      }
      if (scala?.id == presa.id) {
        // l'altra mano ha lasciato: questa continua da dove è adesso il pannello, senza salti
        scala = null
        presa.lungo = 0f
        presa.scarto = e.posa().t - m.palmo
        presa.ultima = e.posa().t
      }
      val pos = if (presa.lungo == 0f) m.palmo + presa.scarto
      else {
        // sul raggio, alla distanza presa, più (avvicina / allontana la mano) × 4
        val dir = (m.palmo - spalla(m)).normalize()
        val braccio = (m.palmo - spalla(m)).length()
        val t = (presa.lungo + (braccio - presa.braccio0) * 4f).coerceIn(0.1f, 5f)
        m.palmo + dir * t + presa.scarto
      }
      // un po' di morbidezza: il tremolio della mano non fa ballare il pannello
      val liscia = presa.ultima + (pos - presa.ultima) * 0.55f
      presa.ultima = liscia
      presa.storia.addLast(adesso to liscia)
      while (presa.storia.size > 2 && adesso - presa.storia.first().first > 100) presa.storia.removeFirst()
      Disposizione.posa(e, Pose(liscia, Quaternion.lookRotationAroundY(liscia - testa)))
    }
  }

  private fun preso(e: Entity) = e.tryGetComponent<IsdkGrabbable>()?.grabState == IsdkGrabState.Grabbed

  fun passo() {
    val ora = System.nanoTime()
    val dt = ((ora - ultimo) / 1e9f).coerceIn(0f, 0.05f)
    ultimo = ora
    val lette = leggiMani()
    mostraMani(lette)
    if (lette) {
      val s = magia
      if (s != null && prese.isEmpty() && palla == null && jarvisPreso == null) s.passo(vista(mani[0]), vista(mani[1]))
      gestoParla(dt)
      if (s?.impegnate == true) {
        candidati.fill(null); lasciate.fill(null); distanzeMani.clear()
        mani.forEach { it.polsi.clear() }
        ultimoGesto = System.currentTimeMillis()      // niente altri gesti nell'istante in cui rimetti via
      } else {
        presaManoPiena()
        val giunte = gestoPreghiera()
        if (parlaCon == null && prese.isEmpty() && palla == null && !giunte) {
          if (!a.soloPreghiera()) gestoDueMani()
          gestoUnaMano()
        }
      }
    }
    seguiPresi()
    aggiornaPalla(dt)
    aggiornaVoli(dt)
    runCatching { muoviSfera(dt) }
  }

  // ---------------------------------------------------------------- Jarvis sopra il palmo
  /**
   * Palmo in su: Jarvis (la sfera) parte dal suo posto e vola sopra la mano mentre il gesto si carica, poi resta sopra
   * il palmo e lo segue mentre ti ascolta; quando chiudi la mano (manda) o la giri torna al suo posto. Se ti fermi a
   * metà torna indietro. Più piccola sulla mano (circa 13 cm).
   */
  private class Casa(val posa: Pose, val scala: Vector3)
  private var casaSfera: Casa? = null
  private var sulPalmoDetto = false

  private fun muoviSfera(dt: Float) {
    val s = a.sfera() ?: run { jarvisPreso = null; return }
    if (prese.values.any { a.pannelli()[it.id] === s } || preso(s)) { casaSfera = null; jarvisPreso = null; return }   // la stai spostando tu
    val testa = scene.getViewerPose().t
    jarvisPreso?.let { m ->
      val adesso = System.currentTimeMillis()
      val casa = casaSfera ?: Casa(s.posa(), s.scala()).also { casaSfera = it }
      // si lascia aprendo la mano (o se la mano sparisce per più di 300 ms)
      val aperta = m.valida && m.rapporto > parlaRif * 0.88f
      val persa = !m.valida && adesso - m.vista > 300
      if (!aperta && !persa) {
        if (m.valida) {
          val sopra = m.palmo + Vector3(0f, 0.1f, 0f)
          val prima = s.posa().t
          val pos = prima + (sopra - prima) * 0.4f
          Disposizione.posa(s, Pose(pos, Quaternion.lookRotationAroundY(pos - testa)))
          // mentre lo porti torna piano alla sua grandezza: vedi quanto ingombra dove lo metti
          s.setComponent(Scale(Vector3(s.scala().x + (casa.scala.x - s.scala().x) * 0.08f)))
        }
        return
      }
      jarvisPreso = null
      val qui = s.posa().t
      if ((qui - jarvisPresoDa).length() > 0.12f) {
        // spostato: resta qui, sempre (il suo nuovo posto, salvato con la disposizione)
        casaSfera = Casa(Pose(qui, Quaternion.lookRotationAroundY(qui - testa)), casa.scala)
        android.util.Log.i("JarvisXR", "gesto: Jarvis lasciato dove l'hai messo")
      }
    }
    val m = parlaCon ?: mani.filter { it.valida }.maxByOrNull { it.carica }?.takeIf { it.carica > 0.03f }
    if (m != null) {
      val casa = casaSfera ?: Casa(s.posa(), s.scala()).also { casaSfera = it }
      val sopra = m.palmo + Vector3(0f, 0.13f, 0f)
      val pos = if (parlaCon === m) {
        val prima = s.posa().t
        prima + (sopra - prima) * 0.35f                    // segue la mano, morbida
      } else {
        val k = m.carica.let { it * it * (3f - 2f * it) }  // parte piano e arriva piano
        casa.posa.t + (sopra - casa.posa.t) * k
      }
      val k = if (parlaCon === m) 1f else m.carica
      if (!sulPalmoDetto && (pos - sopra).length() < 0.03f) {
        sulPalmoDetto = true
        android.util.Log.i("JarvisXR", "gesto: Jarvis sopra il palmo")
      }
      Disposizione.posa(s, Pose(pos, Quaternion.lookRotationAroundY(pos - testa)))
      s.setComponent(Scale(Vector3(casa.scala.x + (0.4f - casa.scala.x) * k)))
      return
    }
    val casa = casaSfera ?: return
    // torna al suo posto
    val prima = s.posa().t
    val f = (dt * 9f).coerceIn(0.05f, 1f)
    val pos = prima + (casa.posa.t - prima) * f
    val sc = s.scala().x + (casa.scala.x - s.scala().x) * f
    if ((pos - casa.posa.t).length() < 0.01f) {
      Disposizione.posa(s, casa.posa)
      s.setComponent(Scale(casa.scala))
      casaSfera = null
      if (sulPalmoDetto) android.util.Log.i("JarvisXR", "gesto: Jarvis tornato al suo posto")
      sulPalmoDetto = false
    } else {
      Disposizione.posa(s, Pose(pos, Quaternion.lookRotationAroundY(pos - testa)))
      s.setComponent(Scale(Vector3(sc)))
    }
  }

  // ---------------------------------------------------------------- mani
  private fun pos(t: JointType): Vector3? {
    val g = giunti.getOrNull(t.index) ?: return null
    return if (g.flags and ControllerPose.ValidBits != 0) g.pose.t else null
  }

  private val giuntiMano = listOf(
      listOf(JointType.LEFT_HAND_WRIST, JointType.LEFT_HAND_PALM, JointType.LEFT_HAND_THUMB_TIP, JointType.LEFT_HAND_INDEX_TIP,
          JointType.LEFT_HAND_MIDDLE_TIP, JointType.LEFT_HAND_RING_TIP, JointType.LEFT_HAND_LITTLE_TIP,
          JointType.LEFT_HAND_INDEX_PROXIMAL, JointType.LEFT_HAND_LITTLE_PROXIMAL),
      listOf(JointType.RIGHT_HAND_WRIST, JointType.RIGHT_HAND_PALM, JointType.RIGHT_HAND_THUMB_TIP, JointType.RIGHT_HAND_INDEX_TIP,
          JointType.RIGHT_HAND_MIDDLE_TIP, JointType.RIGHT_HAND_RING_TIP, JointType.RIGHT_HAND_LITTLE_TIP,
          JointType.RIGHT_HAND_INDEX_PROXIMAL, JointType.RIGHT_HAND_LITTLE_PROXIMAL),
  )

  /**
   * Lo scheletro delle mani può non esserci (visore che non lo dà, permesso negato): al primo errore si spegne per
   * tutta la sessione. Riprovarlo a ogni fotogramma costa una traccia dello stack nativa ogni volta, e il Quest scarta
   * i fotogrammi: schermo nero (successo il 2026-11-25 con JointSet.FULL_BODY).
   */
  private var maniSpente = false
  private var vuote = 0

  /** Mani finte per le prove (ProvaGesti): (mano 0 = sinistra, 1 = destra) -> i 9 giunti di giuntiMano, o null. */
  var finte: ((Int) -> List<Vector3>?)? = null

  // diagnostica ogni 10 s: per quanti fotogrammi le mani c'erano (finisce nel registro anche nelle sessioni vere)
  private var conteggio = 0
  private val viste = IntArray(2)
  private val chiuse = IntArray(2)
  private val rapportoMin = floatArrayOf(9f, 9f)
  private var ultimoConto = System.currentTimeMillis()

  private fun conta() {
    conteggio++
    for (i in 0..1) {
      if (mani[i].valida) { viste[i]++; rapportoMin[i] = minOf(rapportoMin[i], mani[i].rapporto) }
      if (mani[i].chiusa) chiuse[i]++
    }
    val ora = System.currentTimeMillis()
    if (ora - ultimoConto > 10_000) {
      android.util.Log.i("JarvisXR", "mani: sinistra ${viste[0]}/$conteggio (chiusa ${chiuse[0]}, min %.2f), ".format(rapportoMin[0]) +
          "destra ${viste[1]}/$conteggio (chiusa ${chiuse[1]}, min %.2f) fotogrammi".format(rapportoMin[1]))
      conteggio = 0; viste.fill(0); chiuse.fill(0); rapportoMin.fill(9f); ultimoConto = ora
    }
  }

  private fun leggiMani(): Boolean {
    val f = finte
    if (f != null) {
      val adesso = System.currentTimeMillis()
      for (i in 0..1) usaGiunti(mani[i], f(i), adesso)
      conta()
      return true
    }
    if (maniSpente) return false
    val ok = try {
      scene.updateBodyTrackingBuffersAtTime(giunti, scheletro)
    } catch (e: Throwable) {
      maniSpente = true
      android.util.Log.w("JarvisXR", "mani: scheletro non disponibile, gesti spenti (${e.message})")
      runCatching { scene.releaseBodyTrackingBuffers() }
      false
    }
    if (!ok) {
      mani.forEach { it.valida = false }
      return false
    }
    if (vuote < 3) { vuote++; android.util.Log.i("JarvisXR", "mani: scheletro con ${giunti.size} giunti") }
    val adesso = System.currentTimeMillis()
    for ((i, t) in giuntiMano.withIndex()) {
      val p = t.map { pos(it) }
      usaGiunti(mani[i], if (p.any { it == null }) null else p.map { it!! }, adesso)
    }
    conta()
    return true
  }

  private fun usaGiunti(m: Mano, p: List<Vector3>?, adesso: Long) {
    run {
      if (p == null) {
        // un fotogramma perso (capita spesso con le mani in movimento) non apre la presa: la mano resta com'era per
        // 200 ms; dopo, è sparita davvero
        if (m.valida && adesso - m.vista < 200) return
        m.valida = false; m.polsi.clear(); m.pugno = 0; m.chiusa = false; m.carica = 0f; return
      }
      val polso = p[0]
      m.valida = true
      m.vista = adesso
      m.polso = polso
      m.palmo = p[1]
      m.pollice = p[2]
      m.indice = p[3]
      m.nocca = p[7]
      for (k in 0 until 5) m.punte[k] = p[2 + k]
      val dita = (3..6).map { (p[it] - polso).length() }
      m.aperta = dita.average() > 0.14
      // pugno: medio, anulare e mignolo piegati verso il palmo (o vicini al polso); si riapre solo con le dita ben
      // distese, così la presa non cade a metà spostamento
      val alPalmo = (4..6).map { (p[it] - p[1]).length() }.average().toFloat()
      val alPolso = dita.drop(1).all { it < 0.095f }
      // in proporzione alla mano: punte → polso diviso nocca dell'indice → polso (aperta ~1,9, pugno ~0,9), così vale
      // per mani grandi e piccole (con le soglie in centimetri la destra non risultava mai chiusa, 2026-11-26)
      val nocca = (p[7] - polso).length().coerceAtLeast(0.03f)
      val rapporto = (dita.drop(1).average() / nocca).toFloat()
      val rapportoIndice = dita[0] / nocca
      // per chiuderla serve anche l'indice piegato: chi pizzica con le altre dita raccolte non deve prendere pannelli
      val indicePiegato = (p[3] - p[1]).length() < 0.075f || rapportoIndice < 1.25f
      // riferimento della mano aperta di questa persona (registro del 2026-11-26: aperta 1,6-1,7; pugni veri a 0,8-0,9
      // non riconosciuti perché l'indice non risultava piegato, e col palmo in su le dita coperte arrivano solo a 1,1)
      m.rif = if (rapporto > m.rif) minOf(rapporto, 2.2f) else maxOf(1.3f, m.rif - 0.0004f)
      val chiusaInProporzione = rapporto < 0.62f * m.rif && rapportoIndice < 0.8f * m.rif
      m.chiusa = if (m.chiusa) !(alPalmo > 0.08f && !alPolso && rapporto > 1.5f)
          else ((alPalmo < 0.062f || alPolso || rapporto < 1.25f) && indicePiegato) || chiusaInProporzione
      m.rapporto = rapporto
      m.pugno = if (m.chiusa) m.pugno + 1 else 0
      if (!m.chiusa) m.apertaDa = adesso
      // pizzico con isteresi: si chiude sotto 2,8 cm, si riapre sopra 4,5 cm (una finestra presa non cade a metà)
      val pinzaPrima = m.pinza
      val dp = (m.pollice - m.indice).length()
      m.pinza = if (m.pinza) dp < 0.045f else dp < 0.028f
      if (m.pinza && !pinzaPrima) m.pinzaDa = adesso
      // normale del palmo: polso→indice × polso→mignolo, girata per la destra. Il verso di prima usciva dal dorso
      // (con le mani vere Jarvis si attivava col dorso in su, 2026-11-26)
      val n = croce(p[7] - polso, p[8] - polso)
      m.normale = if (n.length() > 1e-5f) (if (m.destra) -n else n).normalize() else Vector3(0f)
      m.polsi.addLast(adesso to m.palmo)
      while (m.polsi.size > 2 && adesso - m.polsi.first().first > 400) m.polsi.removeFirst()
    }
  }

  // ---------------------------------------------------------------- mani olografiche (punte che brillano)
  private val luci = mutableListOf<Entity>()
  private val nuclei = arrayOfNulls<Entity>(2)

  private fun sfera(raggio: Float, colore: Color4) = Entity.create(listOf(
      Mesh(Uri.parse("mesh://sphere"), hittable = MeshCollision.NoCollision),
      Sphere(raggio),
      Material().apply { baseColor = colore; unlit = true; alphaMode = AlphaMode.TRANSLUCENT.mode },
      Transform(Pose()),
      Visible(false),
  ))

  private fun mostraMani(lette: Boolean) {
    if (luci.isEmpty()) {
      repeat(10) { luci += sfera(0.0065f, Color4(0.35f, 0.9f, 1f, 0.85f)) }
      for (i in 0..1) nuclei[i] = sfera(0.035f, Color4(1f, 0.7f, 0.25f, 0.55f))
    }
    for ((i, m) in mani.withIndex()) {
      val ok = lette && m.valida
      // le punte diventano ambra mentre la mano tiene un pannello
      val tiene = prese.containsKey(i)
      for (k in 0 until 5) {
        val e = luci[i * 5 + k]
        val p = m.punte[k]
        if (ok && p != null) {
          e.setComponent(Transform(Pose(p)))
          e.setComponent(Scale(Vector3(if (tiene) 1.6f else 1f)))
          e.setComponent(Visible(true))
        } else e.setComponent(Visible(false))
      }
      // il nucleo nel palmo cresce mentre Jarvis si prepara ad ascoltarti, poi pulsa mentre ascolta
      val n = nuclei[i] ?: continue
      val ascolta = parlaCon === m
      if (ok && (m.carica > 0.05f || ascolta) && a.sfera() == null) {
        val s = if (ascolta) 1f + 0.15f * kotlin.math.sin(System.currentTimeMillis() / 120.0).toFloat() else m.carica
        n.setComponent(Transform(Pose(m.palmo + m.normale * 0.05f)))
        n.setComponent(Scale(Vector3(s)))
        n.setComponent(Visible(true))
      } else n.setComponent(Visible(false))
    }
  }

  // ---------------------------------------------------------------- mani giunte
  private var giunteDa = 0L
  private var ultimeGiunte = 0L

  /** Palmi uniti davanti al petto con le dita in su, per mezzo secondo. Vero mentre le mani sono giunte. */
  private fun gestoPreghiera(): Boolean {
    val adesso = System.currentTimeMillis()
    val s = mani[0]
    val d = mani[1]
    if (!s.valida || !d.valida) { giunteDa = 0L; return false }
    val testa = scene.getViewerPose().t
    val medioSu = { m: Mano -> (m.punte[2]?.let { it.y - m.polso.y } ?: 0f) > 0.07f }
    val centro = (s.palmo + d.palmo) * 0.5f
    val giunte = (s.palmo - d.palmo).length() < 0.11f && medioSu(s) && medioSu(d) && !s.chiusa && !d.chiusa &&
        centro.y < testa.y + 0.05f && centro.y > testa.y - 0.75f && hypot(centro.x - testa.x, centro.z - testa.z) < 0.65f
    if (!giunte) { giunteDa = 0L; return false }
    if (giunteDa == 0L) giunteDa = adesso
    else if (adesso - giunteDa > 450 && adesso - ultimeGiunte > 2500) {
      ultimeGiunte = adesso
      ultimoGesto = adesso
      distanzeMani.clear()
      android.util.Log.i("JarvisXR", "gesto: mani giunte")
      a.preghiera()
    }
    return true
  }

  // ---------------------------------------------------------------- palmo in su = parla con Jarvis
  private fun gestoParla(dt: Float) {
    val adesso = System.currentTimeMillis()
    val testa = scene.getViewerPose()
    val avanti = testa.forward().let { Vector3(it.x, 0f, it.z).normalize() }
    // la destra va verso il palmo sinistro (pesca): Jarvis non parte, e se era appena partito si annulla
    val vicine = magia?.maniVicine == true
    if (vicine) {
      mani.forEach { it.carica = 0f }
      if (parlaCon != null && adesso - parlaDa < 4000) {
        parlaCon = null
        fineParla = adesso
        android.util.Log.i("JarvisXR", "gesto: ascolto annullato (pesca)")
        a.annullaParla()
        return
      }
    }
    parlaCon?.let { m ->
      // finisce (manda): mano che si chiude, palmo girato giù per più di 350 ms, mano persa per più di 300 ms, o 30 s.
      // Prima bastava un fotogramma col palmo un po' storto e Jarvis tornava indietro (sfarfallava, 2026-11-26), e il
      // pugno col palmo in su non arrivava mai alla soglia (dita coperte): ora conta quanto si chiude rispetto a com'era
      // aperta all'inizio
      m.chiude = if (m.valida && m.rapporto < parlaRif * 0.78f) m.chiude + 1 else 0
      if (m.valida) m.persaDa = 0L else if (m.persaDa == 0L) m.persaDa = adesso
      if (!m.valida || m.normale.y >= 0.35f) m.giuDa = 0L else if (m.giuDa == 0L) m.giuDa = adesso
      val chiusa = m.chiude >= 3 || m.pugno >= 4
      val girata = m.giuDa != 0L && adesso - m.giuDa > 350
      val persa = m.persaDa != 0L && adesso - m.persaDa > 300
      if (chiusa || girata || persa || adesso - parlaDa > 30_000) {
        parlaCon = null
        fineParla = adesso
        m.carica = 0f
        m.chiude = 0
        android.util.Log.i("JarvisXR", "gesto: fine ascolto (" + when {
          chiusa -> "mano chiusa"; girata -> "palmo girato"; persa -> "mano persa"; else -> "30 s" } + ")")
        a.parla(false)
        // chiusa col Jarvis sul palmo: l'hai preso, ora lo porti dove vuoi (aprendo la mano lo lasci lì)
        if (chiusa && a.sfera() != null) {
          jarvisPreso = m
          jarvisPresoDa = a.sfera()!!.posa().t
          android.util.Log.i("JarvisXR", "gesto: Jarvis preso in mano")
        }
      }
      return
    }
    for (m in mani) {
      if (vicine || m === jarvisPreso || (m.destra && magia?.impegnate == true)) { m.carica = 0f; continue }
      val rel = m.palmo - testa.t
      // isteresi: per cominciare il palmo dev'essere ben in su e fermo, mentre si carica basta un po' meno
      val carica = m.carica > 0f
      val fermo = m.polsi.size >= 3 && (m.polsi.last().second - m.polsi.first().second).length() < (if (carica) 0.1f else 0.07f)
      val pronta = m.valida && (m.aperta || carica) && m.normale.y > (if (carica) 0.55f else 0.75f) && rel.y in -0.5f..0.1f &&
          hypot(rel.x, rel.z) in 0.2f..0.75f && dot(rel, avanti) > 0.15f && fermo && presi.isEmpty() &&
          prese.isEmpty() && palla == null && jarvisPreso == null && adesso - fineParla > 1200
      if (pronta) m.prontaDa = adesso
      // un attimo storto non lo rimanda indietro: la carica resta per 350 ms, poi cala piano
      m.carica = when {
        pronta -> m.carica + dt / 0.6f
        adesso - m.prontaDa < 350 -> m.carica
        else -> maxOf(0f, m.carica - dt * 2f)
      }
      if (m.carica >= 1f) {
        m.carica = 1f
        parlaCon = m
        parlaRif = maxOf(m.rapporto, m.rif * 0.9f)
        parlaDa = adesso
        m.chiude = 0; m.giuDa = 0L; m.persaDa = 0L
        mani.forEach { if (it !== m) it.carica = 0f }
        android.util.Log.i("JarvisXR", "gesto: palmo in su, Jarvis ascolta")
        a.parla(true)
        return
      }
    }
  }

  // ---------------------------------------------------------------- due mani: raccogli / riapri
  private fun gestoDueMani() {
    val adesso = System.currentTimeMillis()
    val s = mani[0]
    val d = mani[1]
    if (!s.valida || !d.valida || !s.aperta || !d.aperta || presi.isNotEmpty()) { distanzeMani.clear(); return }
    val testa = scene.getViewerPose().t
    if (s.palmo.y < testa.y - 0.65f || d.palmo.y < testa.y - 0.65f) { distanzeMani.clear(); return }
    val dist = (s.palmo - d.palmo).length()
    distanzeMani.addLast(adesso to dist)
    while (distanzeMani.size > 2 && adesso - distanzeMani.first().first > 700) distanzeMani.removeFirst()
    if (adesso - ultimoGesto < 1500) return
    val massima = distanzeMani.maxOf { it.second }
    val minima = distanzeMani.minOf { it.second }
    if (dist < 0.18f && massima > 0.55f) { ultimoGesto = adesso; distanzeMani.clear(); android.util.Log.i("JarvisXR", "gesto: raccogli"); a.raccogli() }
    else if (dist > 0.65f && minima < 0.2f) { ultimoGesto = adesso; distanzeMani.clear(); android.util.Log.i("JarvisXR", "gesto: espandi"); a.espandi() }
  }

  // ---------------------------------------------------------------- una mano: scaccia, sfoglia, spingi
  private fun vicino(p: Vector3, e: Entity?, raggio: Float) =
      e != null && e.visibile() && (e.posa().t - p).length() < raggio

  private fun gestoUnaMano() {
    val adesso = System.currentTimeMillis()
    if (adesso - ultimoGesto < 1000 || presi.isNotEmpty()) return
    val testa = scene.getViewerPose()
    val avanti = testa.forward().let { Vector3(it.x, 0f, it.z).normalize() }
    val destra = Vector3(-avanti.z, 0f, avanti.x)
    val pannelli = a.pannelli()
    val idDavanti = a.davanti()
    val davanti = idDavanti?.let { pannelli[it] }
    for (m in mani) {
      if (!m.valida || !m.aperta || m.polsi.size < 4) continue
      // i movimenti veloci si misurano sugli ultimi ~0,28 s (come in xr.js): su una finestra più lunga la velocità
      // di un gesto breve si diluisce e non scatta
      val (t1, p1) = m.polsi.last()
      val (t0, p0) = m.polsi.firstOrNull { t1 - it.first <= 280 } ?: m.polsi.first()
      val dt = (t1 - t0) / 1000f
      if (dt < 0.12f) continue
      val d = p1 - p0
      val laterale = dot(d, destra)
      val frontale = dot(d, avanti)
      // davanti al pannello davanti a te: sfoglia (di lato) o spingi (in avanti, palmo verso il pannello)
      if (!a.inCinema() && idDavanti != null && vicino(p1, davanti, 0.55f)) {
        if (abs(laterale) > 0.22f && abs(laterale) / dt > 1.0f && abs(d.y) < abs(laterale) * 0.6f && abs(frontale) < abs(laterale)) {
          ultimoGesto = adesso; m.polsi.clear()
          android.util.Log.i("JarvisXR", "gesto: sfoglia")
          a.sfoglia(idDavanti, if (laterale < 0) 1 else -1)
          return
        }
        if (frontale > 0.2f && frontale / dt > 0.7f && abs(laterale) < frontale * 0.5f && abs(d.y) < frontale * 0.6f &&
            dot(m.normale, avanti) > 0.5f) {
          ultimoGesto = adesso; m.polsi.clear()
          android.util.Log.i("JarvisXR", "gesto: spingi")
          a.spingi(idDavanti)
          return
        }
        continue
      }
      // scaccia via (gestoScaccia in xr.js): lontano dai pannelli, o nel cinema
      if (!a.inCinema() && pannelli.values.any { vicino(p1, it, 0.45f) }) continue
      val orizz = hypot(d.x, d.z)
      if (orizz < 0.32f || orizz / dt < 1.3f || abs(d.y) > orizz * 0.6f) continue
      ultimoGesto = adesso + 500
      m.polsi.clear()
      android.util.Log.i("JarvisXR", "gesto: scaccia")
      if (a.inCinema()) a.esciCinema() else a.riordina()
      return
    }
  }

  // ---------------------------------------------------------------- pannelli presi per la maniglia: zoom, lanci
  private fun seguiPresi() {
    val adesso = System.currentTimeMillis()
    val pannelli = a.pannelli()
    for ((id, e) in pannelli) {
      val p = e.posa().t
      val storia = presi[id]
      if (preso(e)) {
        voli.remove(id)
        val s = storia ?: ArrayDeque<Pair<Long, Vector3>>().also { presi[id] = it }
        s.addLast(adesso to p)
        while (s.size > 2 && adesso - s.first().first > 100) s.removeFirst()
        if (palla?.id == id) continue
        // l'altra mano chiusa a pugno vicino al pannello che tieni: palla di carta in quella mano
        val pugno = mani.indexOfFirst { m -> m.valida && m.chiusa && m.pugno >= 8 && (m.palmo - p).length() < 0.35f }
        if (zoom == null && palla == null && pugno >= 0 && a.appallottolabile(id)) {
          android.util.Log.i("JarvisXR", "palla da maniglia: mano ${pugno} chiusa ${mani[pugno].chiusa} rapporto ${mani[pugno].rapporto} pinza ${mani[pugno].pinza}"); appallottola(id, e, setOf(pugno), e.tryGetComponent<Scale>() ?: Scale(Vector3(1f))); continue
        }
        // zoom a due mani: tutte e due pizzicano, la distanza fra le mani fa la grandezza
        val sx = mani[0]
        val dx = mani[1]
        if (sx.valida && dx.valida && sx.pinza && dx.pinza) {
          val dist = (sx.indice - dx.indice).length()
          val z = zoom
          if (z == null || z.id != id) zoom = Zoom(id, maxOf(dist, 0.05f), e.scala().x)
          else e.setComponent(Scale(Vector3((z.s0 * dist / z.d0).coerceIn(0.45f, 3.2f))))
        } else if (zoom?.id == id) zoom = null
      } else if (storia != null) {
        presi.remove(id)
        if (zoom?.id == id) zoom = null
        if (palla?.id == id) continue
        lasciataIsdk = Lasciata(id, adesso, p, e.tryGetComponent<Scale>() ?: Scale(Vector3(1f)))
        val v = velocita(storia)
        if (v.length() > 1.1f) voli[id] = Volo(v * 1.6f)
        else { Suoni.lasciato(); Disposizione.posa(e, Disposizione.versoTesta(scene, p)) }
      }
    }
  }

  private fun velocita(s: ArrayDeque<Pair<Long, Vector3>>): Vector3 {
    if (s.size < 2) return Vector3(0f)
    val (t0, a) = s.first()
    val (t1, b) = s.last()
    val dt = (t1 - t0) / 1000f
    return if (dt <= 0f) Vector3(0f) else (b - a) / dt
  }

  private fun aggiornaVoli(dt: Float) {
    if (voli.isEmpty()) return
    val testa = scene.getViewerPose().t
    val pannelli = a.pannelli()
    for ((id, volo) in voli.entries.toList()) {
      val e = pannelli[id]
      if (e == null) { voli.remove(id); continue }
      val p = e.posa().t + volo.v * dt
      volo.v = volo.v * exp(-2.6f * dt)
      if (volo.v.length() < 0.12f || hypot(p.x - testa.x, p.z - testa.z) > 4f) voli.remove(id)
      Disposizione.posa(e, Pose(p, Quaternion.lookRotationAroundY(p - testa)))
    }
  }

  // ---------------------------------------------------------------- palla di carta e canestro
  /**
   * Il pannello schiacciato sparisce e al suo posto c'è una pallina di carta nella mano (o nelle mani) chiusa. Finché
   * una mano la stringe la segue; quando l'ultima si apre (o la mano esce dalla vista durante il tiro) la palla parte
   * con la velocità della mano, con un aiuto di mira verso il canestro se il tiro va più o meno da quella parte.
   * Canestro = il pannello si chiude; fuori = il pannello torna dov'era.
   */
  private class Palla(val id: Int, val scala: Scale, val posa: Pose, var mani: Set<Int>) {
    val storia = ArrayDeque<Pair<Long, Vector3>>()
    var v = Vector3(0f)
    var inVolo = false
    var partita = 0L
    var pos = Vector3(0f)
  }
  private var palla: Palla? = null
  private var pallaEntita: Entity? = null

  private fun pallina(): Entity = pallaEntita ?: Entity.create(listOf(
      Mesh(Uri.parse("mesh://sphere"), hittable = MeshCollision.NoCollision),
      Sphere(0.055f),
      Material().apply { baseColor = Color4(0.95f, 0.95f, 0.9f, 1f); unlit = true },
      Transform(Pose()),
      Visible(false),
  )).also { pallaEntita = it }

  private fun appallottola(id: Int, e: Entity, conMani: Set<Int>, scalaPrima: Scale) {
    prese.entries.removeAll { it.value.id == id }
    if (scala?.id == id) scala = null
    val b = Palla(id, scalaPrima, e.posa(), conMani)
    b.pos = conMani.map { mani[it].palmo }.reduce { x, y -> x + y } * (1f / conMani.size)
    palla = b
    e.setComponent(Visible(false))
    pallina().apply { setComponent(Transform(Pose(b.pos))); setComponent(Visible(true)) }
    canestro.mostra()
    Suoni.bip(300f, 0.1f, 0.06f)
    android.util.Log.i("JarvisXR", "gesto: palla di carta")
    a.avviso("🏀 Palla di carta: tirala nel canestro (apri la mano mentre lanci)")
  }

  /** Aiuto di mira: se il tiro va verso il canestro (entro 45°, abbastanza forte), la traiettoria lo centra. */
  private fun aiutoMira(p: Vector3, v: Vector3): Vector3 {
    if (!canestro.visibile) return v
    val dx = canestro.centro + Vector3(0f, 0.01f, 0f) - p
    val orizz = Vector3(dx.x, 0f, dx.z)
    val dist = orizz.length()
    val vh = Vector3(v.x, 0f, v.z)
    val vel = vh.length()
    if (vel < 0.6f || dist < 0.15f) return v
    if (dot(vh, orizz) / (vel * dist) < 0.7f) return v
    val t = (dist / 1.8f).coerceIn(0.38f, 0.75f)
    val giusta = Vector3(dx.x / t, dx.y / t + 4.9f * t, dx.z / t)
    return v * 0.1f + giusta * 0.9f
  }

  private fun aggiornaPalla(dt: Float) {
    val b = palla ?: return
    val e = pallina()
    val adesso = System.currentTimeMillis()
    if (!b.inVolo) {
      val strette = b.mani.filter { mani[it].valida && mani[it].chiusa }.toSet()
      if (strette.isNotEmpty()) {
        b.mani = strette
        val p = strette.map { mani[it].palmo + mani[it].normale * 0.03f }.reduce { x, y -> x + y } * (1f / strette.size)
        b.pos = p
        b.storia.addLast(adesso to p)
        while (b.storia.size > 2 && adesso - b.storia.first().first > 110) b.storia.removeFirst()
        e.setComponent(Transform(Pose(p)))
        return
      }
      // lanciata
      val v = velocita(b.storia)
      b.v = aiutoMira(b.pos, v)
      b.inVolo = true
      b.partita = adesso
      android.util.Log.i("JarvisXR", "gesto: tiro a %.1f m/s".format(v.length()) +
          " da ${b.pos} v=$v → ${b.v}, canestro ${canestro.centro}")
    }
    val prima = b.pos
    b.v = canestro.rimbalzo(prima, Vector3(b.v.x, b.v.y - 9.8f * dt, b.v.z))   // la palla cade
    val p = prima + b.v * dt
    b.pos = p
    if (canestro.dentro(prima, p)) { finisciPalla(true); return }
    if (prima.y >= canestro.centro.y && p.y < canestro.centro.y) {
      android.util.Log.i("JarvisXR", "palla: scende al ferro a %.2f m dal centro".format(hypot(p.x - canestro.centro.x, p.z - canestro.centro.z)))
    }
    // "a terra" rispetto al canestro (1,6 m sotto il ferro): non dipende da dove il visore crede sia il pavimento
    if (p.y < canestro.centro.y - 1.6f || adesso - b.partita > 4000) { finisciPalla(false); return }
    e.setComponent(Transform(Pose(p)))
  }

  private fun finisciPalla(segnato: Boolean) {
    val b = palla ?: return
    palla = null
    pallina().setComponent(Visible(false))
    val e = a.pannelli()[b.id]
    if (segnato) {
      canestro.segnati++
      android.util.Log.i("JarvisXR", "gesto: canestro")
      Suoni.canestro()
      a.avviso("🏀 Canestro! (${canestro.segnati})")
      e?.let { Disposizione.posa(it, b.posa); it.setComponent(b.scala) }
      a.butta(b.id)
    } else {
      android.util.Log.i("JarvisXR", "gesto: mancato")
      Suoni.mancato()
      a.avviso("Mancato! Il pannello torna al suo posto")
      e?.let { Disposizione.posa(it, b.posa); it.setComponent(b.scala); it.setComponent(Visible(true)) }
    }
    principaleTra(1200) { if (palla == null) canestro.nascondi() }
  }

  companion object {
    const val ATTESA_PIZZICO = 400L
  }

  private val gestore = android.os.Handler(android.os.Looper.getMainLooper())
  private fun principaleTra(ms: Long, f: () -> Unit) = gestore.postDelayed(f, ms)
}

/**
 * Mentre sposti una finestra col pizzico i tocchi sui pannelli si ignorano: il pizzico è anche un tocco per la
 * finestra, e lasciandolo premeresti il pulsante che c'era sotto le dita.
 */
object Tocchi {
  @Volatile private var bloccaFinoA = 0L
  fun blocca() { bloccaFinoA = System.currentTimeMillis() + 400 }
  fun bloccati() = System.currentTimeMillis() < bloccaFinoA && System.currentTimeMillis() >= permessiFinoA
  /** Un clic del mouse virtuale passa anche mentre le mani sono bloccate. */
  @Volatile private var permessiFinoA = 0L
  fun permetti() { permessiFinoA = System.currentTimeMillis() + 500 }
}
