package it.rikyr.jarvisxr.pannelli

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.LruCache
import android.widget.VideoView
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import it.rikyr.jarvisxr.jarvis.Jarvis
import java.io.DataInputStream
import java.net.URLEncoder
import kotlin.concurrent.thread
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject

/** Cosa mostra un posto dinamico (come Esplora, Visualizzatore, ElencoFinestre, FinestraPc in xr.js). */
sealed class Dinamico(val titolo: String) {
  /** Dove sta l'immagine dentro il pannello (sinistra, alto, larghezza, altezza in frazioni): per la bacchetta. */
  @Volatile var areaImmagine: FloatArray? = null
  class Esplora(val percorso: String) : Dinamico("FILE")
  class Visualizzatore(val voci: List<JSONObject>, primo: Int) : Dinamico("FOTO") {
    val indice = androidx.compose.runtime.mutableIntStateOf(primo.coerceIn(0, maxOf(0, voci.size - 1)))
    /** Foto dopo (+1) o prima (-1); false se non c'è niente da sfogliare. */
    fun sfoglia(verso: Int): Boolean {
      if (voci.size < 2 || voci.getOrNull(indice.intValue)?.optString("tipo") != "immagine") return false
      indice.intValue = (indice.intValue + verso + voci.size) % voci.size
      return true
    }
  }
  object Finestre : Dinamico("FINESTRE DEL PC")
  object Guida : Dinamico("GUIDA")
  /** Impostazioni dello schermo del PC (come Moonlight XR); [applica] le salva e riavvia lo streaming. */
  class Impostazioni(val iniziali: it.rikyr.jarvisxr.streaming.ImpostazioniSchermo,
                     val applica: (it.rikyr.jarvisxr.streaming.ImpostazioniSchermo) -> Unit) : Dinamico("IMPOSTAZIONI")
  /** Una finestra (hwnd) o uno schermo intero (numero ≥ 1) del PC in diretta; [nota] = riga sotto il titolo. */
  class Finestra(val hwnd: Long, val nome: String, val numero: Int = 0) : Dinamico("FINESTRA") {
    val nota = androidx.compose.runtime.mutableStateOf("")
  }
  /** Una scheda di dati disegnata da Jarvis (server/jarvis/schede.py): tabelle, elenchi, numeri, barre. */
  class Scheda(val dati: JSONObject) : Dinamico(dati.optString("titolo", "JARVIS").uppercase()) {
    val id get() = dati.optInt("id")
  }
}

private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")

/** Ricorda dove cade l'immagine nel pannello; con [proporzione] (larghezza/altezza) l'immagine è "adattata" dentro. */
private fun Modifier.segnaImmagine(d: Dinamico, proporzione: Float? = null): Modifier = this.onGloballyPositioned { c ->
  var radice = c
  while (true) radice = radice.parentLayoutCoordinates ?: break
  val tutto = radice.size
  if (tutto.width <= 0 || tutto.height <= 0 || c.size.height <= 0) return@onGloballyPositioned
  val p = c.positionInRoot()
  var x = p.x
  var y = p.y
  var w = c.size.width.toFloat()
  var h = c.size.height.toFloat()
  if (proporzione != null && proporzione > 0f) {
    if (w / h > proporzione) { val n = h * proporzione; x += (w - n) / 2; w = n }
    else { val n = w / proporzione; y += (h - n) / 2; h = n }
  }
  d.areaImmagine = floatArrayOf(x / tutto.width, y / tutto.height, w / tutto.width, h / tutto.height)
}

/** Immagini dal PC (anteprime e foto), con una piccola cache. Bloccante: va chiamata fuori dal thread principale. */
object Immagini {
  private val cache = LruCache<String, Bitmap>(80)
  fun prendi(jarvis: Jarvis, percorso: String, lato: Int): ImageBitmap? {
    val chiave = "$lato|$percorso"
    cache.get(chiave)?.let { return it.asImageBitmap() }
    val url = "${jarvis.base}/jarvis/file/anteprima?percorso=${enc(percorso)}&lato=$lato"
    return runCatching {
      jarvis.http.newCall(Request.Builder().url(url).header("X-Token", jarvis.token).build()).execute().use { r ->
        val b = r.body?.bytes() ?: return null
        if (!r.isSuccessful) null else BitmapFactory.decodeByteArray(b, 0, b.size)?.also { cache.put(chiave, it) }?.asImageBitmap()
      }
    }.getOrNull()
  }
}

@Composable
private fun Anteprima(jarvis: Jarvis, percorso: String, lato: Int, modifier: Modifier, adatta: ContentScale = ContentScale.Crop) {
  var img by remember(percorso, lato) { mutableStateOf<ImageBitmap?>(null) }
  LaunchedEffect(percorso, lato) { img = withContext(Dispatchers.IO) { Immagini.prendi(jarvis, percorso, lato) } }
  img?.let { Image(it, null, modifier, contentScale = adatta) }
}

/** Il pannello di un posto dinamico, con la ✕ per chiuderlo. */
@Composable
fun PannelloDinamico(jarvis: Jarvis, d: Dinamico, apri: (Dinamico) -> Unit, chiudi: () -> Unit, schermo: () -> Unit,
                     inCinema: Boolean = false, cinema: (Boolean) -> Unit = {}) {
  when (d) {
    is Dinamico.Esplora -> EsploraFile(jarvis, d, apri, chiudi)
    is Dinamico.Visualizzatore -> Visualizzatore(jarvis, d, chiudi, inCinema, cinema)
    is Dinamico.Finestre -> ElencoFinestre(jarvis, apri, chiudi, schermo)
    is Dinamico.Guida -> Guida(chiudi)
    is Dinamico.Impostazioni -> PannelloImpostazioni(d, chiudi)
    is Dinamico.Finestra -> FinestraPc(jarvis, d, chiudi, inCinema, cinema)
    is Dinamico.Scheda -> SchedaDati(jarvis, d, chiudi)
  }
}

