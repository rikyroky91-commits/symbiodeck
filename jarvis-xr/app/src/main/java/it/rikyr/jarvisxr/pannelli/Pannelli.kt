package it.rikyr.jarvisxr.pannelli

import android.graphics.BitmapFactory
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import it.rikyr.jarvisxr.Suoni
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import it.rikyr.jarvisxr.jarvis.Jarvis
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.concurrent.thread
import okhttp3.Request
import org.json.JSONObject

// ---------------------------------------------------------------- telemetria (pTelemetria in xr.js)
@Composable
fun Telemetria(jarvis: Jarvis) {
  val d = jarvis.pc_stato.value
  Vetro("PC · TELEMETRIA") {
    if (!jarvis.pannelloOk.value || d.length() == 0) {
      Text("In attesa del PC…", color = Tema.testo.copy(alpha = 0.5f), fontSize = 22.sp)
      return@Vetro
    }
    val cpu = d.optJSONObject("cpu") ?: JSONObject()
    val gpu = d.optJSONObject("gpu") ?: JSONObject()
    Row(Modifier.fillMaxWidth().weight(1f), verticalAlignment = Alignment.CenterVertically) {
      Quadrante("CPU", cpu.optDouble("carico", 0.0), cpu.optDouble("temp", Double.NaN), Tema.ciano, Modifier.weight(1f))
      Quadrante("GPU", gpu.optDouble("carico", 0.0), gpu.optDouble("temp", Double.NaN), Tema.verde, Modifier.weight(1f))
      Column(Modifier.weight(1.3f).fillMaxHeight(), verticalArrangement = Arrangement.Center) {
        val fps = d.optJSONObject("fps")?.optDouble("ora", Double.NaN) ?: Double.NaN
        Text(if (fps.isNaN()) "— FPS" else "${fps.toInt()} FPS", color = Tema.ambra, fontSize = 30.sp,
            fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold)
        Grafico(jarvis.storiaFps, Tema.ambra, 0f, Modifier.fillMaxWidth().height(70.dp))
        Spacer(Modifier.height(8.dp))
        Grafico(jarvis.storiaGpu, Tema.verde, 100f, Modifier.fillMaxWidth().height(46.dp))
        // {"titolo", "processo"} come nel pannello del tablet: il titolo della finestra, se no il nome del programma
        val pp = d.optJSONObject("primo_piano")
        val primo = pp?.optString("titolo")?.takeIf { it.isNotBlank() } ?: pp?.optString("processo").orEmpty()
        if (primo.isNotEmpty()) Text("In primo piano: $primo", color = Tema.testo.copy(alpha = 0.6f), fontSize = 16.sp, maxLines = 1,
            overflow = TextOverflow.Ellipsis)
      }
    }
    val ram = d.optJSONObject("ram") ?: JSONObject()
    Barra("RAM", ram.optDouble("usata", 0.0), ram.optDouble("totale", 0.0), Tema.ciano)
    Barra("VRAM", gpu.optDouble("vram", 0.0), gpu.optDouble("vram_tot", 0.0), Tema.verde)
  }
}

@Composable
private fun Quadrante(nome: String, carico: Double, temp: Double, colore: Color, modifier: Modifier) {
  Box(modifier.size(150.dp), contentAlignment = Alignment.Center) {
    Canvas(Modifier.size(140.dp)) {
      val tratto = Stroke(width = 14f, cap = StrokeCap.Round)
      drawArc(colore.copy(alpha = 0.15f), 135f, 270f, false, style = tratto)
      drawArc(colore, 135f, (270f * (carico / 100.0).coerceIn(0.0, 1.0)).toFloat(), false, style = tratto)
    }
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
      Text(nome, color = colore, fontSize = 16.sp, fontFamily = FontFamily.Monospace)
      Text("${carico.toInt()}%", color = Tema.testo, fontSize = 30.sp, fontWeight = FontWeight.Bold)
      Text(if (temp.isNaN()) "—" else "${temp.toInt()} °C", color = Tema.testo.copy(alpha = 0.7f), fontSize = 18.sp)
    }
  }
}

