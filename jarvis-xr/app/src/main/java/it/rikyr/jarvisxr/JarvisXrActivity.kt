package it.rikyr.jarvisxr

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.Surface
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.limelight.nvstream.NvConnectionListener
import com.meta.spatial.compose.ComposeFeature
import com.meta.spatial.compose.ComposeViewPanelRegistration
import com.meta.spatial.core.Entity
import com.meta.spatial.core.Pose
import com.meta.spatial.core.Quaternion
import com.meta.spatial.core.SpatialFeature
import com.meta.spatial.isdk.IsdkPanelResize
import com.meta.spatial.runtime.ReferenceSpace
import com.meta.spatial.toolkit.AppSystemActivity
import com.meta.spatial.toolkit.DpPerMeterDisplayOptions
import com.meta.spatial.toolkit.MediaPanelRenderOptions
import com.meta.spatial.toolkit.MediaPanelSettings
import com.meta.spatial.toolkit.Panel
import com.meta.spatial.core.Vector2
import com.meta.spatial.toolkit.PanelRegistration
import com.meta.spatial.toolkit.PanelStyleOptions
import com.meta.spatial.toolkit.PixelDisplayOptions
import com.meta.spatial.toolkit.QuadShapeOptions
import com.meta.spatial.toolkit.Transform
import com.meta.spatial.toolkit.UIPanelSettings
import com.meta.spatial.toolkit.VideoSurfacePanelRegistration
import com.meta.spatial.toolkit.Scale
import com.meta.spatial.toolkit.Visible
import com.meta.spatial.core.Vector3
import com.meta.spatial.vr.VRFeature
import it.rikyr.jarvisxr.Disposizione.Posto
import it.rikyr.jarvisxr.jarvis.Jarvis
import it.rikyr.jarvisxr.jarvis.Voce
import it.rikyr.jarvisxr.magia.Disegno
import it.rikyr.jarvisxr.magia.Mira
import it.rikyr.jarvisxr.magia.MousePc
import it.rikyr.jarvisxr.magia.Tastiera
import it.rikyr.jarvisxr.magia.Ritaglio
import it.rikyr.jarvisxr.magia.Strumenti
import it.rikyr.jarvisxr.magia.Superficie
import it.rikyr.jarvisxr.magia.V
import it.rikyr.jarvisxr.pannelli.Cerchiato
import it.rikyr.jarvisxr.pannelli.SchedaBacchetta
import com.limelight.nvstream.input.MouseButtonPacket
import it.rikyr.jarvisxr.pannelli.AppScorciatoie
import it.rikyr.jarvisxr.pannelli.Avviso
import it.rikyr.jarvisxr.pannelli.Conferma
import it.rikyr.jarvisxr.pannelli.Conversazione
import it.rikyr.jarvisxr.pannelli.Dinamico
import it.rikyr.jarvisxr.pannelli.PannelloDinamico
import it.rikyr.jarvisxr.pannelli.Dock
import it.rikyr.jarvisxr.pannelli.Media
import it.rikyr.jarvisxr.pannelli.Promemoria
import it.rikyr.jarvisxr.pannelli.Sfera
import it.rikyr.jarvisxr.pannelli.Tema
import it.rikyr.jarvisxr.pannelli.Telemetria
import it.rikyr.jarvisxr.streaming.StreamingPc
import it.rikyr.jarvisxr.streaming.Stereo3D
import java.util.concurrent.LinkedBlockingQueue
import kotlin.concurrent.thread
import org.json.JSONObject

/**
 * Jarvis XR nativo. Tappa 4: i pannelli fissi di Jarvis XR (conversazione, telemetria, app, media, promemoria,
 * dock, conferma, avvisi) disposti attorno a te come nel browser, spostabili e ridimensionabili, accanto allo
 * streaming del desktop (Apollo, motore di Moonlight). Il resto: PARITA.md.
 */
class JarvisXrActivity : AppSystemActivity() {
  private val statoStreaming = mutableStateOf("Avvio…")
  private val superficie = LinkedBlockingQueue<Surface>(1)
  private lateinit var streaming: StreamingPc
  private lateinit var jarvis: Jarvis
  private lateinit var voce: Voce
  @Volatile private var inPrimoPiano = false
  private val principale = Handler(Looper.getMainLooper())
  private val entita = mutableMapOf<Int, Entity>()
  private var confermaMostrata: String? = null
  private var confermaAperta = 0L
  private var avvisoMostrato = 0L

  // pannelli dinamici (cartelle, foto, video, finestre): al massimo 5, a ventaglio, il più recente davanti
  private val idDinamici = listOf(R.id.dinamico_1, R.id.dinamico_2, R.id.dinamico_3, R.id.dinamico_4, R.id.dinamico_5)
  private val posti = List(idDinamici.size) { mutableStateOf<Dinamico?>(null) }
  private val ordine = ArrayDeque<Int>()   // posti aperti, dal più vecchio al più recente
  private val spostatiDaTe = mutableSetOf<Int>()
  /** Finestre ridotte a icona (nel dock), in ordine; e quelle ingrandite con com'erano prima (posa, scala). */
  private val ridotte = androidx.compose.runtime.mutableStateListOf<Int>()
  private val ingrandite = List(idDinamici.size) { mutableStateOf<Pair<Pose, Float>?>(null) }
  private val eraNelVentaglio = mutableSetOf<Int>()
  @Volatile private var streamingChiesto = false
  @Volatile private var moonlightAttivo = false
  @Volatile private var stereo3d: it.rikyr.jarvisxr.streaming.Stereo3D? = null
  /** Impostazioni dello schermo del PC (come Moonlight XR), salvate nel visore. */
  private lateinit var impSchermo: androidx.compose.runtime.MutableState<it.rikyr.jarvisxr.streaming.ImpostazioniSchermo>
  private var idPannelloSchermo = 0
  private val parcheggiati = mutableMapOf<Int, Pair<Pose, Vector3>>()   // spostati di lato per lo schermo del PC (posa, scala)
  private var schermoJpeg: Dinamico.Finestra? = null   // il desktop in diretta JPEG, finché Moonlight non parte
  private val inCinema = mutableStateOf(false)
  private val sorgenteCinema = androidx.compose.runtime.mutableIntStateOf(SCHERMO)   // SCHERMO o il posto dinamico
  private val luce = androidx.compose.runtime.mutableIntStateOf(0)
  private val nascostiDalCinema = mutableListOf<Int>()
  private var gesti: Gesti? = null
  private var jarvis3d: Jarvis3D? = null
  private lateinit var ancore: Ancore                          // finestre fissate nella stanza (📌)
  private val messi = mutableMapOf<Int, Vector3>()             // dove il ventaglio ha messo ogni finestra dinamica
  @Volatile private var ripristinate = false                   // le finestre dell'ultima volta sono già state riaperte
  // bacchetta magica e mouse virtuale (pesca dal palmo sinistro)
  private var strumenti: Strumenti? = null
  private val cerchiato = mutableStateOf(Cerchiato())
  private var schedaGiro = 0                                   // il ritaglio a cui si riferisce la scheda
  private val viste = mutableMapOf<Int, android.view.View>()   // le viste dei pannelli, per il mouse virtuale
  private var premutoDa = 0L
  private var bloccati: List<Entity> = emptyList()             // pannelli che con un oggetto in mano non si spostano
  // la disposizione: posizioni rispetto all'ancora, salvate nel visore (salvaDisposizione in xr.js)
  private var ancora = Pose()
  private var disposto = false
  private var ultimaSalvata = ""
  private var ultimoControllo = 0L
  private var lontanoDa = 0L
  private var testaPrima: Vector3? = null
  private var imbardataPrima = 0f
  private val nascostiNelCestino = mutableSetOf<Int>()   // pannelli fissi buttati: tornano con Riordina
  private val raccolti = mutableListOf<Int>()             // nascosti col gesto "raccogli" (due mani che si chiudono)

  // pannelli fissi: posto attorno alla testa e misure in metri. Una fila ad arco poco sotto gli occhi, a 1,1 m, con
  // 4-6° di spazio tra un pannello e l'altro (prima stavano a 0,8 m e si toccavano), e una fila bassa a 0,95 m con dock
  // e media (la sfera a sinistra, vedi POSTO_SFERA). Sopra la fila resta libero per i pannelli dinamici più vecchi.
  private val fissi = listOf(
      Triple(R.id.conversazione, Posto(0f, 1.1f, -0.12f), Misure.CONVERSAZIONE),
      Triple(R.id.telemetria, Posto(-38f, 1.1f, -0.12f), Misure.TELEMETRIA),
      Triple(R.id.app, Posto(38f, 1.1f, -0.12f), Misure.APP),
      Triple(R.id.promemoria, Posto(-72f, 1.1f, -0.12f), Misure.PROMEMORIA),
      Triple(R.id.media, Posto(42f, 0.95f, -0.55f), Misure.MEDIA),
      Triple(R.id.dock, Posto(0f, 0.95f, -0.55f), Misure.DOCK),
  )

  override fun registerFeatures(): List<SpatialFeature> = listOf(VRFeature(this), ComposeFeature())

  // ---- il mouse e la tastiera "sul tavolo" di Meta (Surface Touchpad / Surface Keyboard) o veri, collegati al visore
  private var sondaDa = 0L
  private var sondaN = 0
  private var ultimoX = Float.NaN
  private var ultimoY = Float.NaN

  private fun daMouse(ev: android.view.MotionEvent) =
      ev.isFromSource(android.view.InputDevice.SOURCE_MOUSE) || ev.isFromSource(android.view.InputDevice.SOURCE_MOUSE_RELATIVE) ||
          ev.isFromSource(android.view.InputDevice.SOURCE_TOUCHPAD)

  /** Il registro, una riga al secondo: per capire cosa manda il mouse di Meta dentro l'app. */
  private fun sonda(ev: android.view.MotionEvent, cosa: String) {
    sondaN++
    val ora = System.currentTimeMillis()
    if (ora - sondaDa < 1000) return
    sondaDa = ora
    Log.i(Jarvis.TAG, "mouse esterno: $sondaN eventi ($cosa) da «${ev.device?.name}» sorgente 0x${Integer.toHexString(ev.source)} " +
        "azione ${ev.actionMasked} rel ${ev.getAxisValue(android.view.MotionEvent.AXIS_RELATIVE_X)}," +
        "${ev.getAxisValue(android.view.MotionEvent.AXIS_RELATIVE_Y)}")
    sondaN = 0
  }

  /** Movimento relativo: gli assi relativi se ci sono, se no la differenza dalla posizione di prima. */
  private fun spostamento(ev: android.view.MotionEvent): Pair<Float, Float> {
    var dx = ev.getAxisValue(android.view.MotionEvent.AXIS_RELATIVE_X)
    var dy = ev.getAxisValue(android.view.MotionEvent.AXIS_RELATIVE_Y)
    if (dx == 0f && dy == 0f && !ultimoX.isNaN()) { dx = ev.x - ultimoX; dy = ev.y - ultimoY }
    ultimoX = ev.x; ultimoY = ev.y
    return dx to dy
  }

  override fun dispatchGenericMotionEvent(ev: android.view.MotionEvent): Boolean {
    val s = strumenti
    if (s == null || !daMouse(ev)) return super.dispatchGenericMotionEvent(ev)
    sonda(ev, "generico")
    when (ev.actionMasked) {
      android.view.MotionEvent.ACTION_HOVER_MOVE, android.view.MotionEvent.ACTION_HOVER_ENTER -> {
        val (dx, dy) = spostamento(ev)
        if (dx != 0f || dy != 0f) s.mouseEsterno(it.rikyr.jarvisxr.magia.Strumenti.Esterno.Muovi(dx, dy))
      }
      android.view.MotionEvent.ACTION_HOVER_EXIT -> { ultimoX = Float.NaN; ultimoY = Float.NaN }
      android.view.MotionEvent.ACTION_BUTTON_PRESS, android.view.MotionEvent.ACTION_BUTTON_RELEASE -> {
        val destro = ev.actionButton == android.view.MotionEvent.BUTTON_SECONDARY
        s.mouseEsterno(it.rikyr.jarvisxr.magia.Strumenti.Esterno.Tasto(destro,
            ev.actionMasked == android.view.MotionEvent.ACTION_BUTTON_PRESS))
      }
      android.view.MotionEvent.ACTION_SCROLL ->
        s.mouseEsterno(it.rikyr.jarvisxr.magia.Strumenti.Esterno.Rotella(ev.getAxisValue(android.view.MotionEvent.AXIS_VSCROLL)))
      else -> return super.dispatchGenericMotionEvent(ev)
    }
    return true
  }

  override fun dispatchTouchEvent(ev: android.view.MotionEvent): Boolean {
    val s = strumenti
    if (s == null || !daMouse(ev)) return super.dispatchTouchEvent(ev)
    // col tasto giù il mouse manda DOWN / MOVE / UP qui (i tasti veri arrivano come BUTTON_PRESS / RELEASE)
    sonda(ev, "trascina")
    if (ev.actionMasked == android.view.MotionEvent.ACTION_MOVE) {
      val (dx, dy) = spostamento(ev)
      if (dx != 0f || dy != 0f) s.mouseEsterno(it.rikyr.jarvisxr.magia.Strumenti.Esterno.Muovi(dx, dy))
    }
    return true
  }