// ---------------------------------------------------------------- schede di dati (come Scheda in xr.js)
// Solo testo: lo schema lo ha già controllato il PC (schede.py), qui non si interpreta niente come codice o link.
@Composable
private fun SchedaDati(jarvis: Jarvis, d: Dinamico.Scheda, chiudi: () -> Unit) {
  val blocchi = d.dati.optJSONArray("blocchi") ?: JSONArray()
  Fondo {
    Testata(d.titolo, chiudi)
    Spacer(Modifier.height(10.dp))
    Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
      for (i in 0 until blocchi.length()) {
        val b = blocchi.optJSONObject(i) ?: continue
        BloccoScheda(jarvis, b)
        Spacer(Modifier.height(14.dp))
      }
    }
  }
}

private fun JSONArray?.oggetti() = if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }
private fun JSONArray?.testi() = if (this == null) emptyList() else (0 until length()).map { optString(it) }

@Composable
private fun BloccoScheda(jarvis: Jarvis, b: JSONObject) {
  val tenue = Tema.testo.copy(alpha = 0.6f)
  when (b.optString("tipo")) {
    "testo" -> Text(b.optString("testo"), color = Tema.testo, fontSize = 20.sp)
    "valori" -> b.optJSONArray("voci").oggetti().chunked(4).forEach { fila ->
      Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        fila.forEach { v ->
          Column(Modifier.weight(1f).background(Tema.ciano.copy(alpha = 0.08f), RoundedCornerShape(12.dp)).padding(10.dp)) {
            Text(v.optString("valore"), color = Tema.testo, fontSize = 26.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(v.optString("nome"), color = tenue, fontSize = 14.sp, fontFamily = FontFamily.Monospace, maxLines = 1)
          }
        }
        repeat(4 - fila.size) { Spacer(Modifier.weight(1f)) }
      }
    }
    "tabella" -> {
      val colonne = b.optJSONArray("colonne").testi()
      Row(Modifier.fillMaxWidth()) {
        colonne.forEach { Text(it, color = tenue, fontSize = 14.sp, fontFamily = FontFamily.Monospace, maxLines = 1,
            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f)) }
      }
      Box(Modifier.fillMaxWidth().height(2.dp).background(Tema.ciano.copy(alpha = 0.35f)))
      val righe = b.optJSONArray("righe")
      for (r in 0 until (righe?.length() ?: 0)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 5.dp)) {
          righe!!.optJSONArray(r).testi().forEach { Text(it, color = Tema.testo, fontSize = 18.sp, maxLines = 1,
              overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f)) }
        }
      }
    }
    "elenco" -> b.optJSONArray("voci").testi().forEach {
      Text("▸ $it", color = Tema.testo, fontSize = 19.sp, modifier = Modifier.padding(vertical = 3.dp))
    }
    "barre" -> {
      val voci = b.optJSONArray("voci").oggetti()
      val massimo = voci.maxOfOrNull { kotlin.math.abs(it.optDouble("valore", 0.0)) }?.takeIf { it > 0 } ?: 1.0
      val unita = b.optString("unita")
      voci.forEach { v ->
        val valore = v.optDouble("valore", 0.0)
        Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
          Text(v.optString("nome"), color = Tema.testo, fontSize = 17.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
              modifier = Modifier.weight(0.3f))
          Box(Modifier.weight(0.5f).height(14.dp).background(Tema.testo.copy(alpha = 0.07f), RoundedCornerShape(7.dp))) {
            Box(Modifier.fillMaxWidth((kotlin.math.abs(valore) / massimo).toFloat().coerceIn(0.03f, 1f)).height(14.dp)
                .background(Tema.ciano, RoundedCornerShape(7.dp)))
          }
          val numero = if (valore % 1.0 == 0.0) valore.toLong().toString() else "%.2f".format(valore)
          Text(" $numero $unita".trimEnd(), color = tenue, fontSize = 15.sp, fontFamily = FontFamily.Monospace,
              modifier = Modifier.weight(0.2f))
        }
      }
    }
    "immagine" -> {
      Anteprima(jarvis, b.optString("percorso"), 1024, Modifier.fillMaxWidth().height(320.dp), ContentScale.Fit)
      b.optString("didascalia").takeIf { it.isNotEmpty() }?.let { Text(it, color = tenue, fontSize = 15.sp) }
    }
  }
}

/** Il pulsante del cinema in testata (🎬 CINEMA in xr.js); dentro il cinema diventa ✕ ESCI. */
@Composable
private fun PulsanteCinema(icona: String, inCinema: Boolean, cinema: (Boolean) -> Unit) {
  Pulsante(if (inCinema) "✕ ESCI" else "$icona CINEMA", Modifier.width(200.dp), Tema.ambra, pieno = inCinema) { cinema(!inCinema) }
}

/** I comandi da finestra del PC in testata (richiesta dell'utente, 2026-11-27): riduci a icona, ingrandisci, chiudi. */
class ComandiFinestra(val riduci: () -> Unit, val ingrandisci: () -> Unit, val ingrandita: Boolean)

