package it.rikyr.jarvisxr.pannelli

import it.rikyr.jarvisxr.Suoni
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.hoverable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsHoveredAsState
import androidx.compose.ui.composed
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.width
import androidx.compose.ui.focus.focusRequester
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import it.rikyr.jarvisxr.Tocchi
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import it.rikyr.jarvisxr.jarvis.Jarvis
import it.rikyr.jarvisxr.jarvis.Voce
import org.json.JSONObject

/** Colori di Jarvis XR (web/xr.js). */
object Tema {
  val ciano = Color(0xFF39D5FF)
  val cianoChiaro = Color(0xFF8FF0FF)
  val testo = Color(0xFFDFF6FF)
  val fondo = Color(0xF2061622)
  val verde = Color(0xFF4DFFB8)
  val ambra = Color(0xFFFFB341)
  val rosso = Color(0xFFFF5468)
}

/**
 * Il vetro olografico dei pannelli, come in Jarvis XR (Pannello in xr.js) e un po' di più: fondo traslucido a
 * sfumatura, righe di scansione, angoli luminosi con alone, riflesso in alto, bordo sottile.
 */
fun Modifier.ologramma(colore: Color = Tema.ciano, raggio: Dp = 26.dp, opaco: Boolean = false): Modifier = composed {
  // niente animazioni continue qui: un pannello che si ridisegna a ogni fotogramma ricarica la sua texture nel
  // compositore, e con 12 pannelli il visore scatta
  val forma = RoundedCornerShape(raggio)
  this
      .background(Brush.verticalGradient(
          if (opaco) listOf(Color(0xF5061622), Color(0xFA020A12))
          else listOf(Color(0xC7061622), Color(0xE0020A12))), forma)
      .border(1.5.dp, colore.copy(alpha = 0.4f), forma)
      .drawWithContent {
        // righe di scansione fisse
        val passo = 6.dp.toPx()
        var y = 0f
        while (y < size.height) { drawRect(colore.copy(alpha = 0.03f), Offset(0f, y), Size(size.width, 1f)); y += passo }
        drawContent()
        // riflesso fermo in alto, come un vetro
        drawRect(Brush.verticalGradient(listOf(colore.copy(alpha = 0.10f), Color.Transparent), startY = 0f,
            endY = size.height * 0.22f), Offset.Zero, Size(size.width, size.height * 0.22f))
        // angoli luminosi: alone largo e tenue, poi tratto pieno
        val l = minOf(size.width, size.height) * 0.12f
        val r = raggio.toPx() * 0.55f
        val w = size.width
        val h = size.height
        for ((spessore, alfa) in listOf(10.dp.toPx() to 0.12f, 3.dp.toPx() to 0.95f)) {
          val c = colore.copy(alpha = alfa)
          val angoli = listOf(
              listOf(Offset(r, 0f), Offset(r + l, 0f), Offset(0f, r), Offset(0f, r + l)),
              listOf(Offset(w - r, 0f), Offset(w - r - l, 0f), Offset(w, r), Offset(w, r + l)),
              listOf(Offset(r, h), Offset(r + l, h), Offset(0f, h - r), Offset(0f, h - r - l)),
              listOf(Offset(w - r, h), Offset(w - r - l, h), Offset(w, h - r), Offset(w, h - r - l)),
          )
          for (a in angoli) {
            drawLine(c, a[0], a[1], spessore, StrokeCap.Round)
            drawLine(c, a[2], a[3], spessore, StrokeCap.Round)
          }
        }
      }
}

/** Titolo dei pannelli: luminoso, spaziato (come in xr.js). */
@Composable
fun Titolo(titolo: String, colore: Color = Tema.ciano, modifier: Modifier = Modifier) {
  Text(titolo, color = colore, fontSize = 22.sp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.SemiBold,
      letterSpacing = 5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = modifier,
      style = TextStyle(shadow = Shadow(colore.copy(alpha = 0.8f), Offset.Zero, 14f)))
}

@Composable
fun Vetro(titolo: String, colore: Color = Tema.ciano, contenuto: @Composable ColumnScope.() -> Unit) {
  Column(
      Modifier.fillMaxSize().ologramma(colore).padding(horizontal = 26.dp, vertical = 18.dp),
  ) {
    Titolo(titolo, colore)
    Spacer(Modifier.height(8.dp))
    Box(Modifier.fillMaxWidth().height(2.dp).background(colore.copy(alpha = 0.3f)))
    Spacer(Modifier.height(10.dp))
    contenuto()
  }
}