@Composable
private fun Grafico(serie: List<Float?>, colore: Color, massimo: Float, modifier: Modifier) {
  Canvas(modifier) {
    val v = serie.filterNotNull()
    if (v.size < 2) return@Canvas
    val top = if (massimo > 0) massimo else maxOf(30f, v.max()) * 1.15f
    val p = Path()
    serie.forEachIndexed { i, n ->
      val x = i / 89f * size.width
      val y = size.height - ((n ?: 0f) / top).coerceAtMost(1f) * size.height
      if (i == 0) p.moveTo(x, y) else p.lineTo(x, y)
    }
    drawPath(p, colore, style = Stroke(width = 3f))
  }
}

@Composable
private fun Barra(nome: String, usata: Double, tot: Double, colore: Color) {
  val f = if (usata > 0 && tot > 0) (usata / tot).coerceAtMost(1.0).toFloat() else 0f
  Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
    Text(nome, color = colore, fontSize = 16.sp, fontFamily = FontFamily.Monospace, modifier = Modifier.width(70.dp))
    Box(Modifier.weight(1f).height(12.dp).background(colore.copy(alpha = 0.15f), RoundedCornerShape(6.dp))) {
      Box(Modifier.fillMaxWidth(f).fillMaxHeight().background(colore, RoundedCornerShape(6.dp)))
    }
    Text(if (tot > 0) String.format(Locale.ITALIAN, " %.1f/%.0f GB", usata / 1024, tot / 1024) else "",
        color = Tema.testo.copy(alpha = 0.7f), fontSize = 15.sp, modifier = Modifier.width(130.dp), textAlign = TextAlign.End)
  }
}

// ---------------------------------------------------------------- app e scorciatoie (pApp)
private val icone = mutableStateMapOf<String, ImageBitmap?>()

@Composable
fun AppScorciatoie(jarvis: Jarvis) {
  val cfg = jarvis.config.value
  val app = cfg.optJSONArray("app")
  val sc = cfg.optJSONArray("scorciatoie")
  var pagina by remember { mutableIntStateOf(0) }
  val n = app?.length() ?: 0
  val pagine = maxOf(1, (n + 7) / 8)
  if (pagina >= pagine) pagina = pagine - 1
  Vetro("APP · SCORCIATOIE") {
    if (n == 0) Text("Nessuna app: aggiungile dalle impostazioni sul PC", color = Tema.testo.copy(alpha = 0.5f), fontSize = 20.sp)
    for (riga in 0 until 2) {
      Row(Modifier.fillMaxWidth().height(110.dp).padding(vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        for (col in 0 until 4) {
          val i = pagina * 8 + riga * 4 + col
          val a = if (i < n) app!!.getJSONObject(i) else null
          Box(Modifier.weight(1f).fillMaxHeight()) {
            if (a != null) IconaApp(jarvis, a)
          }
        }
      }
    }
    if (pagine > 1) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
      Pulsante("‹", Modifier.width(80.dp)) { pagina = (pagina + pagine - 1) % pagine }
      Spacer(Modifier.width(8.dp))
      Pulsante("›", Modifier.width(80.dp)) { pagina = (pagina + 1) % pagine }
    }
    Spacer(Modifier.height(8.dp))
    val m = minOf(8, sc?.length() ?: 0)
    for (riga in 0 until (m + 3) / 4) {
      Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        for (col in 0 until 4) {
          val i = riga * 4 + col
          if (i < m) {
            val s = sc!!.getJSONObject(i)
            Tessera(s.optString("icona").ifEmpty { "⌨" }, s.optString("nome"), Modifier.weight(1f), Tema.ambra) {
              jarvis.manda("/api/azione", JSONObject().put("tipo", "scorciatoia").put("id", s.opt("id")))
              jarvis.mostraAvviso((s.optString("icona").ifEmpty { "⌨" }) + " " + s.optString("nome"))
            }
          } else Spacer(Modifier.weight(1f))
        }
      }
    }
  }
}