val LocalComandiFinestra = androidx.compose.runtime.compositionLocalOf<ComandiFinestra?> { null }

@Composable
private fun Testata(titolo: String, chiudi: () -> Unit, extra: @Composable () -> Unit = {}) {
  val comandi = LocalComandiFinestra.current
  Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
    Titolo(titolo, modifier = Modifier.weight(1f))
    extra()
    Spacer(Modifier.width(8.dp))
    if (comandi != null) {
      // ‒ ❐ ✕ come su Windows: in icona va nel dock, ingrandita viene grande davanti a te (di nuovo = torna com'era)
      Pulsante("‒", Modifier.width(64.dp)) { comandi.riduci() }
      Spacer(Modifier.width(6.dp))
      Pulsante(if (comandi.ingrandita) "❐" else "☐", Modifier.width(64.dp), pieno = comandi.ingrandita) { comandi.ingrandisci() }
      Spacer(Modifier.width(6.dp))
    }
    Pulsante("✕", Modifier.width(64.dp), Tema.rosso) { chiudi() }
  }
}

@Composable
private fun Fondo(contenuto: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit) {
  Column(
      Modifier.fillMaxSize().ologramma().padding(18.dp),
  ) { contenuto() }
}

// ---------------------------------------------------------------- cartelle del PC (Esplora)
@Composable
private fun EsploraFile(jarvis: Jarvis, d: Dinamico.Esplora, apri: (Dinamico) -> Unit, chiudi: () -> Unit) {
  var percorso by remember { mutableStateOf(d.percorso) }
  var dati by remember { mutableStateOf<JSONObject?>(null) }
  var errore by remember { mutableStateOf("") }
  var pagina by remember { mutableIntStateOf(0) }
  LaunchedEffect(percorso) {
    dati = null; errore = ""; pagina = 0
    runCatching { withContext(Dispatchers.IO) { jarvis.get("/jarvis/file/elenco?percorso=" + enc(percorso)) } }
        .onSuccess { dati = it }.onFailure { errore = it.message ?: "errore" }
  }
  Fondo {
    Testata("FILE · " + (dati?.optString("nome") ?: "…").uppercase(), chiudi) {
      Pulsante("⌂", Modifier.width(70.dp)) { percorso = "" }
      Spacer(Modifier.width(8.dp))
      Pulsante("⬆", Modifier.width(70.dp)) { dati?.let { if (!it.isNull("su")) percorso = it.optString("su") } }
    }
    Spacer(Modifier.height(10.dp))
    val voci = dati?.optJSONArray("voci") ?: JSONArray()
    val elenco = (0 until voci.length()).map { voci.getJSONObject(it) }
    val immagini = elenco.filter { it.optString("tipo") == "immagine" }
    val per = 18
    val pagine = maxOf(1, (elenco.size + per - 1) / per)
    Column(Modifier.weight(1f).fillMaxWidth()) {
      when {
        errore.isNotEmpty() -> Text(errore, color = Tema.rosso, fontSize = 22.sp)
        dati == null -> Text("Leggo la cartella…", color = Tema.testo.copy(alpha = 0.5f), fontSize = 22.sp)
        elenco.isEmpty() -> Text("Cartella vuota", color = Tema.testo.copy(alpha = 0.5f), fontSize = 22.sp)
      }
      val pezzo = elenco.drop(pagina * per).take(per)
      for (riga in 0 until 3) {
        Row(Modifier.fillMaxWidth().weight(1f).padding(vertical = 5.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
          for (col in 0 until 6) {
            val v = pezzo.getOrNull(riga * 6 + col)
            Box(Modifier.weight(1f).fillMaxSize()) {
              if (v != null) Voce(jarvis, v) {
                when (v.optString("tipo")) {
                  "cartella", "disco" -> percorso = v.optString("percorso")
                  "immagine" -> apri(Dinamico.Visualizzatore(immagini, immagini.indexOf(v)))
                  "video", "testo" -> apri(Dinamico.Visualizzatore(listOf(v), 0))
                  else -> apriSulPc(jarvis, v)
                }
              }
            }
          }
        }
      }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
      Pulsante("◀", Modifier.width(140.dp)) { pagina = maxOf(0, pagina - 1) }
      Text("${pagina + 1} / $pagine", color = Tema.testo.copy(alpha = 0.6f), fontSize = 18.sp)
      Pulsante("▶", Modifier.width(140.dp)) { pagina = minOf(pagine - 1, pagina + 1) }
    }
  }
}

private val COLORE_TIPO = mapOf("cartella" to Tema.ambra, "disco" to Tema.ambra, "immagine" to Tema.verde,
    "video" to Tema.rosso, "testo" to Tema.cianoChiaro)

@Composable
private fun Voce(jarvis: Jarvis, v: JSONObject, tocca: () -> Unit) {
  val tipo = v.optString("tipo")
  val colore = COLORE_TIPO[tipo] ?: Tema.ciano
  Column(
      Modifier.fillMaxSize().background(colore.copy(alpha = 0.07f), RoundedCornerShape(14.dp))
          .border(2.dp, colore.copy(alpha = 0.5f), RoundedCornerShape(14.dp)).tocco { tocca() }.padding(6.dp),
      horizontalAlignment = Alignment.CenterHorizontally,
  ) {
    Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
      if (tipo == "immagine") Anteprima(jarvis, v.optString("percorso"), 256, Modifier.fillMaxSize())
      else Text(when (tipo) {
        "cartella" -> "📁"
        "disco" -> "💽"
        "video" -> "▶"
        else -> v.optString("nome").substringAfterLast('.', "").take(4).uppercase().ifEmpty { "📄" }
      }, color = colore, fontSize = 52.sp)
    }
    Text(v.optString("nome"), color = Tema.testo, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
  }
}

fun apriSulPc(jarvis: Jarvis, v: JSONObject) {
  thread {
    runCatching { jarvis.post("/jarvis/file/apri", JSONObject().put("percorso", v.optString("percorso"))) }
        .onSuccess { jarvis.mostraAvviso("Aperto sul PC: " + v.optString("nome")) }
        .onFailure { jarvis.mostraAvviso(it.message ?: "errore") }
  }
}

// ---------------------------------------------------------------- foto, video e testi (Visualizzatore)
@Composable
private fun Visualizzatore(jarvis: Jarvis, d: Dinamico.Visualizzatore, chiudi: () -> Unit, inCinema: Boolean,
                           cinema: (Boolean) -> Unit) {
  var indice by d.indice
  val v = d.voci.getOrNull(indice) ?: return
  val tipo = v.optString("tipo")
  Fondo {
    Testata((when (tipo) { "video" -> "VIDEO"; "testo" -> "TESTO"; else -> "FOTO" }) + " · " + v.optString("nome").uppercase() +
        if (tipo == "immagine" && d.voci.size > 1) "  ${indice + 1}/${d.voci.size}" else "", chiudi) {
      if (tipo == "video") PulsanteCinema("🎬", inCinema, cinema)
    }
    Spacer(Modifier.height(10.dp))
    Box(Modifier.weight(1f).fillMaxWidth().background(androidx.compose.ui.graphics.Color.Black, RoundedCornerShape(12.dp)),
        contentAlignment = Alignment.Center) {
      when (tipo) {
        "immagine" -> Foto(jarvis, d, v.optString("percorso"))
        "video" -> Video(jarvis, v) { if (!inCinema) cinema(true) }
        "testo" -> Testo(jarvis, v)
      }
    }
    Spacer(Modifier.height(10.dp))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
      if (tipo == "immagine" && d.voci.size > 1) {
        Pulsante("‹", Modifier.width(120.dp)) { indice = (indice + d.voci.size - 1) % d.voci.size }
        Pulsante("›", Modifier.width(120.dp)) { indice = (indice + 1) % d.voci.size }
      }
      Spacer(Modifier.weight(1f))
      Pulsante("⧉ APRI SUL PC", Modifier.width(240.dp)) { apriSulPc(jarvis, v) }
    }
  }
}