@Composable
fun Pulsante(testo: String, modifier: Modifier = Modifier, colore: Color = Tema.ciano, pieno: Boolean = false,
             onPress: (() -> Unit)? = null, onRelease: (() -> Unit)? = null, dimensione: Float = 20f,
             sotto: String? = null, azione: () -> Unit = {}) {
  var premuto by remember { mutableStateOf(false) }
  val sopra = remember { MutableInteractionSource() }
  val evidenziato by sopra.collectIsHoveredAsState()
  Box(
      modifier
          .height(if (sotto != null) 72.dp else 64.dp)
          .hoverable(sopra)
          .drawBehind {
            if (evidenziato || premuto) drawRoundRect(colore.copy(alpha = 0.25f), Offset(-6f, -6f),
                Size(size.width + 12f, size.height + 12f), CornerRadius(20.dp.toPx()))
          }
          .background(when {
            premuto -> colore.copy(alpha = 0.55f)
            pieno -> colore.copy(alpha = 0.35f)
            evidenziato -> colore.copy(alpha = 0.22f)
            else -> colore.copy(alpha = 0.08f)
          }, RoundedCornerShape(14.dp))
          .border(if (evidenziato) 3.dp else 2.dp, colore.copy(alpha = if (evidenziato) 1f else 0.7f), RoundedCornerShape(14.dp))
          .pointerInput(onPress, onRelease) {
            detectTapGestures(
                onPress = {
                  premuto = true
                  onPress?.invoke()
                  tryAwaitRelease()
                  premuto = false
                  onRelease?.invoke()
                },
                onTap = { if (!Tocchi.bloccati()) { Suoni.tocco(); azione() } },
            )
          },
      contentAlignment = Alignment.Center,
  ) {
    if (sotto == null) TestoAdatto(testo, dimensione)
    else Column(horizontalAlignment = Alignment.CenterHorizontally) {
      // icona sopra e nome sotto, tutti alla stessa grandezza: una fila di pulsanti si legge tutta uguale (prima
      // ogni scritta si rimpiccioliva per conto suo e "HEY JARVIS" diventava minuscola)
      Text(testo, fontSize = 24.sp, color = colore, maxLines = 1)
      TestoAdatto(sotto, 14f, Tema.testo, minima = 10f, mono = false)
    }
  }
}

/** Come clickable, ma non scatta mentre (o subito dopo che) sposti una finestra col pizzico (vedi Tocchi). */
fun Modifier.tocco(azione: () -> Unit): Modifier =
    this.clickable { if (!Tocchi.bloccati()) azione() }

/** Una riga sola che si rimpicciolisce finché ci sta (mai a capo, mai tagliata a metà parola). */
@Composable
fun TestoAdatto(testo: String, dimensione: Float = 20f, colore: Color = Tema.testo, minima: Float = 11f, mono: Boolean = true) {
  var dim by remember(testo, dimensione) { mutableStateOf(dimensione) }
  Text(testo, color = colore, fontSize = dim.sp, fontFamily = if (mono) FontFamily.Monospace else FontFamily.Default,
      fontWeight = if (mono) FontWeight.Medium else FontWeight.SemiBold, letterSpacing = if (mono) 0.sp else 0.5.sp,
      maxLines = 1, softWrap = false, overflow = TextOverflow.Clip, modifier = Modifier.padding(horizontal = 6.dp),
      onTextLayout = { if (it.hasVisualOverflow && dim > minima) dim = maxOf(minima, dim * 0.9f) })
}