@Composable
private fun IconaApp(jarvis: Jarvis, a: JSONObject) {
  val target = a.optString("target")
  if (target.isNotEmpty() && !icone.containsKey(target)) {
    icone[target] = null
    thread(name = "icona") {
      runCatching {
        val url = jarvis.base + "/api/icona?t=" + URLEncoder.encode(jarvis.token, "UTF-8") + "&target=" + URLEncoder.encode(target, "UTF-8")
        jarvis.http.newCall(Request.Builder().url(url).build()).execute().use { r ->
          val b = r.body?.bytes()
          if (r.isSuccessful && b != null) BitmapFactory.decodeByteArray(b, 0, b.size)?.asImageBitmap() else null
        }
      }.getOrNull()?.let { icone[target] = it }
    }
  }
  Column(
      Modifier.fillMaxSize()
          .background(Tema.ciano.copy(alpha = 0.08f), RoundedCornerShape(14.dp))
          .border(2.dp, Tema.ciano.copy(alpha = 0.5f), RoundedCornerShape(14.dp))
          .tocco {
            jarvis.manda("/api/azione", JSONObject().put("tipo", "app").put("id", a.opt("id")))
            jarvis.mostraAvviso("Apro " + a.optString("nome"))
          }
          .padding(6.dp),
      horizontalAlignment = Alignment.CenterHorizontally,
      verticalArrangement = Arrangement.Center,
  ) {
    val ic = icone[target]
    if (ic != null) Image(ic, contentDescription = null, modifier = Modifier.size(52.dp))
    Text(a.optString("nome"), color = Tema.testo, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
  }
}

// ---------------------------------------------------------------- media (pMedia)
@Composable
fun Media(jarvis: Jarvis) {
  val tasti = listOf("⏮" to "media_prev", "⏯" to "media_play_pause", "⏭" to "media_next",
      "🔉" to "volume_down", "🔇" to "volume_mute", "🔊" to "volume_up")
  Vetro("MEDIA", Tema.cianoChiaro) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
      tasti.forEach { (s, k) ->
        Pulsante(s, Modifier.weight(1f), Tema.cianoChiaro) {
          jarvis.manda("/api/azione", JSONObject().put("tipo", "media").put("tasto", k))
        }
      }
    }
  }
}

// ---------------------------------------------------------------- promemoria (pPromemoria)
@Composable
fun Promemoria(jarvis: Jarvis) {
  val lista = jarvis.promemoria.value
  val ora = SimpleDateFormat("EEEE d MMMM · HH:mm", Locale.ITALIAN).format(Date())
  Vetro("PROMEMORIA · OGGI") {
    Text(ora, color = Tema.cianoChiaro, fontSize = 22.sp)
    Spacer(Modifier.height(10.dp))
    Column(Modifier.weight(1f)) {
      if (lista.length() == 0) Text("Niente per oggi", color = Tema.testo.copy(alpha = 0.5f), fontSize = 20.sp)
      for (i in 0 until minOf(4, lista.length())) {
        val p = lista.getJSONObject(i)
        Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
          val quando = p.optDouble("quando", 0.0)
          Text(if (quando > 0) SimpleDateFormat("HH:mm", Locale.ITALIAN).format(Date((quando * 1000).toLong())) else "",
              color = Tema.ambra, fontSize = 20.sp, fontFamily = FontFamily.Monospace, modifier = Modifier.width(80.dp))
          Text(p.optString("testo"), color = Tema.testo, fontSize = 20.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
              modifier = Modifier.weight(1f))
          Pulsante("✕", Modifier.width(56.dp), Tema.rosso) {
            jarvis.manda("/jarvis/promemoria", JSONObject().put("togli", p.opt("id")))
          }
        }
      }
    }
    val dett = jarvis.dettatura.value
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
      Pulsante("☀ BRIEFING", Modifier.weight(1f)) { jarvis.manda("/jarvis/scrivi", JSONObject().put("testo", "buongiorno")) }
      Pulsante(if (dett) "✎ FINE DETTATURA" else "✎ DETTATURA", Modifier.weight(1f), pieno = dett) {
        jarvis.manda("/jarvis/scrivi", JSONObject().put("testo", if (dett) "fine dettatura" else "dettatura"))
      }
    }
  }
}