@Composable
private fun Foto(jarvis: Jarvis, d: Dinamico, percorso: String) {
  var img by remember(percorso) { mutableStateOf<ImageBitmap?>(null) }
  LaunchedEffect(percorso) { img = withContext(Dispatchers.IO) { Immagini.prendi(jarvis, percorso, 2048) } }
  DisposableEffect(percorso) { onDispose { d.areaImmagine = null } }
  img?.let { Image(it, null, Modifier.fillMaxSize().segnaImmagine(d, it.width.toFloat() / it.height),
      contentScale = ContentScale.Fit) }
}

@Composable
private fun Video(jarvis: Jarvis, v: JSONObject, parte: () -> Unit) {
  val url = "${jarvis.base}/jarvis/file/dati?percorso=${enc(v.optString("percorso"))}&t=${enc(jarvis.token)}"
  var vista by remember { mutableStateOf<VideoView?>(null) }
  var tick by remember { mutableIntStateOf(0) }
  LaunchedEffect(Unit) { while (isActive) { delay(500); tick++ } }
  Column(Modifier.fillMaxSize()) {
    AndroidView({ ctx -> VideoView(ctx).apply { setVideoURI(Uri.parse(url)); setOnPreparedListener { start(); parte() }; vista = this } },
        Modifier.weight(1f).fillMaxWidth())
    val vv = vista
    val durata = (vv?.duration ?: 0).coerceAtLeast(0)
    val ora = (vv?.currentPosition ?: 0).coerceAtLeast(0)
    tick.let { }
    Row(Modifier.fillMaxWidth().padding(8.dp), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
      Pulsante("−10", Modifier.width(100.dp)) { vv?.seekTo(maxOf(0, ora - 10_000)) }
      Pulsante(if (vv?.isPlaying == true) "❚❚" else "▶", Modifier.width(100.dp)) {
        vv?.let { if (it.isPlaying) it.pause() else { it.start(); parte() } }
      }
      Pulsante("+10", Modifier.width(100.dp)) { vv?.seekTo(minOf(durata, ora + 10_000)) }
      var largo by remember { mutableStateOf(IntSize.Zero) }
      Box(Modifier.weight(1f).height(40.dp).onSizeChanged { largo = it }
          .background(Tema.ambra.copy(alpha = 0.15f), RoundedCornerShape(8.dp))
          .pointerInput(durata) { detectTapGestures { p -> if (it.rikyr.jarvisxr.Tocchi.bloccati()) return@detectTapGestures; if (durata > 0 && largo.width > 0) vv?.seekTo((durata * p.x / largo.width).toInt()) } }) {
        Box(Modifier.fillMaxWidth(if (durata > 0) ora.toFloat() / durata else 0f).height(40.dp)
            .background(Tema.ambra.copy(alpha = 0.8f), RoundedCornerShape(8.dp)))
      }
      Text("${tempo(ora)} / ${tempo(durata)}", color = androidx.compose.ui.graphics.Color(0xFFFFF1D6), fontSize = 16.sp)
    }
  }
  DisposableEffect(Unit) { onDispose { vista?.stopPlayback() } }
}