/** Il pannello della conversazione, come pConversazione in xr.js, più "tieni premuto per parlare". */
@Composable
fun Conversazione(jarvis: Jarvis, voce: Voce, riordina: () -> Unit) {
  val messaggi = jarvis.messaggi
  val elenco = rememberLazyListState()
  LaunchedEffect(messaggi.size, messaggi.lastOrNull()?.testo) {
    if (messaggi.isNotEmpty()) elenco.animateScrollToItem(messaggi.lastIndex)
  }
  val titolo = "JARVIS · " + when {
    jarvis.emergenza.value -> "EMERGENZA"
    !jarvis.jarvisOk.value -> "COLLEGO…"
    else -> jarvis.stato.value.uppercase()
  }
  Vetro(titolo, if (jarvis.emergenza.value) Tema.ambra else Tema.ciano) {
    // il cervello in uso, come in xr.js: Claude, emergenza locale, privata (cervello spento / solo PC)
    val priv = jarvis.impostazioni.value.optBoolean("privata")
    val emerg = jarvis.emergenza.value
    val modo = if (priv) (if (emerg) "PRIVATA · SOLO PC" else "PRIVATA · CERVELLO SPENTO") else if (emerg) "EMERGENZA · LOCALE" else "CLAUDE"
    Text((if (jarvis.jarvisOk.value) "● " else "○ ") + modo, color = if (priv) Tema.verde else if (emerg) Tema.ambra else Tema.testo.copy(alpha = 0.6f),
        fontSize = 15.sp, fontFamily = FontFamily.Monospace, modifier = Modifier.fillMaxWidth(),
        textAlign = androidx.compose.ui.text.style.TextAlign.End)
    if (messaggi.isEmpty()) Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
      Text(if (voce.heyJarvis.value) "Di' \"Hey Jarvis\" oppure tieni la sfera e parla"
          else "Tieni la sfera e parla", color = Tema.testo.copy(alpha = 0.45f), fontSize = 20.sp,
          textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    } else LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = elenco, verticalArrangement = Arrangement.spacedBy(8.dp)) {
      itemsIndexed(messaggi) { _, m ->
        val (colore, prefisso) = when (m.tipo) {
          "utente" -> Tema.cianoChiaro to "TU  "
          "azione" -> Tema.ambra to "▸ "
          "errore" -> Tema.rosso to "⚠ "
          else -> Tema.testo to ""
        }
        Text(prefisso + m.testo, color = colore, fontSize = if (m.tipo == "azione") 17.sp else 21.sp, lineHeight = 27.sp)
      }
    }
    Spacer(Modifier.height(12.dp))
    val privata = jarvis.impostazioni.value.optBoolean("privata")
    var scrivi by remember { mutableStateOf(false) }
    if (scrivi) {
      CampoTesto("Scrivi a Jarvis…", manda = { jarvis.manda("/jarvis/scrivi", JSONObject().put("testo", it)) },
          chiudi = { scrivi = false })
      Spacer(Modifier.height(8.dp))
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
      Pulsante("■", Modifier.weight(1f), sotto = "STOP") { jarvis.manda("/jarvis/taci") }
      Pulsante("↺", Modifier.weight(1f), sotto = "NUOVA") { jarvis.messaggi.clear(); jarvis.manda("/jarvis/nuova") }
      Pulsante("✎", Modifier.weight(1f), pieno = scrivi, sotto = "SCRIVI") { scrivi = !scrivi }
      Pulsante(if (privata) "🔒" else "🔓", Modifier.weight(1f), Tema.verde, pieno = privata, sotto = "PRIVATA") {
        jarvis.manda("/jarvis/impostazioni", JSONObject().put("privata", !privata))
      }
      Pulsante("⟲", Modifier.weight(1f), sotto = "RIORDINA") { riordina() }
      // "Hey Jarvis" detto nel visore, senza toccare la sfera (acceso: il microfono del Quest ascolta la parola chiave)
      Pulsante("🎙", Modifier.weight(1.15f), Tema.verde, pieno = voce.heyJarvis.value, sotto = "HEY JARVIS") {
        voce.heyJarvis.value = !voce.heyJarvis.value
      }
    }
  }
}

/**
 * Una riga per scrivere con la tastiera del Quest (in più rispetto a Jarvis XR nel browser): INVIO o ➤ manda,
 * ✕ chiude. Si apre già col cursore dentro, così la tastiera di sistema compare subito.
 */
@Composable
fun CampoTesto(suggerimento: String, colore: Color = Tema.ciano, manda: (String) -> Unit, chiudi: () -> Unit) {
  var testo by remember { mutableStateOf("") }
  val fuoco = remember { androidx.compose.ui.focus.FocusRequester() }
  LaunchedEffect(Unit) { runCatching { fuoco.requestFocus() } }
  fun invia() {
    val t = testo.trim()
    if (t.isNotEmpty()) { manda(t); testo = "" }
  }
  Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
    androidx.compose.foundation.text.BasicTextField(
        testo, { testo = it.take(2000) },
        modifier = Modifier.weight(1f).height(64.dp).focusRequester(fuoco)
            .background(colore.copy(alpha = 0.10f), RoundedCornerShape(14.dp))
            .border(2.dp, colore.copy(alpha = 0.8f), RoundedCornerShape(14.dp)).padding(horizontal = 16.dp, vertical = 18.dp),
        textStyle = TextStyle(color = Tema.testo, fontSize = 20.sp),
        cursorBrush = androidx.compose.ui.graphics.SolidColor(colore),
        singleLine = true,
        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(imeAction = androidx.compose.ui.text.input.ImeAction.Send),
        keyboardActions = androidx.compose.foundation.text.KeyboardActions(onSend = { invia() }),
        decorationBox = { dentro ->
          if (testo.isEmpty()) Text(suggerimento, color = Tema.testo.copy(alpha = 0.4f), fontSize = 20.sp)
          dentro()
        },
    )
    Pulsante("➤", Modifier.width(72.dp), colore, pieno = true) { invia() }
    Pulsante("✕", Modifier.width(64.dp), Tema.rosso) { chiudi() }
  }
}