// ---------------------------------------------------------------- dock "PC" (pDock)
@Composable
fun Dock(file: () -> Unit, finestre: () -> Unit, schermo: () -> Unit, chiudi: () -> Unit, guida: () -> Unit = {},
         sentinella: Boolean = false, cambiaSentinella: () -> Unit = {}, ancorate: Boolean = false,
         cambiaAncore: () -> Unit = {}, ridotte: List<Pair<String, () -> Unit>> = emptyList()) {
  Row(
      Modifier.fillMaxSize().ologramma(raggio = 30.dp).padding(horizontal = 20.dp),
      verticalAlignment = Alignment.CenterVertically,
      horizontalArrangement = Arrangement.spacedBy(10.dp),
  ) {
    // le finestre ridotte a icona, come sulla barra di Windows: un tocco (o un clic del mouse) e tornano
    for ((nome, riapri) in ridotte) Pulsante("▣", Modifier.weight(1f), Tema.ambra, pieno = true, sotto = nome) { riapri() }
    // icona sopra e nome sotto, tutti uguali (prima "FINESTRE" e "SCHERMO" si rimpicciolivano più di "FILE")
    Pulsante("🖥", Modifier.weight(1.1f), sotto = "SCHERMO PC") { schermo() }
    Pulsante("📁", Modifier.weight(1f), sotto = "FILE") { file() }
    Pulsante("🪟", Modifier.weight(1f), sotto = "FINESTRE") { finestre() }
    Pulsante("✕", Modifier.weight(1f), Tema.rosso, sotto = "CHIUDI") { chiudi() }
    // la sentinella del tablet: rossa e piena quando è attiva; un tocco la accende o la spegne (come dal tablet o a voce)
    Pulsante("🛡", Modifier.weight(1.1f), ROSSO_ALLARME, pieno = sentinella, sotto = "SENTINELLA") { cambiaSentinella() }
    // 📌 finestre fissate nella stanza e ricordate a ogni avvio
    Pulsante("📌", Modifier.weight(1.1f), Tema.verde, pieno = ancorate,
        sotto = if (ancorate) "ANCORATE" else "ANCORA") { cambiaAncore() }
    Pulsante("?", Modifier.weight(0.8f), Tema.ambra, sotto = "GUIDA") { guida() }
  }
}

// ---------------------------------------------------------------- conferma (pConferma) e avviso
@Composable
fun Conferma(jarvis: Jarvis, aperta: Long) {
  val k = jarvis.conferma.value ?: return
  val domanda = k.optBoolean("domanda")
  val descrizione = k.optString("descrizione")
  val prima = descrizione.substringBefore(":").trim()
  val dettaglio = descrizione.substringAfter(":", "").trim()
  fun rispondi(ok: Boolean, sempre: Boolean = false, testo: String? = null) {
    if (System.currentTimeMillis() - aperta < 500) return   // niente conferme per un tocco di passaggio
    val corpo = JSONObject().put("id", k.optString("id")).put("ok", ok).put("sempre", sempre)
    if (testo != null) corpo.put("testo", testo)
    jarvis.manda("/jarvis/conferma", corpo)
    jarvis.conferma.value = null
  }
  Column(
      Modifier.fillMaxSize().ologramma(Tema.rosso, opaco = true).padding(26.dp),
      horizontalAlignment = Alignment.CenterHorizontally,
  ) {
    Text(if (domanda) "JARVIS TI CHIEDE" else "AUTORIZZAZIONE RICHIESTA", color = Tema.rosso, fontSize = 22.sp,
        fontFamily = FontFamily.Monospace, letterSpacing = 4.sp)
    Spacer(Modifier.height(14.dp))
    Text(if (domanda) descrizione else "Devo ${prima.replaceFirstChar { it.lowercase() }}. Procedo?", color = Tema.testo, fontSize = 32.sp,
        textAlign = TextAlign.Center, fontWeight = FontWeight.SemiBold, maxLines = 3)
    if (!domanda && dettaglio.isNotEmpty()) Text(dettaglio, color = Tema.testo.copy(alpha = 0.6f), fontSize = 18.sp,
        textAlign = TextAlign.Center, maxLines = 2, overflow = TextOverflow.Ellipsis)
    if (k.optBoolean("alto")) Text("Azione delicata: solo col tocco", color = Tema.ambra, fontSize = 18.sp)
    Spacer(Modifier.height(16.dp))
    val opzioni = k.optJSONArray("opzioni")
    if (domanda && opzioni != null && opzioni.length() > 0) {
      Row(Modifier.fillMaxWidth().weight(1f), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        for (i in 0 until opzioni.length()) {
          val o = opzioni.getString(i)
          PulsanteGrande(o, null, Tema.ciano, Modifier.weight(1f)) { rispondi(true, testo = o) }
        }
      }
      return@Column
    }
    // SÌ e NO grandi come in Jarvis XR: una conferma non si deve mancare
    Row(Modifier.fillMaxWidth().weight(1f), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
      PulsanteGrande("SÌ", "procedi", Tema.verde, Modifier.weight(1f)) { rispondi(true) }
      PulsanteGrande("NO", "lascia stare", Tema.rosso, Modifier.weight(1f)) { rispondi(false) }
    }
    if (!domanda) {
      Spacer(Modifier.height(10.dp))
      Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        if (k.optBoolean("sempre_ok")) Pulsante("Sì, sempre", Modifier.weight(1f)) { rispondi(true, true) }
        else Spacer(Modifier.weight(1f))
        Pulsante("No, mai", Modifier.weight(1f)) { rispondi(false, true) }
      }
    }
  }
}