private fun tempo(ms: Int): String { val s = ms / 1000; return "${s / 60}:" + (s % 60).toString().padStart(2, '0') }

@Composable
private fun Testo(jarvis: Jarvis, v: JSONObject) {
  var testo by remember { mutableStateOf("…") }
  LaunchedEffect(v.optString("percorso")) {
    testo = withContext(Dispatchers.IO) {
      runCatching {
        jarvis.http.newCall(Request.Builder().url("${jarvis.base}/jarvis/file/dati?percorso=${enc(v.optString("percorso"))}")
            .header("X-Token", jarvis.token).build()).execute().use { it.body?.string() ?: "" }
      }.getOrElse { it.message ?: "errore" }
    }
  }
  Text(testo, color = Tema.testo, fontSize = 18.sp, fontFamily = FontFamily.Monospace,
      modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(14.dp))
}

// ---------------------------------------------------------------- elenco delle finestre (ElencoFinestre)
@Composable
private fun ElencoFinestre(jarvis: Jarvis, apri: (Dinamico) -> Unit, chiudi: () -> Unit, schermo: () -> Unit) {
  var elenco by remember { mutableStateOf<JSONArray?>(null) }
  var giro by remember { mutableIntStateOf(0) }
  LaunchedEffect(giro) {
    elenco = runCatching { withContext(Dispatchers.IO) { jarvis.get("/jarvis/finestre").optJSONArray("finestre") } }.getOrNull()
  }
  Fondo {
    Testata("FINESTRE DEL PC", chiudi) { Pulsante("⟳", Modifier.width(70.dp)) { giro++ } }
    Spacer(Modifier.height(10.dp))
    Column(Modifier.weight(1f).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
      val l = elenco
      if (l == null) Text("Leggo le finestre…", color = Tema.testo.copy(alpha = 0.5f), fontSize = 22.sp)
      else for (i in 0 until minOf(7, l.length())) {
        val f = l.getJSONObject(i)
        val colore = if (f.optBoolean("davanti")) Tema.verde else Tema.cianoChiaro
        Row(
            Modifier.fillMaxWidth().height(64.dp).background(colore.copy(alpha = 0.08f), RoundedCornerShape(12.dp))
                .border(2.dp, colore.copy(alpha = 0.5f), RoundedCornerShape(12.dp))
                .tocco { apri(Dinamico.Finestra(f.optLong("hwnd"), f.optString("titolo"))); chiudi() }
                .padding(horizontal = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
          Text(f.optString("titolo"), color = Tema.testo, fontSize = 20.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
              modifier = Modifier.weight(1f))
          Text(f.optString("processo"), color = Tema.testo.copy(alpha = 0.5f), fontSize = 15.sp)
        }
      }
    }
    Pulsante("🖥  MOSTRA LO SCHERMO DEL PC", Modifier.fillMaxWidth()) { schermo(); chiudi() }
  }
}

// ---------------------------------------------------------------- una finestra del PC in diretta (FinestraPc)
@Composable
private fun FinestraPc(jarvis: Jarvis, d: Dinamico.Finestra, chiudi: () -> Unit, inCinema: Boolean, cinema: (Boolean) -> Unit) {
  var img by remember { mutableStateOf<ImageBitmap?>(null) }
  var errore by remember { mutableStateOf("") }
  var nero by remember { mutableStateOf(false) }
  var modo by remember { mutableStateOf("clic") }
  var tastiera by remember { mutableStateOf(false) }
  // secondi senza fotogrammi: dopo 6 s il pannello dice cosa succede invece di restare su "Collego la finestra…"
  // (2026-11-26: l'app Claude ridotta a icona non mandava immagini e il pannello aspettava per sempre)
  val ultimoFotogramma = remember { java.util.concurrent.atomic.AtomicLong(System.currentTimeMillis()) }
  var fermoDa by remember { mutableStateOf(0) }
  LaunchedEffect(d.hwnd, d.numero) {
    ultimoFotogramma.set(System.currentTimeMillis())
    while (true) {
      kotlinx.coroutines.delay(1000)
      fermoDa = ((System.currentTimeMillis() - ultimoFotogramma.get()) / 1000).toInt()
    }
  }
  DisposableEffect(d.hwnd, d.numero) {
    val acceso = java.util.concurrent.atomic.AtomicBoolean(true)
    val t = thread(name = "finestra ${d.hwnd}") {
      // la diretta del pannello ([4 byte di lunghezza][JPEG]...), come la diretta di Jarvis XR
      var neroDa = 0L
      while (acceso.get()) {
        try {
          val chi = if (d.numero > 0) "numero=${d.numero}" else "hwnd=${d.hwnd}"
          val req = Request.Builder().url("${jarvis.base}/jarvis/schermo/diretta?$chi&lato=1920&fps=30")
              .header("X-Token", jarvis.token).build()
          jarvis.httpFlusso.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw java.io.IOException(runCatching { JSONObject(r.body!!.string()).optString("errore") }.getOrDefault("errore ${r.code}"))
            val dentro = DataInputStream(r.body!!.byteStream())
            while (acceso.get()) {
              val n = dentro.readInt()
              val b = ByteArray(n)
              dentro.readFully(b)
              BitmapFactory.decodeByteArray(b, 0, n)?.let { bmp ->
                // schermo del PC tutto nero per 3 s (TV spenta): lo si dice, invece di un rettangolo nero muto
                val scuro = tuttoNero(bmp)
                if (!scuro) neroDa = 0L else if (neroDa == 0L) neroDa = System.currentTimeMillis()
                nero = scuro && System.currentTimeMillis() - neroDa > 3000
                img = bmp.asImageBitmap(); errore = ""
                ultimoFotogramma.set(System.currentTimeMillis())
              }
            }
          }
        } catch (e: Exception) {
          errore = e.message ?: "diretta interrotta"
          if (acceso.get()) runCatching { Thread.sleep(3000) }
        }
      }
    }
    onDispose { acceso.set(false); t.interrupt() }
  }
  fun manda(azione: JSONObject) = jarvis.manda("/jarvis/finestre/azione", azione.put("hwnd", d.hwnd))
  Fondo {
    Testata((if (d.numero > 0) "" else "FINESTRA · ") + d.nome.uppercase(), chiudi) { PulsanteCinema("🎮", inCinema, cinema) }
    if (d.nota.value.isNotEmpty()) Text(d.nota.value, color = Tema.ambra, fontSize = 16.sp, maxLines = 1,
        overflow = TextOverflow.Ellipsis)
    Spacer(Modifier.height(8.dp))
    var area by remember { mutableStateOf(IntSize.Zero) }
    Box(
        Modifier.weight(1f).fillMaxWidth().background(androidx.compose.ui.graphics.Color.Black, RoundedCornerShape(10.dp))
            .onSizeChanged { area = it }
            .segnaImmagine(d)
            .pointerInput(modo) {
              detectTapGestures { p ->
                if (it.rikyr.jarvisxr.Tocchi.bloccati()) return@detectTapGestures
                if (area.width > 0 && area.height > 0) {
                  manda(JSONObject().put("tipo", modo).put("x", p.x / area.width).put("y", p.y / area.height))
                  if (modo != "clic") modo = "clic"
                }
              }
            },
        contentAlignment = Alignment.Center,
    ) {
      val i = img
      if (i != null) {
        Image(i, null, Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds)
        if (nero) Text(
            if (d.numero > 0) "Lo schermo del PC è nero: la TV è spenta?\nAccendila, oppure abbina Apollo per lo schermo virtuale"
            else "La finestra è nera: lo schermo del PC è spento?",
            color = Tema.ambra, fontSize = 22.sp, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
      } else Text(errore.ifEmpty { "Collego la finestra…" }, color = if (errore.isEmpty()) Tema.testo.copy(alpha = 0.5f) else Tema.rosso, fontSize = 22.sp)
      if (fermoDa >= 6 && errore.isEmpty()) Text(
          (if (i == null) "Nessuna immagine da $fermoDa s" else "Immagine ferma da $fermoDa s") +
              (if (d.numero > 0) ": lo schermo del PC è bloccato o in standby?" else
                ": la finestra è ridotta a icona, chiusa o su un altro desktop?") + "\nRiprovo da solo; chiudi questo pannello per smettere",
          color = Tema.ambra, fontSize = 20.sp, textAlign = androidx.compose.ui.text.style.TextAlign.Center,
          modifier = Modifier.background(androidx.compose.ui.graphics.Color.Black.copy(alpha = 0.7f), RoundedCornerShape(8.dp)).padding(12.dp))
    }
    Spacer(Modifier.height(8.dp))
    if (tastiera) {
      CampoTesto("Scrivi nella finestra del PC…", manda = { manda(JSONObject().put("tipo", "testo").put("testo", it)) },
          chiudi = { tastiera = false })
      Spacer(Modifier.height(8.dp))
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
      listOf("clic" to "TOCCO", "doppio" to "DOPPIO", "destro" to "DESTRO").forEach { (m, n) ->
        Pulsante(n, Modifier.weight(1f), pieno = modo == m) { modo = m }
      }
      Pulsante("▲", Modifier.weight(0.6f)) { manda(JSONObject().put("tipo", "rotella").put("scatti", 5).put("x", 0.5).put("y", 0.5)) }
      Pulsante("▼", Modifier.weight(0.6f)) { manda(JSONObject().put("tipo", "rotella").put("scatti", -5).put("x", 0.5).put("y", 0.5)) }
      Pulsante("INVIO", Modifier.weight(0.8f)) { manda(JSONObject().put("tipo", "tasti").put("tasti", "enter")) }
      Pulsante("⌨", Modifier.weight(0.6f), pieno = tastiera) { tastiera = !tastiera }
      Pulsante("⟳ DAVANTI", Modifier.weight(1f)) { manda(JSONObject().put("tipo", "davanti")) }
    }
  }
}

/** Vero se l'immagine è (quasi) tutta nera: 64 punti a griglia. */
private fun tuttoNero(b: android.graphics.Bitmap): Boolean {
  for (y in 0 until 8) for (x in 0 until 8) {
    val c = b.getPixel((b.width - 1) * x / 7, (b.height - 1) * y / 7)
    if ((c shr 16 and 255) + (c shr 8 and 255) + (c and 255) > 30) return false
  }
  return true
}

// ---------------------------------------------------------------- guida: gesti e comandi (la prima volta si apre da sola)
private val GUIDA = listOf(
    "🤏" to "Pizzica una finestra in qualsiasi punto (vicino o da lontano) e tieni fermo un attimo: bip, ora la sposti",
    "✊" to "Oppure chiudi la mano sulla finestra o puntandola col braccio alzato. Avvicina o allontana la mano per tirarla",
    "👐" to "Due mani (pizzico o pugno) sulla stessa finestra: allarga o stringi per ingrandirla o rimpicciolirla",
    "🏀" to "Schiaccialo tra le due mani chiuse: palla di carta. Tirala nel canestro aprendo la mano: canestro = chiuso",
    "🚀" to "Lascia un pannello mentre la mano corre: vola più in là",
    "🎙" to "\"Hey Jarvis\" e parli, senza toccare niente (si spegne col pulsante HEY JARVIS)",
    "🖐" to "Palmo in su davanti a te: Jarvis vola sulla tua mano e ti ascolta. Chiudi la mano: mandi e lo tieni in pugno, portalo dove vuoi e apri la mano per lasciarlo lì",
    "🔵" to "Jarvis si sposta come le finestre (mano chiusa o maniglia) e resta dove lo metti",
    "👋" to "Scaccia via con la mano aperta, lontano dai pannelli: tutto torna attorno a te (nel cinema: esci)",
    "🤲" to "Due mani aperte che si chiudono: nascondi i pannelli. Che si aprono: tornano",
    "↔" to "Passa la mano di lato davanti al pannello davanti: foto dopo, o il pannello dopo",
    "✋" to "Spingi il palmo verso un video o una finestra del PC: va sullo schermo grande",
    "🖥" to "Schermo del PC: pizzica per cliccare (il clic va dove puntavi). Pizzico lungo e fermo: clic destro",
    "🖱" to "Muovi il mouse vero del PC: le mani smettono di muovere il cursore. 🙏 Mani giunte: tornano le mani",
    "🪄" to "Porta la destra al polso sinistro (come in Alyx): chiudi la mano sulla bacchetta o sul mouse. Riportala al polso = li rimetti via",
    "⭕" to "Bacchetta: unisci pollice e indice e cerchia qualcosa (PC, foto, oggetti veri): Jarvis lo cerca",
    "🐭" to "Mouse: la freccia segue l'indice. Indice sul pollice (o sul mouse nel palmo) = clic, due volte = destro, tieni chiuso = trascini",
    "‒ ☐ ✕" to "In testata a ogni finestra: in icona (torna dal dock), ingrandita davanti a te, chiusa",
    "📌" to "ANCORA nel dock: finestre e app restano in quel punto della stanza e a ogni avvio si riaprono lì",
    "⌨" to "✎ SCRIVI nella conversazione o ⌨ in una finestra: la tastiera del Quest",
)

@Composable
private fun Guida(chiudi: () -> Unit) {
  Fondo {
    Testata("GUIDA · GESTI E COMANDI", chiudi)
    Spacer(Modifier.height(8.dp))
    // scorre: le voci vanno a capo invece di essere tagliate
    Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(androidx.compose.foundation.rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
      for ((icona, testo) in GUIDA) {
        Row(verticalAlignment = Alignment.CenterVertically) {
          Text(icona, fontSize = 26.sp, modifier = Modifier.width(52.dp))
          Text(testo, color = Tema.testo, fontSize = 18.sp, lineHeight = 23.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
      }
    }
  }
}

// ---------------------------------------------------------------- impostazioni dello schermo del PC (come Moonlight XR)
@Composable
private fun Scelta(testo: String, scelto: Boolean, modifier: Modifier = Modifier, azione: () -> Unit) {
  Box(
      modifier.height(46.dp)
          .background(if (scelto) Tema.ciano.copy(alpha = 0.35f) else Tema.ciano.copy(alpha = 0.07f), RoundedCornerShape(12.dp))
          .border(if (scelto) 2.dp else 1.dp, Tema.ciano.copy(alpha = if (scelto) 1f else 0.5f), RoundedCornerShape(12.dp))
          .tocco { it.rikyr.jarvisxr.Suoni.tocco(); azione() },
      contentAlignment = Alignment.Center,
  ) { TestoAdatto(testo, 16f, Tema.testo, minima = 10f) }
}

@Composable
private fun <T> Riga(nome: String, valori: List<T>, attuale: T, etichetta: (T) -> String, cambia: (T) -> Unit) {
  Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically,
      horizontalArrangement = Arrangement.spacedBy(8.dp)) {
    Text(nome, color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(150.dp))
    for (v in valori) Scelta(etichetta(v), v == attuale, Modifier.weight(1f)) { cambia(v) }
  }
}

@Composable
private fun PannelloImpostazioni(d: Dinamico.Impostazioni, chiudi: () -> Unit) {
  var im by remember(d) { mutableStateOf(d.iniziali) }
  Fondo {
    Testata("SCHERMO DEL PC · IMPOSTAZIONI", chiudi)
    // le righe scorrono: con il 3D e i comandi immagine non stanno tutte nel pannello
    Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(androidx.compose.foundation.rememberScrollState())) {
      val R = it.rikyr.jarvisxr.streaming.ImpostazioniSchermo
      Riga("Risoluzione", R.RISOLUZIONI, im.larghezza to im.altezza, { "${it.second}p" }) { im = im.copy(larghezza = it.first, altezza = it.second) }
      Riga("Fotogrammi", R.FPS, im.fps, { "$it fps" }) { im = im.copy(fps = it) }
      Riga("Bitrate", R.BITRATE, im.bitrateMbps, { "$it Mb/s" }) { im = im.copy(bitrateMbps = it) }
      Riga("Codec", R.CODEC, im.codec, { mapOf("auto" to "AUTO", "h264" to "H.264", "hevc" to "HEVC", "av1" to "AV1")[it]!! }) { im = im.copy(codec = it) }
      Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically,
          horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Audio · HDR", color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(150.dp))
        for (a in R.AUDIO) Scelta(a.uppercase(), a == im.audio, Modifier.weight(1f)) { im = im.copy(audio = a) }
        Scelta(if (im.hdr) "HDR ✓" else "HDR", im.hdr, Modifier.weight(1f)) { im = im.copy(hdr = !im.hdr) }
      }
      Riga("3D", R.STEREO, im.stereo, { mapOf("2d" to "2D", "3d" to "2D → 3D", "sbs" to "FIANCO A FIANCO", "tab" to "SOPRA/SOTTO")[it]!! }) { im = im.copy(stereo = it) }
      if (im.stereo == "3d") Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically,
          horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        // come i comandi del 3D di Moonlight XR: profondità (separazione) e dove sta lo schermo (convergenza)
        Text("Profondità", color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(150.dp))
        Scelta("−", false, Modifier.width(64.dp)) { im = im.copy(separazione = (im.separazione - 1).coerceAtLeast(1)) }
        Text("${im.separazione}", color = Tema.testo, fontSize = 18.sp, modifier = Modifier.width(80.dp),
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Scelta("+", false, Modifier.width(64.dp)) { im = im.copy(separazione = (im.separazione + 1).coerceAtMost(20)) }
        Spacer(Modifier.width(24.dp))
        Text("Convergenza", color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(100.dp))
        Scelta("−", false, Modifier.width(64.dp)) { im = im.copy(convergenza = (im.convergenza - 5).coerceAtLeast(0)) }
        Text("${im.convergenza}", color = Tema.testo, fontSize = 18.sp, modifier = Modifier.width(80.dp),
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Scelta("+", false, Modifier.width(64.dp)) { im = im.copy(convergenza = (im.convergenza + 5).coerceAtMost(100)) }
      }
      Riga("Forma", listOf(false, true), im.curvo, { if (it) "◠ CURVO" else "▭ PIATTO" }) { im = im.copy(curvo = it) }
      Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically,
          horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Grandezza", color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(150.dp))
        Scelta("−", false, Modifier.width(64.dp)) { im = im.copy(metri = (im.metri - 0.2f).coerceAtLeast(1.0f)) }
        Text("%.1f m".format(im.metri), color = Tema.testo, fontSize = 18.sp, modifier = Modifier.width(80.dp),
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Scelta("+", false, Modifier.width(64.dp)) { im = im.copy(metri = (im.metri + 0.2f).coerceAtMost(5f)) }
        Spacer(Modifier.width(24.dp))
        Text("Distanza", color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(100.dp))
        Scelta("−", false, Modifier.width(64.dp)) { im = im.copy(distanza = (im.distanza - 0.2f).coerceAtLeast(0.8f)) }
        Text("%.1f m".format(im.distanza), color = Tema.testo, fontSize = 18.sp, modifier = Modifier.width(80.dp),
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Scelta("+", false, Modifier.width(64.dp)) { im = im.copy(distanza = (im.distanza + 0.2f).coerceAtMost(5f)) }
      }
      // comandi immagine di Moonlight XR
      Regola("Luminosità", im.luminosita, 5, -50, 50, { im = im.copy(luminosita = it) },
          "Contrasto", im.contrasto, 5, 50, 150) { im = im.copy(contrasto = it) }
      Regola("Gamma", im.gamma, 5, 50, 200, { im = im.copy(gamma = it) },
          "Saturazione", im.saturazione, 10, 0, 200) { im = im.copy(saturazione = it) }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
      Pulsante("↺ PREDEFINITE", Modifier.weight(1f)) { im = it.rikyr.jarvisxr.streaming.ImpostazioniSchermo() }
      Pulsante("✓ APPLICA", Modifier.weight(1.4f), Tema.verde, pieno = im != d.iniziali) { d.applica(im); chiudi() }
    }
  }
}

/** Due regolazioni −/+ sulla stessa riga. */
@Composable
private fun Regola(nome1: String, v1: Int, passo1: Int, min1: Int, max1: Int, cambia1: (Int) -> Unit,
                   nome2: String, v2: Int, passo2: Int, min2: Int, max2: Int, cambia2: (Int) -> Unit) {
  Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically,
      horizontalArrangement = Arrangement.spacedBy(8.dp)) {
    Text(nome1, color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(150.dp))
    Scelta("−", false, Modifier.width(64.dp)) { cambia1((v1 - passo1).coerceAtLeast(min1)) }
    Text("$v1", color = Tema.testo, fontSize = 18.sp, modifier = Modifier.width(80.dp), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    Scelta("+", false, Modifier.width(64.dp)) { cambia1((v1 + passo1).coerceAtMost(max1)) }
    Spacer(Modifier.width(24.dp))
    Text(nome2, color = Tema.testo.copy(alpha = 0.75f), fontSize = 16.sp, modifier = Modifier.width(100.dp))
    Scelta("−", false, Modifier.width(64.dp)) { cambia2((v2 - passo2).coerceAtLeast(min2)) }
    Text("$v2", color = Tema.testo, fontSize = 18.sp, modifier = Modifier.width(80.dp), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    Scelta("+", false, Modifier.width(64.dp)) { cambia2((v2 + passo2).coerceAtMost(max2)) }
  }
}
