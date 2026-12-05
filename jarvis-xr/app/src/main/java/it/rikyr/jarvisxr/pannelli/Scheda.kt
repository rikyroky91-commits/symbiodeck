package it.rikyr.jarvisxr.pannelli

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.ShaderBrush
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.toArgb
import it.rikyr.jarvisxr.magia.Arcobaleno

/** Quello che hai cerchiato con la bacchetta: mentre si ritaglia, il ritaglio, o cosa è andato storto. */
data class Cerchiato(val id: String? = null, val immagine: Bitmap? = null, val errore: String? = null)

/** La scheda dopo il disegno: il ritaglio e cosa farne. Senza toccare niente basta dire "Hey Jarvis" e chiedere. */
@Composable
fun SchedaBacchetta(c: Cerchiato, azione: (String) -> Unit, chiudi: () -> Unit) {
  BordoMagico(c.id ?: c.errore ?: "") { SchedaDentro(c, azione, chiudi) }
}

/**
 * Il bordo luminoso coi colori di Apple Intelligence (azzurro, blu, viola, rosa, arancio, [Arcobaleno]) attorno a quello
 * che hai cerchiato: gira per tre secondi ogni volta che cambia [chiave] e poi resta fermo (un pannello che si ridisegna
 * sempre ricarica la sua texture a ogni fotogramma e il visore scatta).
 */
@Composable
fun BordoMagico(chiave: Any, contenuto: @Composable () -> Unit) {
  val giro = remember { Animatable(0f) }
  LaunchedEffect(chiave) {
    giro.snapTo(0f)
    giro.animateTo(720f, tween(3000, easing = LinearEasing))
  }
  val colori = (Arcobaleno.COLORI.toList() + listOf(Arcobaleno.COLORI[0]))
      .map { Color(it[0], it[1], it[2]).toArgb() }.toIntArray()
  Box(Modifier.fillMaxSize().drawBehind {
    val sfumato = android.graphics.SweepGradient(size.width / 2, size.height / 2, colori, null).apply {
      setLocalMatrix(android.graphics.Matrix().apply { setRotate(giro.value, size.width / 2, size.height / 2) })
    }
    val pennello = ShaderBrush(sfumato)
    val r = 30.dp.toPx()
    // tre passate: un alone largo e tenue, uno medio, il filo pieno
    for ((largo, alfa) in listOf(16.dp.toPx() to 0.16f, 9.dp.toPx() to 0.32f, 3.dp.toPx() to 1f)) {
      val m = 8.dp.toPx() - largo / 2
      drawRoundRect(pennello, Offset(m.coerceAtLeast(0f), m.coerceAtLeast(0f)),
          androidx.compose.ui.geometry.Size(size.width - 2 * m.coerceAtLeast(0f), size.height - 2 * m.coerceAtLeast(0f)),
          CornerRadius(r), alpha = alfa, style = Stroke(largo))
    }
  }.padding(8.dp)) { contenuto() }
}

@Composable
private fun SchedaDentro(c: Cerchiato, azione: (String) -> Unit, chiudi: () -> Unit) {
  Vetro("🪄 CERCHIATO", Tema.ambra) {
    Box(Modifier.fillMaxWidth().weight(1f).background(Color.Black.copy(alpha = 0.6f), RoundedCornerShape(12.dp)),
        contentAlignment = Alignment.Center) {
      val b = c.immagine
      when {
        b != null -> Image(b.asImageBitmap(), null, Modifier.fillMaxWidth(), contentScale = ContentScale.Fit)
        c.errore != null -> Text(c.errore, color = Tema.rosso, fontSize = 18.sp, textAlign = TextAlign.Center)
        else -> Text("Ritaglio…", color = Tema.testo.copy(alpha = 0.6f), fontSize = 22.sp)
      }
    }
    Spacer(Modifier.height(8.dp))
    Text(if (c.id != null) "oppure di' \"Hey Jarvis\" e chiedi di questo" else " ", color = Tema.testo.copy(alpha = 0.6f),
        fontSize = 14.sp, maxLines = 1)
    Spacer(Modifier.height(6.dp))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
      if (c.id != null) {
        Pulsante("🔎", Modifier.weight(1f), Tema.ambra, sotto = "CERCA") { azione("cerca") }
        Pulsante("👁", Modifier.weight(1f), sotto = "GUARDA") { azione("guarda") }
        Pulsante("🌐", Modifier.weight(1f), sotto = "TRADUCI") { azione("traduci") }
      }
      Pulsante("✕", Modifier.weight(if (c.id != null) 0.7f else 1f), Tema.rosso, sotto = "CHIUDI") { chiudi() }
    }
  }
}