@Composable
fun Avviso(jarvis: Jarvis) {
  val a = jarvis.avviso.value ?: return
  Box(
      Modifier.fillMaxSize().ologramma(Tema.ambra, raggio = 22.dp, opaco = true).padding(14.dp),
      contentAlignment = Alignment.Center,
  ) {
    Text(a.first, color = Color(0xFFFFF1D6), fontSize = 22.sp, textAlign = TextAlign.Center, maxLines = 2)
  }
}

// ---------------------------------------------------------------- barra sotto lo schermo del PC (BarraCinema)
@Composable
fun BarraSchermo(stato: String, inCinema: Boolean, nomeLuce: String, cinema: () -> Unit, luce: () -> Unit, chiudi: () -> Unit,
                  impostazioni: (() -> Unit)? = null, mouseDelPc: Boolean = false, cambiaMouse: (() -> Unit)? = null) {
  Row(
      Modifier.fillMaxSize().ologramma().padding(horizontal = 18.dp),
      verticalAlignment = Alignment.CenterVertically,
      horizontalArrangement = Arrangement.spacedBy(10.dp),
  ) {
    Pulsante(if (inCinema) "✕ ESCI DAL CINEMA" else "🎬 CINEMA", Modifier.width(240.dp), Tema.ambra, pieno = inCinema) { cinema() }
    Pulsante(nomeLuce, Modifier.width(180.dp)) { luce() }
    // chi muove il cursore del PC: le mani/controller del visore o il mouse vero (si cambia anche da soli)
    if (cambiaMouse != null) {
      Pulsante(if (mouseDelPc) "🖱 MOUSE PC" else "✋ MANI", Modifier.width(190.dp), if (mouseDelPc) Tema.ambra else Tema.ciano,
          pieno = mouseDelPc) { cambiaMouse() }
    }
    Text(stato, color = Tema.testo.copy(alpha = 0.7f), fontSize = 17.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
        modifier = Modifier.weight(1f))
    if (impostazioni != null) Pulsante("⚙", Modifier.width(72.dp)) { impostazioni() }
    Pulsante("✕ CHIUDI", Modifier.width(160.dp), Tema.rosso) { chiudi() }
  }
}

/** Una scorciatoia: icona (emoji) grande sopra e nome sotto su una riga, come le app. */
@Composable
fun Tessera(icona: String, nome: String, modifier: Modifier = Modifier, colore: Color = Tema.ciano, azione: () -> Unit) {
  Column(
      modifier.height(76.dp)
          .background(colore.copy(alpha = 0.08f), RoundedCornerShape(14.dp))
          .border(2.dp, colore.copy(alpha = 0.6f), RoundedCornerShape(14.dp))
          .tocco { Suoni.tocco(); azione() }
          .padding(4.dp),
      horizontalAlignment = Alignment.CenterHorizontally,
      verticalArrangement = Arrangement.Center,
  ) {
    Text(icona, fontSize = 26.sp)
    TestoAdatto(nome, 15f, Tema.testo, minima = 10f, mono = false)
  }
}

/** Pulsante grande che riempie lo spazio (SÌ / NO delle conferme): parola grande e una riga sotto. */
@Composable
fun PulsanteGrande(testo: String, sotto: String?, colore: Color, modifier: Modifier = Modifier, azione: () -> Unit) {
  Column(
      modifier.fillMaxHeight()
          .background(colore.copy(alpha = 0.14f), RoundedCornerShape(18.dp))
          .border(3.dp, colore.copy(alpha = 0.85f), RoundedCornerShape(18.dp))
          .tocco { Suoni.tocco(); azione() },
      horizontalAlignment = Alignment.CenterHorizontally,
      verticalArrangement = Arrangement.Center,
  ) {
    Text(testo, color = colore, fontSize = if (testo.length <= 3) 52.sp else 30.sp, fontWeight = FontWeight.ExtraBold,
        maxLines = 2, textAlign = TextAlign.Center)
    if (sotto != null) Text(sotto, color = Tema.testo.copy(alpha = 0.75f), fontSize = 18.sp)
  }
}