  /** La tastiera sul tavolo (o una vera): con lo schermo del PC acceso i tasti vanno al PC, se no all'app. */
  override fun dispatchKeyEvent(ev: android.view.KeyEvent): Boolean {
    val tasto = Tastiera.perMoonlight(ev.keyCode)
    Log.i(Jarvis.TAG, "tastiera: «${ev.device?.name}» ${android.view.KeyEvent.keyCodeToString(ev.keyCode)} azione ${ev.action}")
    val c = if (::streaming.isInitialized) streaming.conn else null
    if (c != null && tasto != null && moonlightAttivo && entita[R.id.schermo_pc]?.visibile() == true &&
        ev.action != android.view.KeyEvent.ACTION_MULTIPLE) {
      val giu = ev.action == android.view.KeyEvent.ACTION_DOWN
      runCatching {
        c.sendKeyboardInput(tasto, if (giu) com.limelight.nvstream.input.KeyboardPacket.KEY_DOWN
            else com.limelight.nvstream.input.KeyboardPacket.KEY_UP, Tastiera.modificatori(ev.metaState), 0)
      }.onFailure { Log.w(Jarvis.TAG, "tastiera al PC: ${it.message}") }
      return true
    }
    return super.dispatchKeyEvent(ev)
  }

  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    Disposizione.seguiSguardo = intent?.getBooleanExtra("sguardo", false) == true
    jarvis = Jarvis(this, PC)
    ancore = Ancore(this)
    voce = Voce(jarvis)
    val scelte = getSharedPreferences("voce", MODE_PRIVATE)
    voce.heyJarvis.value = scelte.getBoolean("hey_jarvis", true)
    // la scelta si salva e accende/spegne subito l'ascolto
    principale.post(object : Runnable {
      var prima = voce.heyJarvis.value
      override fun run() {
        val ora = voce.heyJarvis.value
        if (ora != prima) {
          prima = ora
          scelte.edit().putBoolean("hey_jarvis", ora).apply()
          jarvis.mostraAvviso(if (ora) "🎙 Hey Jarvis: ti ascolto quando mi chiami" else "Hey Jarvis spento: tieni la sfera per parlare")
          aggiornaAscolto()
        }
        principale.postDelayed(this, 300)
      }
    })
    streaming = StreamingPc(this) { jarvis.pc }
    impSchermo = mutableStateOf(it.rikyr.jarvisxr.streaming.ImpostazioniSchermo.leggi(this))
    // microfono (pizzica e parla) e telecamere del visore (per Jarvis, solo dopo il tuo sì a ogni foto)
    val permessi = arrayOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.CAMERA, PERMESSO_TELECAMERE_VISORE,
        PERMESSO_MANI)
        .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
    if (permessi.isNotEmpty()) requestPermissions(permessi.toTypedArray(), 1)
    thread(name = "jarvis") { collegaJarvis() }
    // prova da adb (am start ... --ez prova_foto true): una foto dalla passthrough, solo nel registro
    // adb --ez chiudi_streaming true: chiude la sessione di Apollo rimasta aperta, poi l'app si chiude
    if (intent?.getBooleanExtra("chiudi_streaming", false) == true) thread(name = "chiudi") {
      Thread.sleep(2500)
      Log.i(Jarvis.TAG, "chiudo lo streaming su Apollo: ${streaming.chiudiSessione()}")
    }
    if (intent?.getBooleanExtra("prova_foto", false) == true) thread(name = "prova-foto") {
      runCatching {
        Thread.sleep(3000)
        val b = it.rikyr.jarvisxr.jarvis.Fotocamera.scatta(this)
        val bmp = android.graphics.BitmapFactory.decodeByteArray(b, 0, b.size)
        var somma = 0L
        for (y in 0 until bmp.height step 16) for (x in 0 until bmp.width step 16) {
          val c = bmp.getPixel(x, y)
          somma += ((c shr 16 and 255) + (c shr 8 and 255) + (c and 255)) / 3
        }
        val n = (bmp.height / 16 + 1) * (bmp.width / 16 + 1)
        Log.i(Jarvis.TAG, "prova foto: ${bmp.width}x${bmp.height}, ${b.size / 1024} KB, luminosità media ${somma / n}")
      }.onFailure { Log.e(Jarvis.TAG, "prova foto non riuscita", it) }
    }
    jarvis.suEvento = { d ->
      // quello che hai cerchiato è partito con la tua frase: la scheda ha finito
      d.optJSONObject("bacchetta")?.optString("presa")?.let { if (it == cerchiato.value.id) chiudiScheda(annulla = false) }
      d.optJSONObject("visore")?.let { eventoVisore(it) }
      // schede di dati di Jarvis (schede.py): una scheda in più tra i posti dinamici; via quando la chiudi sul tablet
      d.optJSONObject("scheda")?.takeIf { it.optString("dove") != "tablet" }?.let { s ->
        principale.post { if (posti.none { (it.value as? Dinamico.Scheda)?.id == s.optInt("id") }) apri(Dinamico.Scheda(s)) }
      }
      d.optJSONObject("scheda_chiusa")?.let { c ->
        principale.post {
          for (i in posti.indices) {
            val s = posti[i].value as? Dinamico.Scheda ?: continue
            if (c.isNull("id") || s.id == c.optInt("id")) chiudiDinamico(i)
          }
        }
      }
      d.optJSONObject("telecamera")?.optString("id")?.takeIf { it.isNotEmpty() }?.let { scattaFoto(it) }
    }
    // "visore in uso": subito e poi ogni 4 s finché l'app è davanti (tolto il visore l'app va in pausa e il battito
    // smette: dopo 12 s Jarvis rimette voce e microfono sul tablet)
    thread(name = "battito", isDaemon = true) {
      while (true) {
        if (inPrimoPiano && jarvis.token.isNotEmpty()) {
          runCatching { jarvis.post("/jarvis/visore/sessione", JSONObject().put("immersivo", true)) }
        }
        Thread.sleep(4000)
      }
    }
  }

  override fun onResume() {
    super.onResume()
    principale.removeCallbacks(chiudiApollo)
    inPrimoPiano = true
    if (schermoDaRiaprire) {
      // visore rimesso: lo schermo del PC riparte (Apollo riaccende il suo schermo virtuale)
      schermoDaRiaprire = false
      principale.postDelayed({ if (inPrimoPiano && scenaViva) { Log.i(Jarvis.TAG, "visore rimesso: riapro lo schermo del PC"); mostraSchermo() } }, 1500)
    }
    if (jarvis.token.isNotEmpty()) {
      jarvis.manda("/jarvis/visore/sessione", JSONObject().put("immersivo", true))
      voce.avviaAltoparlante()
      aggiornaAscolto()
    }
  }

  /** Microfono sempre in ascolto solo con l'app davanti, Jarvis collegato e "Hey Jarvis" acceso. */
  private fun aggiornaAscolto() {
    if (inPrimoPiano && voce.heyJarvis.value && jarvis.token.isNotEmpty() && !provaGesti) voce.avviaAscolto()
    else voce.fermaAscolto()
  }

  /**
   * Visore tolto con lo schermo del PC in Moonlight: la sessione su Apollo si chiude subito, così il suo schermo
   * virtuale si spegne e il monitor vero del PC torna ("quando mi tolgo il visore devo subito poter vedere il mio
   * monitor", 2026-11-26). Prima aspettava 4 s, ma nel frattempo il Quest va in standby e ferma la rete: la chiusura
   * arrivava ad Apollo solo rimettendo il visore. Ora parte appena l'app va in pausa, col processore tenuto sveglio
   * (wakelock, al massimo 10 s) finché Apollo non risponde. Con l'app in pausa la scena non si tocca: quando rimetti il
   * visore lo schermo del PC riparte da solo.
   */
  @Volatile private var schermoDaRiaprire = false
  private val chiudiApollo = Runnable {
    if (!inPrimoPiano && (moonlightAttivo || streamingChiesto)) {
      Log.i(Jarvis.TAG, "visore tolto: chiudo subito la sessione su Apollo, il monitor del PC torna")
      schermoDaRiaprire = true
      moonlightAttivo = false
      streamingChiesto = false
      val sveglio = runCatching {
        (getSystemService(POWER_SERVICE) as android.os.PowerManager)
            .newWakeLock(android.os.PowerManager.PARTIAL_WAKE_LOCK, "jarvisxr:chiudi-apollo").apply { acquire(10_000) }
      }.getOrNull()
      thread(name = "chiudi-apollo") {
        val t0 = System.currentTimeMillis()
        val ok = runCatching { streaming.chiudiSubito() }.getOrNull()
        Log.i(Jarvis.TAG, "sessione di Apollo chiusa (visore tolto): $ok in ${System.currentTimeMillis() - t0} ms")
        runCatching { stereo3d?.ferma() }; stereo3d = null
        runCatching { if (sveglio?.isHeld == true) sveglio.release() }
      }
    }
  }

  override fun onPause() {
    Log.i(Jarvis.TAG, "in pausa")
    principale.removeCallbacks(chiudiApollo)
    inPrimoPiano = false
    strumenti?.mettiVia()          // nessun tasto del mouse resta premuto sul PC
    chiudiApollo.run()
    voce.fermaAscolto()
    voce.fineParlato()
    voce.fermaAltoparlante()
    if (jarvis.token.isNotEmpty()) jarvis.manda("/jarvis/visore/sessione", JSONObject().put("immersivo", false))
    super.onPause()
  }

  override fun onDestroy() {
    scenaViva = false
    principale.removeCallbacks(sorveglia)
    principale.removeCallbacks(chiudiApollo)
    gesti = null
    if (moonlightAttivo || streamingChiesto) thread { streaming.chiudiSessione() } else streaming.ferma()
    super.onDestroy()
  }

  override fun onSceneReady() {
    super.onSceneReady()
    // ancorate: coordinate della stanza (STAGE), che restano le stesse fra un avvio e l'altro
    scene.setReferenceSpace(spazio(ancore.attive.value))
    scene.enablePassthrough(true)
    for ((id, _, _) in fissi) {
      entita[id] = Entity.create(listOf(Panel(id), Transform(Pose()), *presa(misure(id))))
    }
    creaSchermo()
    entita[R.id.pannello_stato]?.setComponent(Visible(false))
    for (id in idDinamici) {
      entita[id] = Entity.create(listOf(Panel(id), Transform(Pose()), *presa(Misure.DINAMICO), Visible(false)))
    }
    entita[R.id.pannello_stato] = Entity.create(listOf(Panel(R.id.pannello_stato), Transform(Pose()), *presa(null), Visible(false)))
    // Jarvis si sposta come gli altri pannelli (mano piena o maniglia; il pizzico tenuto sulla sfera resta "parla")
    entita[R.id.sfera] = Entity.create(listOf(Panel(R.id.sfera), Transform(Pose()), *presa(Misure.SFERA)))
    jarvis3d = runCatching { Jarvis3D() }.onFailure { Log.e(Jarvis.TAG, "Jarvis 3D non creato", it) }.getOrNull()
    entita[R.id.conferma] = Entity.create(listOf(Panel(R.id.conferma), Transform(Pose()), Visible(false)))
    entita[R.id.avviso] = Entity.create(listOf(Panel(R.id.avviso), Transform(Pose()), Visible(false)))
    entita[R.id.barra_schermo] = Entity.create(listOf(Panel(R.id.barra_schermo), Transform(Pose()), *presa(null), Visible(false)))
    entita[R.id.scheda_bacchetta] = Entity.create(listOf(Panel(R.id.scheda_bacchetta), Transform(Pose()), Visible(false)))
    preparaGesti()
    disponiQuandoPronto()
    scenaViva = true
    principale.removeCallbacks(sorveglia)
    principale.post(sorveglia)
  }

  // ---------------------------------------------------------------- gesti (scaccia, lancio, palla di carta)
  @OptIn(com.meta.spatial.core.SpatialSDKExperimentalAPI::class)
  private fun preparaGesti() {
    runCatching {
      scene.setBodyTrackingJointSet(com.meta.spatial.runtime.JointSet.DEFAULT)   // busto e mani: FULL_BODY non è supportato
      scene.setBodyTrackingFidelity(com.meta.spatial.runtime.BodyTrackingFidelity.HIGH)
    }.onFailure { Log.w(Jarvis.TAG, "mani: ${it.message}") }
    val prendibili = (fissi.map { it.first } + idDinamici + R.id.schermo_pc + R.id.sfera)
    gesti = Gesti(scene, object : Gesti.Azioni {
      override fun pannelli() = prendibili.mapNotNull { id -> entita[id]?.let { id to it } }.toMap()
      override fun davanti(): Int? = ordine.lastOrNull()?.let { idDinamici[it] }
      override fun inCinema() = inCinema.value
      override fun riordina() { principale.post { this@JarvisXrActivity.riordina() } }
      override fun esciCinema() = this@JarvisXrActivity.esciCinema().let { }
      override fun butta(id: Int) { principale.post { this@JarvisXrActivity.butta(id) } }
      override fun avviso(testo: String) = jarvis.mostraAvviso(testo)
      override fun parla(inizia: Boolean) {
        principale.post {
          if (provaGesti) jarvis.mostraAvviso(if (inizia) "🖐 (prova) ti ascolterei" else "(prova) fine ascolto")
          else if (inizia) { if (voce.iniziaParlato()) jarvis.mostraAvviso("🖐 Ti ascolto: chiudi la mano per mandare") }
          else voce.fineParlato()
        }
      }
      override fun raccogli() { principale.post { raccogliPannelli() } }
      override fun espandi() { principale.post { espandiPannelli() } }
      override fun sfoglia(id: Int, verso: Int) { principale.post { sfogliaPannello(id, verso) } }
      override fun spingi(id: Int) { principale.post { spingiPannello(id) } }
      override fun preghiera() {
        principale.post {
          if (Cinema.mouseDelPc.value) Cinema.usaMouseDelPc(false)
          else if (entita[R.id.schermo_pc]?.visibile() == true) jarvis.mostraAvviso("🙏 Le mani comandano già il PC")
        }
      }
      override fun soloPreghiera() = Cinema.mouseDelPc.value && entita[R.id.schermo_pc]?.visibile() == true
      override fun appallottolabile(id: Int) = id != R.id.schermo_pc && id != R.id.sfera   // lo schermo si chiude col suo ✕
      // il pizzico tenuto sposta le finestre; sullo schermo del PC è il clic destro e sulla sfera è "tieni e parla"
      override fun pizzicabile(id: Int) = id != R.id.schermo_pc && id != R.id.sfera
      override fun sfera() = entita[R.id.sfera]?.takeIf { it.visibile() }
      override fun schermoCinema() = if (!inCinema.value) null
          else if (sorgenteCinema.intValue == SCHERMO) R.id.schermo_pc else idDinamici.getOrNull(sorgenteCinema.intValue)
      override fun annullaParla() { principale.post { voce.annullaParlato() } }
    })
    strumenti = Strumenti(scene, mondo)
    gesti?.magia = strumenti
    agganciaMicrogesti()
    Cinema.suCambio = { mouse ->
      principale.post {
        Suoni.gesto()
        jarvis.mostraAvviso(if (mouse) "🖱 Mouse del PC: le mani non muovono più il cursore. Giungi le mani per riaverle"
            else "✋ Le mani comandano di nuovo il PC")
      }
    }
  }

  // ---------------------------------------------------------------- microgesti (dal 2026-12-11)
  // Pollice sul lato dell'indice, mano destra, senza alzare il braccio (MicrogesturesSystem dello Spatial SDK;
  // idea dal sample XrMicrogestures di Meta): tocco = parla con Jarvis (un altro tocco manda), scorri a sinistra o a
  // destra = sfoglia il pannello davanti. Il pizzico e i gesti di Gesti.kt restano come prima.
  private var parlaColPollice = false
  private fun agganciaMicrogesti() {
    runCatching {
      val sistema = systemManager.tryFindSystem<com.meta.spatial.toolkit.MicrogesturesSystem>()
          ?: com.meta.spatial.toolkit.MicrogesturesSystem().also { systemManager.registerSystem(it) }
      sistema.addListener { bit, attivo ->
        if (!attivo) return@addListener
        principale.post {
          when (bit) {
            com.meta.spatial.runtime.MicrogestureBits.RightMicrogestureTapThumb -> {
              if (provaGesti) jarvis.mostraAvviso("👍 (prova) tocco del pollice")
              else if (!parlaColPollice) {
                if (voce.iniziaParlato()) { parlaColPollice = true; jarvis.mostraAvviso("👍 Ti ascolto: tocca di nuovo per mandare") }
              } else { parlaColPollice = false; voce.fineParlato() }
            }
            com.meta.spatial.runtime.MicrogestureBits.RightMicrogestureSwipeLeft ->
              ordine.lastOrNull()?.let { idDinamici[it] }?.let { sfogliaPannello(it, -1) }
            com.meta.spatial.runtime.MicrogestureBits.RightMicrogestureSwipeRight ->
              ordine.lastOrNull()?.let { idDinamici[it] }?.let { sfogliaPannello(it, 1) }
          }
        }
      }
    }.onFailure { Log.w(Jarvis.TAG, "microgesti non disponibili: $it") }
  }

  // ---------------------------------------------------------------- bacchetta magica e mouse virtuale
  private val mondo = object : Strumenti.Mondo {
    override fun superfici(): List<Superficie> {
      val elenco = mutableListOf<Superficie>()
      fun aggiungi(id: Int, tipo: Superficie.Tipo, immagine: FloatArray? = null, fonte: Map<String, String> = emptyMap(),
                   misura: Pair<Float, Float>? = null, raggio: ((V, V) -> Triple<Float, Float, Float>?)? = null) {
        val e = entita[id]?.takeIf { it.visibile() } ?: return
        val d = e.tryGetComponent<com.meta.spatial.isdk.IsdkPanelDimensions>()?.dimensions?.takeIf { it.x > 0f }
        val w = d?.x ?: misura?.first ?: return
        val h = d?.y ?: misura?.second ?: return
        val s = e.scala().x
        elenco += Superficie(id, e.posa(), w * s, h * s, tipo, immagine, fonte, raggio)
      }
      val im = impSchermo.value
      if (moonlightAttivo) aggiungi(R.id.schermo_pc, Superficie.Tipo.SCHERMO_PC,
          fonte = mapOf("fonte" to "schermo", "larghezza" to "${im.larghezza}", "altezza" to "${im.altezza}"),
          misura = im.metri to im.altezzaMetri, raggio = if (im.curvo) ::colpoSulloSchermo else null)
      for ((i, id) in idDinamici.withIndex()) {
        val d = posti[i].value ?: continue
        val area = d.areaImmagine
        val fonte = when {
          d is Dinamico.Finestra -> mapOf("fonte" to "finestra", "hwnd" to "${d.hwnd}", "numero" to "${d.numero}")
          d is Dinamico.Visualizzatore && d.voci.getOrNull(d.indice.intValue)?.optString("tipo") == "immagine" ->
              mapOf("fonte" to "foto", "percorso" to d.voci[d.indice.intValue].optString("percorso"))
          else -> null
        }
        if (fonte != null && area != null) aggiungi(id, Superficie.Tipo.IMMAGINE, area, fonte, Misure.DINAMICO)
        else aggiungi(id, Superficie.Tipo.PANNELLO, misura = Misure.DINAMICO)
      }
      for ((id, _, m) in fissi) aggiungi(id, Superficie.Tipo.PANNELLO, misura = m)
      aggiungi(R.id.barra_schermo, Superficie.Tipo.PANNELLO, misura = Misure.BARRA_SCHERMO)
      return elenco
    }

    /** Lo schermo curvo non è un piano: il punto colpito (in coordinate della sua immagine) lo dice la scena. */
    private fun colpoSulloSchermo(occhio: V, punta: V): Triple<Float, Float, Float>? {
      val schermo = entita[R.id.schermo_pc] ?: return null
      val dir = (punta - occhio).unitario()
      val fine = occhio + dir * 8f
      val colpo = runCatching {
        scene.lineSegmentIntersect(Vector3(occhio.x, occhio.y, occhio.z), Vector3(fine.x, fine.y, fine.z))
      }.getOrNull() ?: return null
      if (colpo.entity != schermo) return null
      return Triple(colpo.textureCoordinate.x, colpo.textureCoordinate.y, colpo.distance)
    }

    override fun mousePc(): MousePc? {
      val c = streaming.conn ?: return null
      if (!moonlightAttivo || entita[R.id.schermo_pc]?.visibile() != true) return null
      val im = impSchermo.value
      return object : MousePc {
        override fun posiziona(u: Float, v: Float) {
          val w = im.larghezza.coerceIn(1, 32000)
          val h = im.altezza.coerceIn(1, 32000)
          c.sendMousePosition((u * w).toInt().coerceIn(0, w - 1).toShort(), (v * h).toInt().coerceIn(0, h - 1).toShort(),
              w.toShort(), h.toShort())
        }
        override fun muovi(dx: Int, dy: Int) {
          c.sendMouseMove(dx.coerceIn(-3000, 3000).toShort(), dy.coerceIn(-3000, 3000).toShort())
        }
        override fun tasto(destro: Boolean, giu: Boolean) {
          val b = if (destro) MouseButtonPacket.BUTTON_RIGHT else MouseButtonPacket.BUTTON_LEFT
          if (giu) c.sendMouseButtonDown(b) else c.sendMouseButtonUp(b)
        }
        override fun scorri(quanto: Int) { c.sendMouseHighResScroll(quanto.coerceIn(-1200, 1200).toShort()) }
      }
    }

    override fun tocco(id: Int, u: Float, v: Float, azione: Int) {
      principale.post {
        val vista = viste[id] ?: return@post
        val ora = android.os.SystemClock.uptimeMillis()
        if (azione == android.view.MotionEvent.ACTION_DOWN) premutoDa = ora
        val e = android.view.MotionEvent.obtain(premutoDa, ora, azione, u * vista.width, v * vista.height, 0)
        e.source = android.view.InputDevice.SOURCE_TOUCHSCREEN
        Tocchi.permetti()
        runCatching { vista.dispatchTouchEvent(e) }.onFailure { Log.w(Jarvis.TAG, "mouse virtuale: ${it.message}") }
        e.recycle()
      }
    }

    override fun rotella(id: Int, u: Float, v: Float, quanto: Float) {
      principale.post {
        val vista = viste[id] ?: return@post
        val proprieta = android.view.MotionEvent.PointerProperties().apply {
          this.id = 0; toolType = android.view.MotionEvent.TOOL_TYPE_MOUSE
        }
        val dove = android.view.MotionEvent.PointerCoords().apply {
          x = u * vista.width; y = v * vista.height
          setAxisValue(android.view.MotionEvent.AXIS_VSCROLL, quanto)
        }
        val ora = android.os.SystemClock.uptimeMillis()
        val e = android.view.MotionEvent.obtain(ora, ora, android.view.MotionEvent.ACTION_SCROLL, 1, arrayOf(proprieta),
            arrayOf(dove), 0, 0, 1f, 1f, 0, 0, android.view.InputDevice.SOURCE_MOUSE, 0)
        runCatching { vista.dispatchGenericMotionEvent(e) }.onFailure { Log.w(Jarvis.TAG, "rotella: ${it.message}") }
        e.recycle()
      }
    }

    private var sopraDa: Int? = null

    override fun sopra(id: Int, u: Float, v: Float) {
      principale.post {
        val vista = viste[id] ?: return@post
        val esce = u < 0f
        val azione = when {
          esce -> { if (sopraDa != id) return@post; sopraDa = null; android.view.MotionEvent.ACTION_HOVER_EXIT }
          sopraDa != id -> { sopraDa = id; android.view.MotionEvent.ACTION_HOVER_ENTER }
          else -> android.view.MotionEvent.ACTION_HOVER_MOVE
        }
        val proprieta = android.view.MotionEvent.PointerProperties().apply {
          this.id = 0; toolType = android.view.MotionEvent.TOOL_TYPE_MOUSE
        }
        val dove = android.view.MotionEvent.PointerCoords().apply {
          x = if (esce) -1f else u * vista.width; y = if (esce) -1f else v * vista.height
        }
        val ora = android.os.SystemClock.uptimeMillis()
        val e = android.view.MotionEvent.obtain(ora, ora, azione, 1, arrayOf(proprieta), arrayOf(dove), 0, 0, 1f, 1f, 0, 0,
            android.view.InputDevice.SOURCE_MOUSE, 0)
        runCatching { vista.dispatchGenericMotionEvent(e) }
        e.recycle()
      }
    }

    override fun disegnato(d: Disegno) { principale.post { ritaglia(d) } }

    override fun sullaScheda(occhio: Vector3, punta: Vector3): Boolean {
      val e = entita[R.id.scheda_bacchetta]?.takeIf { it.visibile() } ?: return false
      val p = e.posa()
      fun v(a: Vector3) = V(a.x, a.y, a.z)
      val c = Mira.colpisci(v(occhio), v(punta),
          Mira.Piano(v(p.t), v(p.right()), v(p.up()), Misure.SCHEDA_BACCHETTA.first, Misure.SCHEDA_BACCHETTA.second))
          ?: return false
      return c.first in -0.05f..1.05f && c.second in -0.05f..1.05f
    }

    override fun impegna(si: Boolean) {
      Cinema.maniOccupate = si
      // con mouse o bacchetta in mano il raggio e il pallino del puntatore delle mani (ISDK) spariscono: c'è già la
      // freccia (o il mirino). Toglie solo il disegno, gli eventi dei pannelli restano.
      runCatching { systemManager.tryFindSystem<com.meta.spatial.isdk.IsdkDefaultCursorSystem>()?.enableInput(!si) }
          .onFailure { Log.w(Jarvis.TAG, "puntatore delle mani: ${it.message}") }
      if (si && bloccati.isEmpty()) {
        bloccati = entita.values.filter { e -> e.tryGetComponent<com.meta.spatial.isdk.IsdkGrabbable>()?.enabled == true }
      }
      for (e in bloccati) {
        val g = e.tryGetComponent<com.meta.spatial.isdk.IsdkGrabbable>() ?: continue
        g.enabled = !si
        e.setComponent(g)
      }
      if (!si) bloccati = emptyList()
    }

    override fun avviso(testo: String) = jarvis.mostraAvviso(testo)
  }

  /** La testa adesso, per riportare il disegno sulla foto della telecamera. */
  private fun testaAdesso(): Mira.Testa {
    val pronta = java.util.concurrent.CompletableFuture<Mira.Testa>()
    principale.post {
      runCatching {
        val t = scene.getViewerPose()
        fun v(a: Vector3) = V(a.x, a.y, a.z)
        pronta.complete(Mira.Testa(v(t.t), v(t.right()), v(t.up()), v(t.forward())))
      }.onFailure { pronta.completeExceptionally(it) }
    }
    return pronta.get(3, java.util.concurrent.TimeUnit.SECONDS)
  }

  /** Il disegno è finito: compare la scheda e intanto si prende l'immagine e la si ritaglia sul PC. */
  private fun ritaglia(d: Disegno) {
    if (provaGesti) { Log.i(Jarvis.TAG, "prova magia: disegno arrivato (niente foto in prova)"); return }
    val giro = ++schedaGiro
    cerchiato.value = Cerchiato()
    entita[R.id.scheda_bacchetta]?.let { e ->
      val testa = scene.getViewerPose()
      val avanti = testa.forward().let { Vector3(it.x, 0f, it.z).normalize() }
      val destra = testa.right().let { Vector3(it.x, 0f, it.z).normalize() }
      val pos = testa.t + avanti * 0.6f + destra * 0.16f + Vector3(0f, -0.2f, 0f)
      Disposizione.posa(e, Pose(pos, com.meta.spatial.core.Quaternion.lookRotationAroundY(pos - testa.t)))
      e.setComponent(Visible(true))
    }
    thread(name = "ritaglio") {
      val esito = runCatching {
        if (d.superficie != null) Ritaglio.pannello(jarvis, d) else Ritaglio.stanza(this, jarvis, d) { testaAdesso() }
      }
      principale.post {
        if (giro != schedaGiro) return@post
        esito.onSuccess { r ->
          cerchiato.value = Cerchiato(r.id, r.anteprima)
          Log.i(Jarvis.TAG, "bacchetta: ritaglio pronto")
          // la scheda aperta = il ritaglio si attacca alla prossima frase; dopo un minuto e mezzo si lascia perdere
          principale.postDelayed({ if (giro == schedaGiro) chiudiScheda(annulla = true) }, 90_000)
        }.onFailure {
          Log.w(Jarvis.TAG, "bacchetta: ritaglio non riuscito", it)
          cerchiato.value = Cerchiato(errore = it.message ?: "ritaglio non riuscito")
        }
      }
    }
  }

  private fun chiudiScheda(annulla: Boolean) {
    principale.post {
      val id = cerchiato.value.id
      schedaGiro++
      entita[R.id.scheda_bacchetta]?.setComponent(Visible(false))
      cerchiato.value = Cerchiato()
      if (annulla && id != null) jarvis.manda("/jarvis/bacchetta/azione", JSONObject().put("id", id).put("azione", "annulla"))
    }
  }

  private fun azioneBacchetta(azione: String) {
    val id = cerchiato.value.id ?: return
    thread(name = "bacchetta") {
      runCatching { jarvis.post("/jarvis/bacchetta/azione", JSONObject().put("id", id).put("azione", azione)) }
          .onSuccess { chiudiScheda(annulla = false) }
          .onFailure { jarvis.mostraAvviso(it.message ?: "Jarvis non raggiungibile") }
    }
  }

  // ---------------------------------------------------------------- gesti alla Iron Man
  /** Due mani che si chiudono: tutti i pannelli spariscono (restano sfera, conferme e avvisi). */
  private fun raccogliPannelli() {
    if (inCinema.value) return
    raccolti.clear()
    for (id in fissi.map { it.first } + idDinamici) {
      val e = entita[id] ?: continue
      if (e.visibile()) { raccolti.add(id); e.setComponent(Visible(false)) }
    }
    if (raccolti.isEmpty()) return
    Suoni.bip(700f, 0.12f, 0.06f)
    jarvis.mostraAvviso("✊ Pannelli raccolti: apri le mani per riaverli")
  }

  /** Due mani che si aprono: tornano i pannelli raccolti; se non ce n'erano, tutto attorno a te dove l'avevi messo. */
  private fun espandiPannelli() {
    if (inCinema.value) return
    Suoni.bip(420f, 0.12f, 0.06f)
    if (raccolti.isNotEmpty()) {
      for (id in raccolti) entita[id]?.setComponent(Visible(true))
      raccolti.clear()
      jarvis.mostraAvviso("🖐 Pannelli riaperti")
    } else {
      riordina(dimentica = false)
      jarvis.mostraAvviso("🖐 Pannelli attorno a te")
    }
  }

  /** La mano passa di lato davanti al pannello davanti: foto dopo/prima, altrimenti il pannello dopo viene davanti. */
  private fun sfogliaPannello(id: Int, verso: Int) {
    val i = idDinamici.indexOf(id)
    if (i < 0) return
    Suoni.tocco()
    val d = posti[i].value
    if (d is Dinamico.Visualizzatore && d.sfoglia(verso)) return
    if (ordine.size < 2) return
    if (verso > 0) ordine.addFirst(ordine.removeLast()) else ordine.addLast(ordine.removeFirst())
    aVentaglio()
  }

  /** Palmo spinto verso il pannello davanti: video e finestre del PC vanno sullo schermo grande. */
  private fun spingiPannello(id: Int) {
    val i = idDinamici.indexOf(id)
    if (i < 0) return
    val d = posti[i].value
    val video = d is Dinamico.Visualizzatore && d.voci.getOrNull(d.indice.intValue)?.optString("tipo") == "video"
    if (video || d is Dinamico.Finestra) { Suoni.gesto(); entraCinema(i) }
  }

  override fun onSceneTick() {
    super.onSceneTick()
    if (!inPrimoPiano) return
    jarvis3d?.let { j ->
      try {
        val s = entita[R.id.sfera]?.takeIf { it.visibile() }
        val stato = jarvis.stato.value
        val a = jarvis.allarme.value
        j.passo(s?.posa(), s?.scala()?.x ?: 1f, stato, jarvis.livello.value,
            a?.optBoolean("attiva") == true && stato in setOf("riposo", "seguito", "spento"), a?.optBoolean("armata") == true,
            jarvis.emergenza.value)
      } catch (e: Throwable) {
        jarvis3d = null
        Log.e(Jarvis.TAG, "Jarvis 3D spento dopo un errore", e)
      }
    }
    if (provaGesti) return
    val g = gesti ?: return
    try { g.passo() } catch (e: Throwable) {
      gesti = null   // un errore nei gesti non deve mai fermare la scena
      runCatching { strumenti?.mettiVia() }
      Log.e(Jarvis.TAG, "gesti spenti dopo un errore", e)
    }
  }

  /** Salva dove hai messo i pannelli fissi (rispetto all'ancora), solo quando è cambiato qualcosa. */
  private fun salvaDisposizione() {
    if (!disposto || gesti?.occupato() == true || !inPrimoPiano || scene.getViewerPose().t.y < 0.9f) return
    if (ancore.attive.value) { salvaAncore(); return }
    val inv = ancora.inverse()
    val d = JSONObject()
    for ((id, _, _) in fissi) {
      val e = entita[id] ?: continue
      val l = inv.times(e.posa())
      val a = org.json.JSONArray()
      for (v in floatArrayOf(l.t.x, l.t.y, l.t.z, l.q.x, l.q.y, l.q.z, l.q.w, e.scala().x)) {
        a.put(Math.round(v * 1_000_000) / 1_000_000.0)
      }
      e.tryGetComponent<com.meta.spatial.isdk.IsdkPanelDimensions>()?.dimensions?.takeIf { it.x > 0f }?.let {
        a.put(Math.round(it.x * 1000) / 1000.0); a.put(Math.round(it.y * 1000) / 1000.0)
      }
      d.put(resources.getResourceEntryName(id), a)
    }
    // Jarvis (la sfera): resta sempre dove l'hai lasciato, anche nel cinema e con lo schermo del PC (2026-11-26)
    entita[R.id.sfera]?.let { e ->
      val l = inv.times(e.posa())
      val a = org.json.JSONArray()
      for (v in floatArrayOf(l.t.x, l.t.y, l.t.z, l.q.x, l.q.y, l.q.z, l.q.w, e.scala().x)) a.put(Math.round(v * 1_000_000) / 1_000_000.0)
      d.put("sfera", a)
    }
    val testo = d.toString()
    if (testo != ultimaSalvata) {
      ultimaSalvata = testo
      getSharedPreferences(DISPOSIZIONE, MODE_PRIVATE).edit().putString("fissi", testo).apply()
    }
  }

  /**
   * Riporta la scena attorno a te tenendo la disposizione (ricentra in xr.js): dopo il "ricentra" del Quest (la
   * testa salta di colpo) o quando ti sei allontanato oltre 2,5 m per 2 s.
   */
  private fun ricentra(motivo: String) {
    if (ancore.attive.value) {        // le finestre restano dove sono nella stanza
      Log.i(Jarvis.TAG, "ricentra ignorato, finestre ancorate: $motivo")
      return
    }
    val nuova = Disposizione.sana(Disposizione.ancora(scene))
    val passaggio = nuova.times(ancora.inverse())
    val tutti = fissi.map { it.first } + idDinamici + listOf(R.id.schermo_pc, R.id.barra_schermo, R.id.sfera)
    for (id in tutti) entita[id]?.let { e -> Disposizione.posa(e, passaggio.times(e.posa())) }
    ancora = nuova
    Log.i(Jarvis.TAG, "ricentrato: $motivo")
  }

  private fun seguiTesta() {
    if (!disposto || !Disposizione.testaPronta(scene)) return
    val ora = System.currentTimeMillis()
    val testa = scene.getViewerPose().t
    val imb = Disposizione.imbardata(scene)
    val prima = testaPrima
    testaPrima = testa
    var salto = Math.abs(imb - imbardataPrima).toDouble()
    if (salto > Math.PI) salto = 2 * Math.PI - salto
    imbardataPrima = imb
    if (prima != null && ((testa - prima).length() > 0.5f || salto > Math.toRadians(100.0))) {
      ricentra("ricentra del visore")
      if (!ancore.attive.value) jarvis.mostraAvviso("Pannelli riportati attorno a te")
      lontanoDa = 0; return
    }
    val lontananza = Math.hypot((testa.x - ancora.t.x).toDouble(), (testa.z - ancora.t.z).toDouble())
    if (lontananza > 2.5 && !ancore.attive.value) {
      if (lontanoDa == 0L) lontanoDa = ora
      else if (ora - lontanoDa > 2000) {
        lontanoDa = 0
        ricentra("lontani %.1f m".format(lontananza))
        jarvis.mostraAvviso("Pannelli riportati da te")
      }
    } else lontanoDa = 0
    if (ora - ultimoControllo > 1000) { ultimoControllo = ora; salvaDisposizione() }
  }

  /** Un pannello finito nel cestino: i dinamici si chiudono, gli altri spariscono fino a Riordina (come in xr.js). */
  private fun butta(id: Int) {
    val i = idDinamici.indexOf(id)
    when {
      i >= 0 -> chiudiDinamico(i)
      id == R.id.schermo_pc -> chiudiSchermo()
      else -> { nascostiNelCestino.add(id); entita[id]?.setComponent(Visible(false)) }
    }
  }

  /**
   * Componenti per prendere un pannello con le mani o col controller (Interaction SDK): maniglia sotto il pannello
   * come le finestre del Quest, angoli per ridimensionare. Il vecchio Grabbable del toolkit con le mani non va.
   */
  private fun presa(misura: Pair<Float, Float>?): Array<com.meta.spatial.core.ComponentBase> = listOfNotNull(
      com.meta.spatial.isdk.IsdkGrabbable(movementType = com.meta.spatial.isdk.IsdkGrabMovementType.Direct),
      com.meta.spatial.isdk.IsdkPanelGrabHandle(),
      // ridimensionabile da metà a tre volte la sua misura (il minimo dell'SDK, 0,3 m, allungava dock e media)
      misura?.let { (w, h) ->
        IsdkPanelResize(minDimensions = Vector2(w * 0.5f, h * 0.5f), maxDimensions = Vector2(w * 3f, h * 3f))
      },
  ).toTypedArray()

  /** Come in Jarvis XR: si dispone solo quando il visore traccia davvero la testa. */
  private fun disponiQuandoPronto(tentativi: Int = 0) {
    if (Disposizione.testaPronta(scene) || tentativi > 40) {
      riordina(dimentica = false); disposto = true
      // all'avvio i pannelli entrano uno dopo l'altro
      fissi.forEachIndexed { k, (id, _, _) -> entita[id]?.let { compari(it, 120L * k) } }
      entita[R.id.sfera]?.let { compari(it, 120L * fissi.size) }
      val t = scene.getViewerPose()
      Log.i(Jarvis.TAG, "disposti (tentativi $tentativi): testa ${t.t}, avanti ${t.forward()}, conversazione ${entita[R.id.conversazione]?.posa()?.t}")
      if (intent?.getBooleanExtra("prova_gesti", false) == true) avviaProvaGesti()
      if (intent?.getBooleanExtra("prova_magia", false) == true) avviaProvaMagia()
      if (intent?.getBooleanExtra("prova_schermo", false) == true) mostraSchermo()   // prova da adb
      if (intent?.getBooleanExtra("prova_cinema", false) == true) entraCinema()   // prova da adb: stanza scura
      if (intent?.getBooleanExtra("prova_3d", false) == true) thread(name = "prova-3d") { provaStereo() }
      // la prima volta (o con la versione che ha i gesti nuovi) la guida si apre da sola
      val scelte = getSharedPreferences("voce", MODE_PRIVATE)
      if (ancore.attive.value && !provaGesti && intent?.getBooleanExtra("prova_magia", false) != true) ripristina()
      else ripristinate = true
      if (!scelte.getBoolean("guida_vista3", false) && intent?.getBooleanExtra("prova_gesti", false) != true) {
        scelte.edit().putBoolean("guida_vista3", true).apply()
        apri(Dinamico.Guida)
      }
      principale.postDelayed({
        val misure = (fissi.map { it.first } + R.id.sfera).joinToString { id ->
          resources.getResourceEntryName(id) + "=" + (entita[id]?.tryGetComponent<com.meta.spatial.isdk.IsdkPanelDimensions>()?.dimensions ?: "?")
        }
        Log.i(Jarvis.TAG, "misure dei pannelli: $misure")
      }, 3000)
    }
    else principale.postDelayed({ disponiQuandoPronto(tentativi + 1) }, 150)
  }

  /** Prova dei gesti con mani finte (adb, --ez prova_gesti true): apre un pannello e fa girare il copione. */
  @Volatile private var provaGesti = false

  private fun avviaProvaGesti() {
    provaGesti = true
    apri(Dinamico.Esplora(""))
    principale.postDelayed({
      val prova = ProvaGesti(scene) { ordine.lastOrNull()?.let { entita[idDinamici[it]]?.posa()?.t } }
      gesti?.finte = { i -> prova.mano(i) }
      // il visore appoggiato sul tavolo perde il tracciamento e mette l'app in pausa (niente fotogrammi): nella prova
      // i gesti girano con un orologio loro, a ~70 al secondo
      val giro = object : Runnable {
        override fun run() {
          if (!provaGesti) return
          runCatching { gesti?.passo() }.onFailure { Log.e(Jarvis.TAG, "prova gesti", it) }
          principale.postDelayed(this, 14)
        }
      }
      principale.post(giro)
      principale.postDelayed({ gesti?.finte = null; provaGesti = false }, 34_000)
    }, 2000)
  }

  /** Prova di bacchetta e mouse con mani finte (adb, --ez prova_magia true), con un orologio suo come l'altra prova. */
  private fun avviaProvaMagia() {
    provaGesti = true
    principale.postDelayed({
      val prova = ProvaMagia(scene)
      gesti?.finte = { i -> prova.mano(i) }
      val giro = object : Runnable {
        override fun run() {
          if (!provaGesti) return
          runCatching { gesti?.passo() }.onFailure { Log.e(Jarvis.TAG, "prova magia", it) }
          principale.postDelayed(this, 14)
        }
      }
      principale.post(giro)
      principale.postDelayed({ strumenti?.mettiVia(); gesti?.finte = null; provaGesti = false }, 21_000)
    }, 2000)
  }

  /** Rimette tutto attorno a te; con [dimentica] (⟲ RIORDINA, scaccia) anche i pannelli che avevi spostato. */
  private fun riordina(dimentica: Boolean = true) {
    if (inCinema.value) { esciCinema(); return }
    spostatiDaTe.clear()
    for (id in nascostiNelCestino + raccolti) entita[id]?.setComponent(Visible(true))
    nascostiNelCestino.clear()
    raccolti.clear()
    ancora = Disposizione.sana(Disposizione.ancora(scene))
    val memoria = getSharedPreferences(DISPOSIZIONE, MODE_PRIVATE)
    // con le finestre ancorate, riordina (e "scaccia via") le riporta ai loro posti senza dimenticarli
    val dimentica = dimentica && !ancore.attive.value
    if (dimentica) { memoria.edit().clear().apply(); ultimaSalvata = "" }
    val salvata = if (dimentica) JSONObject() else runCatching { JSONObject(memoria.getString("fissi", "{}") ?: "{}") }
        .getOrDefault(JSONObject())
    aVentaglio()
    for ((id, posto, _) in fissi) entita[id]?.let { e ->
      val s = salvata.optJSONArray(resources.getResourceEntryName(id))
      if (s != null && s.length() >= 8) {
        fun f(i: Int) = s.getDouble(i).toFloat()
        val locale = Pose(Vector3(f(0), f(1), f(2)), com.meta.spatial.core.Quaternion(f(6), f(3), f(4), f(5)))
        Disposizione.posa(e, ancora.times(locale))
        e.setComponent(Scale(Vector3(f(7))))
        if (s.length() >= 10) e.tryGetComponent<com.meta.spatial.isdk.IsdkPanelDimensions>()?.let { d ->
          d.dimensions = Vector2(f(8), f(9)); e.setComponent(d)
        }
      } else {
        Disposizione.metti(scene, e, posto)
        e.setComponent(Scale(Vector3(1f)))
      }
    }
    if (dimentica && disposto) jarvis.mostraAvviso("Pannelli rimessi attorno a te")
    entita[R.id.schermo_pc]?.let { Disposizione.metti(scene, it, Posto(0f, impSchermo.value.distanza, 0f)) }
    entita[R.id.pannello_stato]?.let { Disposizione.metti(scene, it, Posto(0f, 0.75f, -0.75f)) }
    entita[R.id.sfera]?.let { e ->
      val s = salvata.optJSONArray("sfera")
      if (s != null && s.length() >= 8) {
        fun f(i: Int) = s.getDouble(i).toFloat()
        Disposizione.posa(e, ancora.times(Pose(Vector3(f(0), f(1), f(2)), com.meta.spatial.core.Quaternion(f(6), f(3), f(4), f(5)))))
        e.setComponent(Scale(Vector3(f(7))))
      } else { Disposizione.metti(scene, e, POSTO_SFERA); e.setComponent(Scale(Vector3(1f))) }
    }
    if (ancore.attive.value) {
      val testa = scene.getViewerPose().t
      for ((id, _, _) in fissi) entita[id]?.let { ancore.rimetti(resources.getResourceEntryName(id), it, testa) }
      entita[R.id.sfera]?.let { ancore.rimetti("sfera", it, testa) }
      entita[R.id.schermo_pc]?.let { ancore.rimetti("schermo", it, testa) }
      if (disposto) jarvis.mostraAvviso("📌 Finestre ancorate: rimesse ai loro posti")
    }
  }

  // ---------------------------------------------------------------- finestre ancorate
  private fun spazio(ancorate: Boolean) = if (ancorate) ReferenceSpace.STAGE else ReferenceSpace.LOCAL_FLOOR

  /** Le finestre aperte adesso, per riaprirle al prossimo avvio (dal più vecchio al più recente). */
  private fun descriviAperte(): org.json.JSONArray {
    val a = org.json.JSONArray()
    for (i in ordine) {
      val d = posti[i].value ?: continue
      if (d === schermoJpeg) continue                       // lo schermo in attesa di Moonlight: vale "pc" sotto
      val e = entita[idDinamici[i]] ?: continue
      val o = when (d) {
        is Dinamico.Esplora -> JSONObject().put("tipo", "esplora").put("percorso", d.percorso)
        is Dinamico.Visualizzatore -> d.voci.getOrNull(d.indice.intValue)?.let { JSONObject().put("tipo", "foto").put("voce", it) }
        is Dinamico.Finestra -> if (d.numero > 0) JSONObject().put("tipo", "schermo").put("numero", d.numero).put("nome", d.nome)
            else JSONObject().put("tipo", "finestra").put("titolo", d.nome)
        else -> null                                          // elenco, guida, impostazioni: no
      } ?: continue
      val posa = ancore.posaDi(e)
      ingrandite[i].value?.let { (p, s) ->
        for ((k, x) in floatArrayOf(p.t.x, p.t.y, p.t.z, p.q.x, p.q.y, p.q.z, p.q.w, s).withIndex()) posa.put(k, x.toDouble())
      }
      a.put(o.put("tuo", i in spostatiDaTe).put("posa", posa))
    }
    if (entita[R.id.schermo_pc]?.visibile() == true || streamingChiesto) a.put(JSONObject().put("tipo", "pc"))
    return a
  }

  /** All'avvio, con le finestre ancorate: riapre quelle dell'ultima volta (le finestre del PC si cercano per titolo). */
  private fun ripristina() {
    val elenco = ancore.aperte()
    if (elenco.length() == 0) { ripristinate = true; return }
    thread(name = "ripristina") {
      val limite = System.currentTimeMillis() + 20_000
      while (!jarvis.jarvisOk.value && System.currentTimeMillis() < limite) Thread.sleep(300)
      val finestre = runCatching { jarvis.get("/jarvis/finestre").optJSONArray("finestre") }.getOrNull()
      var n = 0
      for (k in 0 until elenco.length()) {
        val o = elenco.optJSONObject(k) ?: continue
        val posa = if (o.optBoolean("tuo")) o.optJSONArray("posa") else null
        val d = when (o.optString("tipo")) {
          "esplora" -> Dinamico.Esplora(o.optString("percorso")) as Dinamico?
          "foto" -> o.optJSONObject("voce")?.let { Dinamico.Visualizzatore(listOf(it), 0) }
          "schermo" -> Dinamico.Finestra(0, o.optString("nome"), o.optInt("numero", 1))
          "finestra" -> {
            val titolo = o.optString("titolo")
            val trovata = finestre?.let { f ->
              (0 until f.length()).map { f.getJSONObject(it) }.let { l ->
                l.firstOrNull { it.optString("titolo") == titolo }
                    ?: l.firstOrNull { titolo.length >= 6 && it.optString("titolo").startsWith(titolo.take(20)) }
              }
            }
            if (trovata == null) Log.i(Jarvis.TAG, "ancore: la finestra «$titolo» non è più aperta sul PC")
            trovata?.let { Dinamico.Finestra(it.optLong("hwnd"), it.optString("titolo")) }
          }
          "pc" -> { principale.post { mostraSchermo() }; n++; null }
          else -> null
        } ?: continue
        apri(d, posa)
        n++
      }
      Log.i(Jarvis.TAG, "ancore: riaperte $n finestre")
      if (n > 0) jarvis.mostraAvviso("📌 Riaperte $n finestre dove le avevi lasciate")
      principale.postDelayed({ ripristinate = true }, 2000)
    }
  }

  private fun chiaveDinamico(d: Dinamico) = "finestra:" + d::class.simpleName +
      if (d is Dinamico.Finestra) (if (d.numero > 0) ":schermo${d.numero}" else ":" + d.nome.take(40)) else ""

  /** Salva dove sono adesso: fissi, Jarvis, schermo del PC e le finestre aperte che hai spostato. */
  private fun salvaAncore(tutto: Boolean = false) {
    if (inCinema.value || raccolti.isNotEmpty() || parcheggiati.isNotEmpty()) return
    for ((id, _, _) in fissi) entita[id]?.takeIf { it.visibile() }?.let { ancore.ricorda(resources.getResourceEntryName(id), it) }
    entita[R.id.sfera]?.let { ancore.ricorda("sfera", it) }
    entita[R.id.schermo_pc]?.takeIf { it.visibile() }?.let { ancore.ricorda("schermo", it) }
    for (i in ordine) {
      val d = posti[i].value ?: continue
      if (ingrandite[i].value != null) continue
      val e = entita[idDinamici[i]]?.takeIf { it.visibile() } ?: continue
      val da = messi[i]
      // quelle dove le ha messe il ventaglio non contano: solo quelle che hai spostato tu
      if (tutto || (da != null && (e.posa().t - da).length() > 0.06f)) {
        ancore.ricorda(chiaveDinamico(d), e)
        spostatiDaTe.add(i)
      }
    }
    if (ripristinate) ancore.salvaAperte(descriviAperte())
    ancore.scrivi()
  }

  /** 📌 nel dock: accende o spegne l'ancoraggio senza che le finestre saltino (lo spazio di riferimento cambia). */
  private fun cambiaAncore() {
    principale.post {
      val accese = !ancore.attive.value
      strumenti?.mettiVia()
      val prima = Disposizione.sana(scene.getViewerPose())
      scene.setReferenceSpace(spazio(accese))
      ancore.accendi(accese)
      principale.postDelayed({
        // la testa è ferma: la differenza fra la sua posa di prima e di adesso è il cambio di spazio
        val passaggio = Disposizione.sana(scene.getViewerPose()).removePitchAndRoll()
            .times(prima.removePitchAndRoll().inverse())
        val tutti = fissi.map { it.first } + idDinamici + listOf(R.id.schermo_pc, R.id.barra_schermo, R.id.sfera)
        for (id in tutti) entita[id]?.let { e -> Disposizione.posa(e, passaggio.times(e.posa())) }
        ancora = Disposizione.sana(Disposizione.ancora(scene))
        testaPrima = null
        messi.clear()
        if (accese) {
          ancore.svuota()
          ripristinate = true
          salvaAncore(tutto = true)
          jarvis.mostraAvviso("📌 Finestre ancorate alla stanza: spostale dove vuoi, me lo ricordo")
        } else {
          ultimaSalvata = ""
          salvaDisposizione()
          jarvis.mostraAvviso("Finestre libere: tornano a seguirti")
        }
        Log.i(Jarvis.TAG, "ancore: " + if (accese) "accese" else "spente")
      }, 400)
    }
  }

  // ---------------------------------------------------------------- pannelli dinamici (apriDinamico in xr.js)
  private fun apri(d: Dinamico, posa: org.json.JSONArray? = null) = principale.post {
    Log.i(Jarvis.TAG, "apro nel visore: ${d::class.simpleName}")
    val libero = posti.indexOfFirst { it.value == null }
    val i = if (libero >= 0) libero else ordine.removeFirst()   // pieni: si chiude il più vecchio
    ordine.remove(i)
    ordine.addLast(i)
    posti[i].value = d
    ridotte.remove(i)
    ingrandite[i].value = null
    spostatiDaTe.remove(i)
    if (posa != null) spostatiDaTe.add(i)                     // riaperta al posto dove l'avevi messa
    entita[idDinamici[i]]?.setComponent(Visible(true))
    aVentaglio()
    if (posa != null) entita[idDinamici[i]]?.let { ancore.applica(it, posa); messi[i] = it.posa().t }
    entita[idDinamici[i]]?.let { compari(it) }
    Suoni.bip(780f, 0.08f, 0.05f)
  }

  /**
   * Un pannello che compare cresce in 0,25 s fino alla sua misura (come la "comparsa" di Jarvis XR) invece di
   * spuntare di colpo. [ritardo] per farli entrare uno dopo l'altro.
   */
  private fun compari(e: Entity, ritardo: Long = 0) {
    val finale = e.scala().x
    e.setComponent(Scale(Vector3(finale * 0.05f)))
    val inizio = android.os.SystemClock.uptimeMillis() + ritardo
    principale.postAtTime(object : Runnable {
      override fun run() {
        val t = ((android.os.SystemClock.uptimeMillis() - inizio) / 250f).coerceIn(0f, 1f)
        val f = 1f - (1f - t) * (1f - t) * (1f - t)          // esce piano
        e.setComponent(Scale(Vector3(finale * (0.05f + 0.95f * f))))
        if (t < 1f) principale.postDelayed(this, 16)
      }
    }, inizio)
  }

  private fun chiudiDinamico(i: Int) = principale.post {
    if (inCinema.value && sorgenteCinema.intValue == i) esciCinemaOra()
    ridotte.remove(i)
    ingrandite[i].value?.let { (_, s) -> entita[idDinamici[i]]?.setComponent(Scale(Vector3(s))) }
    ingrandite[i].value = null
    posti[i].value = null
    ordine.remove(i)
    entita[idDinamici[i]]?.setComponent(Visible(false))
    aVentaglio()
  }

  /**
   * ‒ in testata: la finestra si rimpicciolisce verso il basso e va nel dock come icona (▣ col suo nome); un tocco o un
   * clic del mouse sull'icona la riporta dov'era. Le altre finestre si rimettono a ventaglio.
   */
  private fun riduciDinamico(i: Int) = principale.post {
    val e = entita[idDinamici[i]] ?: return@post
    if (posti[i].value == null || i in ridotte) return@post
    if (inCinema.value && sorgenteCinema.intValue == i) esciCinemaOra()
    val da = e.posa()
    val scala = e.scala().x
    ridotte.add(i)
    Suoni.bip(520f, 0.07f, 0.04f)
    anima(e, Pose(da.t - Vector3(0f, 0.35f, 0f), da.q), scala * 0.05f, 200) {
      e.setComponent(Visible(false))
      Disposizione.posa(e, da)
      e.setComponent(Scale(Vector3(scala)))
      aVentaglio()
    }
  }

  private fun riapriRidotta(i: Int) = principale.post {
    if (!ridotte.remove(i)) return@post
    val e = entita[idDinamici[i]] ?: return@post
    ordine.remove(i); ordine.addLast(i)                      // torna la più recente: davanti a te
    e.setComponent(Visible(true))
    aVentaglio()
    compari(e)
    Suoni.bip(780f, 0.08f, 0.05f)
  }

  /**
   * ☐ in testata: la finestra viene grande davanti a te (1,1 m, una volta e mezza); ❐ la rimette dov'era e com'era.
   * Ingrandita non si salva fra le ancore (si ricorda il posto di prima).
   */
  private fun ingrandisciDinamico(i: Int) = principale.post {
    val e = entita[idDinamici[i]] ?: return@post
    if (inCinema.value && sorgenteCinema.intValue == i) return@post
    val prima = ingrandite[i].value
    if (prima == null) {
      ingrandite[i].value = e.posa() to e.scala().x
      if (i !in spostatiDaTe) eraNelVentaglio.add(i)
      val dove = Disposizione.posa(scene, Posto(0f, 1.1f, 0.0f))
      ordine.remove(i); ordine.addLast(i)
      spostatiDaTe.add(i)
      anima(e, dove, 1.45f, 220)
    } else {
      ingrandite[i].value = null
      if (eraNelVentaglio.remove(i)) spostatiDaTe.remove(i)
      anima(e, prima.first, prima.second, 220) { messi[i] = e.posa().t }
    }
    Suoni.bip(900f, 0.05f, 0.04f)
  }

  /** Porta un pannello a [verso] e [scala] in [ms] millisecondi, con una frenata alla fine. */
  private fun anima(e: Entity, verso: Pose, scala: Float, ms: Long, fatto: () -> Unit = {}) {
    val da = e.posa()
    val daScala = e.scala().x
    val inizio = android.os.SystemClock.uptimeMillis()
    principale.post(object : Runnable {
      override fun run() {
        val t = ((android.os.SystemClock.uptimeMillis() - inizio) / ms.toFloat()).coerceIn(0f, 1f)
        val f = 1f - (1f - t) * (1f - t) * (1f - t)
        val q = if (t >= 1f) verso.q else slerp(da.q, verso.q, f)
        Disposizione.posa(e, Pose(da.t + (verso.t - da.t) * f, q))
        e.setComponent(Scale(Vector3(daScala + (scala - daScala) * f)))
        if (t < 1f) principale.postDelayed(this, 16) else fatto()
      }
    })
  }

  private fun slerp(a: Quaternion, b0: Quaternion, t: Float): Quaternion {
    var b = b0
    var c = a.w * b.w + a.x * b.x + a.y * b.y + a.z * b.z
    if (c < 0f) { b = Quaternion(-b.w, -b.x, -b.y, -b.z); c = -c }
    // abbastanza vicini: basta la media normalizzata
    val w = a.w + (b.w - a.w) * t
    val x = a.x + (b.x - a.x) * t
    val y = a.y + (b.y - a.y) * t
    val z = a.z + (b.z - a.z) * t
    val l = kotlin.math.sqrt(w * w + x * x + y * y + z * z).coerceAtLeast(1e-6f)
    return Quaternion(w / l, x / l, y / l, z / l)
  }

  private fun chiudiDinamici() = principale.post { for (i in posti.indices) if (posti[i].value != null) chiudiDinamico(i) }

  /**
   * Il più recente davanti agli occhi (0,95 m, un po' più vicino della fila dei fissi: è quello che stai guardando), gli
   * altri in fila su una "mensola" sopra la fila dei fissi, più piccoli e senza toccarsi (prima andavano a ±60° e ±92°,
   * sopra telemetria e app). Sfoglia o prendili per riportarli davanti.
   */
  private fun aVentaglio() {
    val mensola = listOf(-25f, 25f, -50f, 50f)
    ordine.reversed().filter { it !in ridotte }.forEachIndexed { k, i ->
      if (i in spostatiDaTe || (inCinema.value && sorgenteCinema.intValue == i)) return@forEachIndexed
      val e = entita[idDinamici[i]] ?: return@forEachIndexed
      val d = posti[i].value
      if (ancore.attive.value && d != null && ancore.rimetti(chiaveDinamico(d), e, scene.getViewerPose().t)) {
        messi[i] = e.posa().t
        return@forEachIndexed
      }
      if (k == 0) {
        Disposizione.metti(scene, e, Posto(0f, 0.95f, 0.02f))
        e.setComponent(Scale(Vector3(0.85f)))
      } else {
        Disposizione.metti(scene, e, Posto(mensola.getOrElse(k - 1) { 0f }, 1.45f, 0.66f))
        e.setComponent(Scale(Vector3(0.55f)))
      }
      messi[i] = e.posa().t
    }
  }

  /** Jarvis apre cose nel visore a voce (eventoVisore in xr.js). */
  private fun eventoVisore(v: JSONObject) {
    Log.i(Jarvis.TAG, "evento visore: $v")
    when (v.optString("cosa")) {
      "cartella" -> apri(Dinamico.Esplora(v.optString("percorso")))
      "file_radici" -> apri(Dinamico.Esplora(""))
      "file" -> {
        val voce = JSONObject().put("percorso", v.optString("percorso")).put("tipo", v.optString("tipo"))
            .put("nome", v.optString("percorso").substringAfterLast('\\').substringAfterLast('/'))
        if (v.optString("tipo") == "immagine") thread {
          // con le altre foto della stessa cartella, da sfogliare
          val cartella = v.optString("percorso").replace(Regex("[\\\\/][^\\\\/]*$"), "")
          val foto = runCatching {
            val d = jarvis.get("/jarvis/file/elenco?percorso=" + java.net.URLEncoder.encode(cartella, "UTF-8"))
            val voci = d.optJSONArray("voci") ?: org.json.JSONArray()
            (0 until voci.length()).map { voci.getJSONObject(it) }.filter { it.optString("tipo") == "immagine" }
          }.getOrDefault(emptyList())
          val i = foto.indexOfFirst { it.optString("percorso") == v.optString("percorso") }
          apri(if (i >= 0) Dinamico.Visualizzatore(foto, i) else Dinamico.Visualizzatore(listOf(voce), 0))
        } else apri(Dinamico.Visualizzatore(listOf(voce), 0))
      }
      "finestra" -> apri(Dinamico.Finestra(v.optLong("hwnd"), v.optString("titolo")))
      "schermo" -> mostraSchermo()
      "finestre" -> apri(Dinamico.Finestre)
      "chiudi" -> chiudiDinamici()
    }
  }

  /**
   * Il pannello dello schermo del PC, creato con le impostazioni attuali: piatto o curvo (come le finestre di Meta),
   * grandezza, 2D o 3D (fianco a fianco / sopra e sotto), risoluzione. Si ricrea quando cambiano; il decoder di
   * Moonlight disegna direttamente sulla sua Surface (compositore).
   */
  private fun creaSchermo() {
    val im = impSchermo.value
    entita.remove(R.id.schermo_pc)?.let { runCatching { it.destroy() } }
    if (idPannelloSchermo != 0) {
      panelRegistrations.remove(idPannelloSchermo)
      runCatching { systemManager.findSystem<com.meta.spatial.toolkit.PanelCreationSystem>().panelCreator.remove(idPannelloSchermo) }
    }
    superficie.clear()
    val id = android.view.View.generateViewId()
    idPannelloSchermo = id
    registerPanel(VideoSurfacePanelRegistration(
        id,
        surfaceConsumer = { _, s -> superficie.offer(s) },
        settingsCreator = {
          MediaPanelSettings(
              shape = if (im.curvo) com.meta.spatial.toolkit.CylinderShapeOptions(radius = im.distanza, width = im.metri, height = im.altezzaMetri)
                  else QuadShapeOptions(width = im.metri, height = im.altezzaMetri),
              // 2D → 3D: il pannello riceve i due occhi fianco a fianco, ognuno alla risoluzione piena
              display = PixelDisplayOptions(width = if (im.stereo == "3d") im.larghezza * 2 else im.larghezza, height = im.altezza),
              rendering = MediaPanelRenderOptions(stereoMode = when (im.stereo) {
                "sbs", "3d" -> com.meta.spatial.runtime.StereoMode.LeftRight
                "tab" -> com.meta.spatial.runtime.StereoMode.UpDown
                else -> com.meta.spatial.runtime.StereoMode.None
              }),
              style = PanelStyleOptions(themeResourceId = R.style.PannelloTrasparente),
          )
        },
    ))
    val e = Entity.create(listOf(Panel(id), Transform(Pose()), *presa(im.metri to im.altezzaMetri), Visible(false)))
    entita[R.id.schermo_pc] = e
    Cinema.agganciaInput(systemManager, e, im.larghezza, im.altezza, { streaming.conn }) { r -> principale.postDelayed(r, 500) }
    Log.i(Jarvis.TAG, "schermo del PC: ${im.larghezza}x${im.altezza} ${im.fps} fps, ${im.metri} m a ${im.distanza} m, " +
        (if (im.curvo) "curvo" else "piatto") + ", ${im.stereo}")
  }

  /** Nuove impostazioni dello schermo: si salvano, lo schermo si ricrea e lo streaming riparte (se era acceso). */
  private fun applicaImpostazioni(nuove: it.rikyr.jarvisxr.streaming.ImpostazioniSchermo) = principale.post {
    val vecchie = impSchermo.value
    if (nuove == vecchie) return@post
    nuove.salva(this)
    impSchermo.value = nuove
    val acceso = moonlightAttivo || streamingChiesto
    val flusso = nuove.copy(metri = vecchie.metri, distanza = vecchie.distanza, curvo = vecchie.curvo, stereo = vecchie.stereo) != vecchie
    val eraCinema = inCinema.value && sorgenteCinema.intValue == SCHERMO
    if (eraCinema) esciCinemaOra()
    moonlightAttivo = false
    streamingChiesto = false
    thread(name = "riavvio") {
      // risoluzione, fps, codec...: la sessione su Apollo va chiusa, se no riprenderebbe con i valori vecchi
      if (acceso) { if (flusso) streaming.chiudiSessione() else streaming.ferma() }
      stereo3d?.ferma()
      stereo3d = null
      principale.post {
        creaSchermo()
        jarvis.mostraAvviso("Schermo del PC: impostazioni nuove")
        if (acceso) mostraSchermo()
      }
    }
  }

  /** Lo schermo del PC = Moonlight dentro l'ambiente: si mostra il pannello e, la prima volta, parte lo streaming. */
  /**
   * Il desktop del PC. Come in Jarvis XR si apre subito la diretta dello schermo (sempre disponibile); intanto si
   * prova Moonlight (Apollo): appena è in diretta prende il posto della diretta JPEG, a refresh pieno.
   */
  private fun mostraSchermo() = principale.post {
    if (moonlightAttivo) { mostraMoonlight(); return@post }
    val gia = schermoJpeg?.takeIf { f -> posti.any { it.value === f } }
    if (gia == null) {
      val f = Dinamico.Finestra(0, "Schermo del PC", 1)
      f.nota.value = statoStreaming.value.takeIf { streamingChiesto } ?: "Collego Moonlight per il refresh pieno…"
      schermoJpeg = f
      apri(f)
    }
    if (!streamingChiesto) {
      streamingChiesto = true
      thread(name = "streaming") { collegaEAvvia() }
    }
  }

  private fun mostraMoonlight() {
    val im = impSchermo.value
    parcheggia()
    var ancorato = false
    entita[R.id.schermo_pc]?.let {
      Disposizione.metti(scene, it, Posto(0f, im.distanza, 0f))
      it.setComponent(Scale(Vector3(1f)))
      ancorato = ancore.attive.value && ancore.rimetti("schermo", it, scene.getViewerPose().t)
      it.setComponent(Visible(true))
      compari(it)
    }
    entita[R.id.barra_schermo]?.let {
      val schermo = entita[R.id.schermo_pc]
      if (ancorato && schermo != null) {
        // la barra sotto lo schermo, ovunque l'hai ancorato
        val p = schermo.posa()
        val verso = p.q.times(Vector3(0f, 0f, 1f))
        val pos = p.t - Vector3(0f, im.altezzaMetri * schermo.scala().x / 2f + 0.12f, 0f) - verso * 0.12f
        Disposizione.posa(it, Pose(pos, p.q))
      } else Disposizione.metti(scene, it, postoBarra(im.distanza, im.altezzaMetri))
      it.setComponent(Visible(true))
    }
    // la diretta JPEG non serve più: si chiude
    schermoJpeg?.let { f -> posti.indexOfFirst { it.value === f }.takeIf { it >= 0 }?.let { chiudiDinamico(it) } }
    schermoJpeg = null
  }

  /** Prova del 2D → 3D da adb (--ez prova_3d true), senza Apollo: immagini di prova nel decoder finto per 8 s. */
  private fun provaStereo() {
    // uscita in un ImageReader nostro (col visore sul tavolo l'app è in pausa e il pannello non consuma fotogrammi);
    // un fotogramma a metà prova si salva in files/prova3d.png per controllare che i due occhi siano diversi
    val lettore = android.media.ImageReader.newInstance(2560, 720, android.graphics.PixelFormat.RGBA_8888, 3)
    var salvato = false
    val inizio = System.currentTimeMillis()
    val filoLettore = android.os.HandlerThread("prova-3d-lettore").apply { start() }
    lettore.setOnImageAvailableListener({ r ->
      val img = r.acquireLatestImage() ?: return@setOnImageAvailableListener
      if (!salvato && System.currentTimeMillis() - inizio > 5000) {
        salvato = true
        val piano = img.planes[0]
        val bmp = android.graphics.Bitmap.createBitmap(piano.rowStride / 4, 720, android.graphics.Bitmap.Config.ARGB_8888)
        bmp.copyPixelsFromBuffer(piano.buffer)
        java.io.File(filesDir, "prova3d.png").outputStream().use { bmp.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
        Log.i(Jarvis.TAG, "prova 3D: fotogramma salvato")
      }
      img.close()
    }, android.os.Handler(filoLettore.looper))
    // --ez prova_immagine true: solo comandi immagine (bianco e nero, più contrasto), un occhio
    val soloImmagine = intent?.getBooleanExtra("prova_immagine", false) == true
    val st = Stereo3D(this, lettore.surface, 1280, 720, immagine = if (soloImmagine) Stereo3D.Immagine(10, 130, 100, 0) else Stereo3D.Immagine(),
        mono = soloImmagine)
    if (!st.avvia()) { Log.w(Jarvis.TAG, "prova 3D: non avviato"); return }
    val p = android.graphics.Paint().apply { isAntiAlias = true }
    val fine = System.currentTimeMillis() + 8000
    var k = 0
    while (System.currentTimeMillis() < fine) {
      val c = runCatching { st.ingresso.lockHardwareCanvas() }.getOrNull() ?: break
      c.drawColor(android.graphics.Color.rgb(40, 60, 90))
      p.color = android.graphics.Color.rgb(200, 180, 120); c.drawRect(0f, 500f, 1280f, 720f, p)          // pavimento
      p.color = android.graphics.Color.rgb(220, 60, 60); c.drawCircle(300f + (k * 7) % 700, 380f, 140f, p) // oggetto vicino
      p.color = android.graphics.Color.rgb(90, 200, 120); c.drawRect(900f, 150f, 1100f, 480f, p)
      st.ingresso.unlockCanvasAndPost(c)
      k++
      Thread.sleep(33)
    }
    Thread.sleep(500)
    st.ferma()
    Thread.sleep(300)
    lettore.close()
    filoLettore.quitSafely()
    Log.i(Jarvis.TAG, "prova 3D: finita ($k immagini mandate)")
  }

  /** La barra sotto lo schermo, un po' più vicina a te. */
  private fun postoBarra(distanza: Float, altezza: Float) =
      Posto(0f, (distanza * 0.75f).coerceIn(0.8f, 2.2f), -((altezza / 2f + 0.12f) * 0.75f).coerceAtMost(0.75f))

  /**
   * Lo schermo del PC va in primo piano: i pannelli che stanno davanti (entro 55° dallo sguardo, più quelli che stanno
   * dove vanno a finire) si spostano di lato, a partire da 58°, uno accanto all'altro senza toccarsi (prima si
   * ammucchiavano ogni 14°), un po' più piccoli; la fila bassa (dock, media) resta bassa. Tornano al loro posto e alla
   * loro grandezza quando chiudi lo schermo. Puoi sempre riportarne uno davanti prendendolo.
   */
  private fun parcheggia() {
    if (parcheggiati.isNotEmpty() || ancore.attive.value) return      // le ancorate non si spostano
    val testa = scene.getViewerPose().t
    val sguardo = Disposizione.imbardata(scene)
    class Da(val id: Int, val e: Entity, val ang: Float, val dist: Float, val basso: Boolean)
    val candidati = (fissi.map { it.first } + idDinamici).mapNotNull { id ->
      val e = entita[id]?.takeIf { it.visibile() } ?: return@mapNotNull null
      val rel = e.posa().t - testa
      var ang = Math.atan2(rel.x.toDouble(), -rel.z.toDouble()).toFloat() - sguardo
      while (ang > Math.PI) ang -= (2 * Math.PI).toFloat()
      while (ang < -Math.PI) ang += (2 * Math.PI).toFloat()
      val gradi = Math.toDegrees(ang.toDouble()).toFloat()
      if (Math.abs(gradi) > 100f) null
      else Da(id, e, gradi, Math.hypot(rel.x.toDouble(), rel.z.toDouble()).toFloat().coerceAtLeast(0.8f), rel.y < -0.35f)
    }
    // si sposta chi è davanti; chi sta già di lato si sposta solo se è tra 55° e 100° (ci finiscono gli altri)
    if (candidati.none { Math.abs(it.ang) <= 55f }) return
    for (destra in listOf(true, false)) for (basso in listOf(false, true)) {
      var cursore = 58f
      for (d in candidati.filter { (it.ang >= 0f) == destra && it.basso == basso }.sortedBy { Math.abs(it.ang) }) {
        val larghezza = (d.e.tryGetComponent<com.meta.spatial.isdk.IsdkPanelDimensions>()?.dimensions?.x ?: 0.6f) *
            d.e.scala().x * 0.8f
        val ampiezza = Math.toDegrees(2 * Math.atan((larghezza / 2f / d.dist).toDouble())).toFloat()
        val centro = cursore + ampiezza / 2f
        cursore += ampiezza + 4f
        val nuovo = sguardo + Math.toRadians(((if (destra) 1 else -1) * centro).toDouble()).toFloat()
        val p = d.e.posa()
        val pos = Vector3(testa.x + Math.sin(nuovo.toDouble()).toFloat() * d.dist, p.t.y,
            testa.z - Math.cos(nuovo.toDouble()).toFloat() * d.dist)
        parcheggiati[d.id] = p to d.e.scala()
        Disposizione.posa(d.e, Pose(pos, com.meta.spatial.core.Quaternion.lookRotationAroundY(pos - testa)))
        d.e.setComponent(Scale(d.e.scala() * 0.8f))
      }
    }
  }

  private fun riporta() {
    for ((id, ps) in parcheggiati) entita[id]?.let { Disposizione.posa(it, ps.first); it.setComponent(Scale(ps.second)) }
    parcheggiati.clear()
  }

  private fun notaSchermo(testo: String) {
    statoStreaming.value = testo
    principale.post { schermoJpeg?.nota?.value = testo }
  }

  /** Jarvis vuole guardare (l'utente ha già detto sì): una foto dalla passthrough, mandata al PC. */
  private fun scattaFoto(id: String) {
    jarvis.mostraAvviso("📷 Jarvis guarda con la telecamera del visore")
    thread(name = "foto") {
      val (jpeg, errore) = try {
        it.rikyr.jarvisxr.jarvis.Fotocamera.scatta(this) to null
      } catch (e: Exception) {
        Log.w(Jarvis.TAG, "foto non riuscita", e)
        ByteArray(0) to (e.message ?: e.toString())
      }
      val percorso = "/jarvis/telecamera?id=" + java.net.URLEncoder.encode(id, "UTF-8") +
          (errore?.let { "&errore=" + java.net.URLEncoder.encode(it, "UTF-8") } ?: "")
      runCatching { jarvis.postBinario(percorso, jpeg, "image/jpeg") }.onFailure { Log.w(Jarvis.TAG, "foto non mandata: ${it.message}") }
      Log.i(Jarvis.TAG, "foto per Jarvis: ${jpeg.size / 1024} KB" + (errore?.let { " (errore: $it)" } ?: ""))
    }
  }

  private fun chiudiSchermo() = principale.post {
    if (inCinema.value && sorgenteCinema.intValue == SCHERMO) esciCinemaOra()
    thread { streaming.chiudiSessione(); stereo3d?.ferma(); stereo3d = null }   // anche su Apollo: se no il monitor del PC resta nero
    streamingChiesto = false
    moonlightAttivo = false
    entita[R.id.schermo_pc]?.setComponent(Visible(false))
    entita[R.id.barra_schermo]?.setComponent(Visible(false))
    Cinema.mouseDelPc.value = false      // la prossima volta lo schermo riparte con le mani
    riporta()
  }

  // ---------------------------------------------------------------- cinema (come cinema in xr.js)
  // La sorgente è lo schermo del PC (Moonlight) o un pannello dinamico (un video, una finestra del PC in diretta), che
  // va grande davanti a te; gli altri pannelli spariscono e la stanza si oscura. Conferme e avvisi restano.
  private fun entraCinema(sorgente: Int = SCHERMO) = principale.post { entraCinemaOra(sorgente) }

  private fun entraCinemaOra(sorgente: Int) {
    if (inCinema.value && sorgenteCinema.intValue == sorgente) return
    if (inCinema.value) esciCinemaOra()
    inCinema.value = true
    sorgenteCinema.intValue = sorgente
    nascostiDalCinema.clear()
    val schermo = if (sorgente == SCHERMO) R.id.schermo_pc else idDinamici[sorgente]
    val daNascondere = (fissi.map { it.first } + idDinamici + R.id.pannello_stato + R.id.schermo_pc).filter { it != schermo }
    for (id in daNascondere) {
      val e = entita[id] ?: continue
      if (e.visibile()) { nascostiDalCinema.add(id); e.setComponent(Visible(false)) }
    }
    // lo schermo grande lontano come al cinema (3 m, ~1,9 volte); un pannello dinamico (1 m) diventa largo 3,6 m
    entita[schermo]?.let {
      Disposizione.metti(scene, it, POSTO_CINEMA)
      it.setComponent(Scale(Vector3(if (sorgente == SCHERMO) SCALA_CINEMA_PC else SCALA_CINEMA)))
      it.setComponent(Visible(true))
    }
    entita[R.id.barra_schermo]?.let { Disposizione.metti(scene, it, POSTO_BARRA); it.setComponent(Visible(true)) }
    Cinema.luce(scene, Cinema.LUCI[luce.intValue])
    Cinema.cupola(scene, Cinema.BUIO[luce.intValue])
  }

  private fun esciCinema() = principale.post { esciCinemaOra() }

  private fun esciCinemaOra() {
    if (!inCinema.value) return
    inCinema.value = false
    val sorgente = sorgenteCinema.intValue
    sorgenteCinema.intValue = SCHERMO
    for (id in nascostiDalCinema) entita[id]?.setComponent(Visible(true))
    nascostiDalCinema.clear()
    if (sorgente != SCHERMO) {
      spostatiDaTe.remove(sorgente)
      aVentaglio()   // il pannello torna al suo posto e alla sua misura
      if (entita[R.id.schermo_pc]?.visibile() != true) entita[R.id.barra_schermo]?.setComponent(Visible(false))
    }
    else entita[R.id.schermo_pc]?.let { e ->
      // lo schermo del PC torna davanti a te, alla sua grandezza
      val im = impSchermo.value
      Disposizione.metti(scene, e, Posto(0f, im.distanza, 0f))
      e.setComponent(Scale(Vector3(1f)))
      if (ancore.attive.value) ancore.rimetti("schermo", e, scene.getViewerPose().t)
      entita[R.id.barra_schermo]?.let { Disposizione.metti(scene, it, postoBarra(im.distanza, im.altezzaMetri)) }
    }
    Cinema.luce(scene, 1f)
    Cinema.cupola(scene, 0f)
  }

  /** Il nome di quello che c'è nel cinema, per la barra. */
  private fun nomeCinema(): String {
    val i = sorgenteCinema.intValue
    if (!inCinema.value || i == SCHERMO) return statoStreaming.value
    return when (val d = posti.getOrNull(i)?.value) {
      is Dinamico.Visualizzatore -> d.voci.getOrNull(d.indice.intValue)?.optString("nome") ?: "Video"
      is Dinamico.Finestra -> d.nome
      else -> ""
    }
  }

  private fun cambiaLuce() = principale.post {
    luce.intValue = (luce.intValue + 1) % Cinema.LUCI.size
    if (inCinema.value) {
      Cinema.luce(scene, Cinema.LUCI[luce.intValue])
      Cinema.cupola(scene, Cinema.BUIO[luce.intValue])
    }
  }

  /** Conferme e avvisi: compaiono davanti agli occhi quando servono (come mostraConferma/avviso in xr.js). */
  @Volatile private var scenaViva = false

  private val sorveglia: Runnable = object : Runnable {
    override fun run() {
      if (!scenaViva) return                       // scena chiusa: si ferma (riparte da onSceneReady)
      if (inPrimoPiano) {
        try { sorvegliaOra() } catch (e: Throwable) { Log.w(Jarvis.TAG, "sorveglia: ${e.message}") }
      }
      principale.postDelayed(this, 120)
    }
  }

  /** Ogni 120 ms, solo con l'app davanti (a visore tolto la scena non c'è e chiedere la testa fa chiudere l'app). */
  private var mouseVeroVisto = Double.NaN

  private fun sorvegliaOra() {
    run {
      seguiTesta()
      // mouse vero del PC mosso mentre lo schermo è aperto: le mani smettono di muovere il cursore
      val mv = jarvis.pc_stato.value.optDouble("mouse_vero", Double.NaN)
      if (!mv.isNaN() && mv != mouseVeroVisto) {
        val prima = mouseVeroVisto
        mouseVeroVisto = mv
        if (!prima.isNaN() && moonlightAttivo && entita[R.id.schermo_pc]?.visibile() == true) Cinema.usaMouseDelPc(true)
      }
      Cinema.seguiTesta(scene)
      // la sfera resta dov'è ma si gira sempre verso di te
      entita[R.id.sfera]?.let { e ->
        val p = e.posa()
        if (Disposizione.testaPronta(scene)) Disposizione.posa(e, Disposizione.versoTesta(scene, p.t))
      }
      val k = jarvis.conferma.value
      val id = k?.optString("id")
      if (id != confermaMostrata) {
        confermaMostrata = id
        entita[R.id.conferma]?.let { e ->
          if (k != null) {
            strumenti?.mettiVia()
            confermaAperta = System.currentTimeMillis()
            Disposizione.metti(scene, e, Posto(0f, 0.55f, -0.08f))
          }
          e.setComponent(Visible(k != null))
        }
      }
      val codice = jarvis.codiceAbbinamento.value != null
      entita[R.id.pannello_stato]?.let { e ->
        if (codice != (e.visibile())) {
          if (codice) Disposizione.metti(scene, e, Posto(0f, 0.75f, -0.2f))
          e.setComponent(Visible(codice))
        }
      }
      val a = jarvis.avviso.value
      entita[R.id.avviso]?.let { e ->
        if (a != null && a.second != avvisoMostrato) {
          avvisoMostrato = a.second
          Disposizione.metti(scene, e, Posto(0f, 0.9f, 0.3f))
          e.setComponent(Visible(true))
        } else if (a != null && System.currentTimeMillis() - a.second > 4000) {
          jarvis.avviso.value = null
          e.setComponent(Visible(false))
        }
      }
    }
  }

  // ---------------------------------------------------------------- Jarvis
  private fun collegaJarvis() {
    while (true) {
      try {
        if (!jarvis.trovaPc()) {
          jarvis.mostraAvviso("Cerco il PC in rete…")
          Thread.sleep(3000)
          continue
        }
        if (jarvis.abbina()) break
        jarvis.mostraAvviso("Collegamento rifiutato: riprovo")
      } catch (e: Exception) {
        Log.i(Jarvis.TAG, "Jarvis non raggiungibile: ${e.message}")
      }
      Thread.sleep(5000)
    }
    Log.i(Jarvis.TAG, "collegato a Jarvis")
    jarvis.avviaFlussi()
    if (inPrimoPiano) {
      jarvis.manda("/jarvis/visore/sessione", JSONObject().put("immersivo", true))
      voce.avviaAltoparlante()
      aggiornaAscolto()
    }
  }

  // ---------------------------------------------------------------- streaming del PC
  private fun collegaEAvvia() {
    try {
      notaSchermo("Collego Moonlight (Apollo)…")
      if (!streaming.abbinato()) {
        val pin = StreamingPc.pin()
        notaSchermo("Per il refresh pieno abbina Apollo: sul PC Apollo › PIN › $pin")
        Log.i(StreamingPc.TAG, "PIN per Apollo: $pin")
        if (!streaming.abbina(pin)) {
          notaSchermo("Moonlight non abbinato: diretta normale (riprova riaprendo lo schermo)")
          streamingChiesto = false
          return
        }
      }
      val app = streaming.app()
      val desktop = app.firstOrNull { it.appName.equals("Desktop", ignoreCase = true) } ?: app.first()
      notaSchermo("Avvio Moonlight «${desktop.appName}»…")
      val s = superficie.poll(15, java.util.concurrent.TimeUnit.SECONDS)
          ?: throw IllegalStateException("superficie del video non pronta")
      superficie.offer(s)   // resta per un riavvio
      val im = impSchermo.value
      stereo3d?.ferma()
      stereo3d = null
      val bersaglio = if (im.conRenderer) {
        // 2D → 3D o comandi immagine: il decoder disegna nella texture di Stereo3D, che manda al pannello i due occhi
        // (3D) o il fotogramma corretto (2D, fianco a fianco, sopra e sotto)
        val st = Stereo3D(this, s, im.larghezza, im.altezza, im.separazione, im.convergenza, im.immagine, mono = im.stereo != "3d")
        if (st.avvia()) { stereo3d = st; st.ingresso } else { notaSchermo("Renderer non disponibile: schermo diretto"); s }
      } else s
      streaming.avvia(desktop, bersaglio, im, ascoltatore)
    } catch (e: Exception) {
      Log.e(StreamingPc.TAG, "streaming", e)
      notaSchermo("Moonlight non disponibile (${e.message}): diretta normale")
      streamingChiesto = false
    }
  }

  private val ascoltatore =
      object : NvConnectionListener {
        override fun stageStarting(stage: String) { statoStreaming.value = "Avvio: $stage…" }
        override fun stageComplete(stage: String) {}
        override fun stageFailed(stage: String, portFlags: Int, errorCode: Int) {
          statoStreaming.value = "Non riuscito: $stage (errore $errorCode)"
        }
        override fun connectionStarted() {
          val im = impSchermo.value
          statoStreaming.value = "In diretta · ${im.larghezza}×${im.altezza} a ${im.fps} fps"
          moonlightAttivo = true
          principale.post { mostraMoonlight() }
        }
        override fun connectionTerminated(errorCode: Int) {
          statoStreaming.value = "Streaming finito (codice $errorCode)"
          moonlightAttivo = false
          streamingChiesto = false
        }
        override fun connectionStatusUpdate(connectionStatus: Int) {}
        override fun displayMessage(message: String) { statoStreaming.value = message }
        override fun displayTransientMessage(message: String) { Log.i(StreamingPc.TAG, message) }
        override fun rumble(controllerNumber: Short, lowFreqMotor: Short, highFreqMotor: Short) {}
        override fun rumbleTriggers(controllerNumber: Short, leftTrigger: Short, rightTrigger: Short) {}
        override fun setHdrMode(enabled: Boolean, hdrMetadata: ByteArray?) {}
        override fun setMotionEventState(controllerNumber: Short, motionType: Byte, reportRateHz: Short) {}
        override fun setControllerLED(controllerNumber: Short, r: Byte, g: Byte, b: Byte) {}
      }

  // ---------------------------------------------------------------- pannelli
  private fun pannelloUi(id: Int, misura: Pair<Float, Float>, contenuto: @Composable () -> Unit) =
      pannelloUi(id, misura.first, misura.second, contenuto)

  private fun pannelloUi(id: Int, larghezza: Float, altezza: Float, contenuto: @Composable () -> Unit) =
      ComposeViewPanelRegistration(
          id,
          composeViewCreator = { _, ctx -> ComposeView(ctx).apply { setContent { contenuto() } }.also { viste[id] = it } },
          settingsCreator = {
            UIPanelSettings(
                shape = QuadShapeOptions(width = larghezza, height = altezza),
                style = PanelStyleOptions(themeResourceId = R.style.PannelloTrasparente),
                display = DpPerMeterDisplayOptions(Misure.DP_PER_METRO, Misure.NITIDEZZA),
            )
          },
      )

  private fun misure(id: Int) = fissi.first { it.first == id }.third

  override fun registerPanels(): List<PanelRegistration> {
    fun ui(id: Int, c: @Composable () -> Unit) = misure(id).let { (w, h) -> pannelloUi(id, w, h, c) }
    return listOf(
        ui(R.id.conversazione) { Conversazione(jarvis, voce) { principale.post { riordina() } } },
        ui(R.id.telemetria) { Telemetria(jarvis) },
        ui(R.id.app) { AppScorciatoie(jarvis) },
        ui(R.id.media) { Media(jarvis) },
        ui(R.id.promemoria) { Promemoria(jarvis) },
        ui(R.id.dock) {
          Dock(file = { apri(Dinamico.Esplora("")) }, finestre = { apri(Dinamico.Finestre) }, schermo = { mostraSchermo() },
              chiudi = { chiudiDinamici() }, guida = { apri(Dinamico.Guida) },
              ancorate = ancore.attive.value, cambiaAncore = { cambiaAncore() },
              ridotte = ridotte.mapNotNull { i ->
                posti[i].value?.let { d ->
                  val nome = (if (d is Dinamico.Finestra) d.nome else d.titolo).take(12).uppercase()
                  nome to { riapriRidotta(i) }
                }
              },
              sentinella = jarvis.allarme.value?.optBoolean("attiva") == true,
              cambiaSentinella = {
                val accendi = jarvis.allarme.value?.optBoolean("attiva") != true
                jarvis.manda("/api/sentinella/comando", JSONObject().put("attiva", accendi).put("da", "visore"))
                jarvis.mostraAvviso(if (accendi) "🛡 Accendo la sentinella del tablet" else "Spengo la sentinella del tablet")
              })
        },
        pannelloUi(R.id.sfera, Misure.SFERA) { Sfera(jarvis, voce, treD = true) },
        pannelloUi(R.id.barra_schermo, Misure.BARRA_SCHERMO) {
          it.rikyr.jarvisxr.pannelli.BarraSchermo(
              nomeCinema(), inCinema.value, Cinema.NOMI_LUCI[luce.intValue],
              mouseDelPc = Cinema.mouseDelPc.value, cambiaMouse = { Cinema.usaMouseDelPc(!Cinema.mouseDelPc.value) },
              cinema = { if (inCinema.value) esciCinema() else entraCinema() }, luce = { cambiaLuce() },
              impostazioni = { apri(Dinamico.Impostazioni(impSchermo.value) { applicaImpostazioni(it) }) },
              chiudi = {
                val i = sorgenteCinema.intValue
                if (inCinema.value && i != SCHERMO) chiudiDinamico(i) else chiudiSchermo()
              },
          )
        },
        *idDinamici.mapIndexed { i, id ->
          pannelloUi(id, Misure.DINAMICO) {
            posti[i].value?.let { d ->
              androidx.compose.runtime.CompositionLocalProvider(it.rikyr.jarvisxr.pannelli.LocalComandiFinestra provides
                  it.rikyr.jarvisxr.pannelli.ComandiFinestra({ riduciDinamico(i) }, { ingrandisciDinamico(i) },
                      ingrandite[i].value != null)) {
                PannelloDinamico(jarvis, d, apri = { apri(it) }, chiudi = { chiudiDinamico(i) }, schermo = { mostraSchermo() },
                    inCinema = inCinema.value && sorgenteCinema.intValue == i,
                    cinema = { entra -> if (entra) entraCinema(i) else esciCinema() })
              }
            }
          }
        }.toTypedArray(),
        pannelloUi(R.id.conferma, Misure.CONFERMA) { Conferma(jarvis, confermaAperta) },
        pannelloUi(R.id.scheda_bacchetta, Misure.SCHEDA_BACCHETTA) {
          SchedaBacchetta(cerchiato.value, { azioneBacchetta(it) }, { chiudiScheda(annulla = true) })
        },
        pannelloUi(R.id.avviso, Misure.AVVISO) { Avviso(jarvis) },
        pannelloUi(R.id.pannello_stato, Misure.STATO) {
          val codice = jarvis.codiceAbbinamento.value
          val testo = if (codice != null) "Jarvis ti chiede sul tablet di consentire il visore:\ncodice  ${codice.toList().joinToString(" ")}"
              else statoStreaming.value
          Box(
              Modifier.fillMaxSize().background(Tema.fondo, RoundedCornerShape(24.dp)).padding(16.dp),
              contentAlignment = Alignment.Center,
          ) {
            Text(testo, color = Color(0xFF8FF0FF), fontSize = 22.sp, textAlign = TextAlign.Center)
          }
        },
    )
  }

  companion object {
    const val PC = ""   // nessun indirizzo fisso: il PC si cerca in rete (Jarvis.trovaPc)
    const val PERMESSO_TELECAMERE_VISORE = "horizonos.permission.HEADSET_CAMERA"
    const val PERMESSO_MANI = "com.oculus.permission.BODY_TRACKING"
    val POSTO_SFERA = Posto(-38f, 0.9f, -0.5f)   // in basso a sinistra, accanto al dock (prima stava davanti a tutto)
    const val DISPOSIZIONE = "disposizione3"   // nome nuovo: le posizioni salvate con la disposizione vecchia non tornano
    val POSTO_CINEMA = Posto(0f, 3.0f, 0.15f)
    const val SCALA_CINEMA_PC = 1.9f
    val POSTO_BARRA = Posto(0f, 1.4f, -0.45f)
    const val SCHERMO = -1          // sorgente del cinema: lo schermo del PC
    const val SCALA_CINEMA = 3.6f   // un pannello dinamico (1 m) nel cinema: 3,6 m di larghezza a 3 m
  }
}
