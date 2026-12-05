package it.rikyr.jarvisxr.pannelli

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.sp
import it.rikyr.jarvisxr.jarvis.Jarvis
import it.rikyr.jarvisxr.jarvis.Voce
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin

/** Colori e nomi degli stati, come COLORI e NOMI in web/xr.js. */
val COLORI = mapOf(
    "riposo" to Color(0xFF39D5FF), "ascolto" to Color(0xFF8FF0FF), "seguito" to Color(0xFF8FF0FF),
    "penso" to Color(0xFFFFB341), "lavoro" to Color(0xFFFFB341), "parlo" to Color(0xFF4DFFB8),
    "conferma" to Color(0xFFFF5468), "spento" to Color(0xFF56606C),
)
val ROSSO_ALLARME = Color(0xFFFF2634)
val NOMI = mapOf(
    "spento" to "SPENTO", "riposo" to "IN ATTESA", "ascolto" to "TI ASCOLTO", "penso" to "ELABORO",
    "lavoro" to "AL LAVORO", "parlo" to "PARLO", "conferma" to "CONFERMA", "seguito" to "TI ASCOLTO",
)

/**
 * La sfera di Jarvis: nucleo luminoso del colore dello stato, anelli che girano, barre col livello della voce.
 * Pizzica (o grilletto) e tieni = parli col microfono del Quest; mentre registri diventa verde.
 */
@Composable
fun Sfera(jarvis: Jarvis, voce: Voce, treD: Boolean = false) {
  var registra by remember { mutableStateOf(false) }
  // sentinella del tablet attiva: la sfera è un allarme rosso a sirena (come in Jarvis XR), se Jarvis non fa altro
  val a = jarvis.allarme.value
  val allarme = a?.optBoolean("attiva") == true && !registra && jarvis.stato.value in setOf("riposo", "seguito", "spento")
  val armata = a?.optBoolean("armata") == true
  val stato = if (registra) "parlo" else jarvis.stato.value
  val colore by animateColorAsState(when {
    allarme -> ROSSO_ALLARME
    jarvis.emergenza.value -> Tema.ambra
    else -> COLORI[stato] ?: Tema.ciano
  }, tween(400), label = "colore")
  val t = rememberInfiniteTransition(label = "sfera")
  val giro by t.animateFloat(0f, 360f, infiniteRepeatable(tween(9000, easing = LinearEasing)), label = "giro")
  val respiro by t.animateFloat(0.92f, 1.06f, infiniteRepeatable(tween(1800), RepeatMode.Reverse), label = "respiro")
  val livello = if (registra) voce.livelloMicrofono * 6f else jarvis.livello.value
  // lampeggio della sirena: veloce quando sorveglia, lento mentre si arma
  val lampo by t.animateFloat(0f, 1f, infiniteRepeatable(tween(if (armata) 260 else 520), RepeatMode.Reverse), label = "lampo")
  val fasci by t.animateFloat(0f, 360f, infiniteRepeatable(tween(if (armata) 1100 else 2200, easing = LinearEasing)), label = "fasci")
  Box(
      Modifier.fillMaxSize().pointerInput(Unit) {
        detectTapGestures(onPress = {
          registra = voce.iniziaParlato()
          tryAwaitRelease()
          if (registra) voce.fineParlato()
          registra = false
        })
      },
      contentAlignment = Alignment.Center,
  ) {
    // con Jarvis in 3D (Jarvis3D) qui resta solo la scritta dello stato: il disegno è l'oggetto vero nella stanza
    if (!treD) Canvas(Modifier.fillMaxSize()) {
      val c = Offset(size.width / 2, size.height / 2 - size.height * 0.06f)
      val r = min(size.width, size.height) * 0.42f
      if (allarme) {
        // due fasci da sirena che girano e un alone che pulsa
        drawCircle(Brush.radialGradient(listOf(ROSSO_ALLARME.copy(alpha = 0.25f + 0.45f * lampo), Color.Transparent), c, r * 1.45f),
            r * 1.45f, c)
        rotate(fasci, c) {
          for (inizio in listOf(0f, 180f)) {
            drawArc(Brush.radialGradient(listOf(ROSSO_ALLARME.copy(alpha = 0.55f), Color.Transparent), c, r * 1.4f),
                inizio, 38f, true, Offset(c.x - r * 1.4f, c.y - r * 1.4f), androidx.compose.ui.geometry.Size(r * 2.8f, r * 2.8f))
          }
        }
      }
      // alone e nucleo
      drawCircle(Brush.radialGradient(listOf(colore.copy(alpha = 0.35f), Color.Transparent), c, r * 1.25f), r * 1.25f, c)
      val nucleo = r * 0.36f * (respiro + livello.coerceIn(0f, 1f) * 0.25f)
      drawCircle(Brush.radialGradient(listOf(Color.White, colore, colore.copy(alpha = 0.2f)), c, nucleo), nucleo, c)
      // nucleo geometrico in 3D (come l'icosaedro di Jarvis XR): gira su due assi, gli spigoli dietro più tenui
      val ay = Math.toRadians(giro.toDouble())
      val ax = Math.toRadians(giro * 0.37 + 20)
      val raggio3d = r * 0.5f * (respiro + livello.coerceIn(0f, 1f) * 0.15f)
      val punti = ICOSAEDRO.map { v ->
        val x1 = v[0] * kotlin.math.cos(ay) + v[2] * kotlin.math.sin(ay)
        val z1 = -v[0] * kotlin.math.sin(ay) + v[2] * kotlin.math.cos(ay)
        val y2 = v[1] * kotlin.math.cos(ax) - z1 * kotlin.math.sin(ax)
        val z2 = v[1] * kotlin.math.sin(ax) + z1 * kotlin.math.cos(ax)
        Triple(c.x + (x1 * raggio3d).toFloat(), c.y + (y2 * raggio3d).toFloat(), z2.toFloat())
      }
      for ((a, b) in SPIGOLI) {
        val (xa, ya, za) = punti[a]
        val (xb, yb, zb) = punti[b]
        val dietro = ((za + zb) / 2f + 1f) / 2f          // 0 davanti, 1 dietro
        drawLine(colore.copy(alpha = 0.9f - 0.5f * dietro), Offset(xa, ya), Offset(xb, yb), 2.2f, StrokeCap.Round)
      }
      for ((x, y, z) in punti) drawCircle(Color.White.copy(alpha = 0.9f - 0.6f * (z + 1f) / 2f), 2.6f, Offset(x, y))
      // orbita inclinata che gira
      rotate(giro * 0.6f + 30f, c) {
        drawOval(colore.copy(alpha = 0.45f), Offset(c.x - r * 0.72f, c.y - r * 0.2f),
            androidx.compose.ui.geometry.Size(r * 1.44f, r * 0.4f), style = Stroke(1.8f))
      }
      // anelli
      rotate(giro, c) {
        drawArc(colore, 0f, 250f, false, Offset(c.x - r * 0.62f, c.y - r * 0.62f),
            androidx.compose.ui.geometry.Size(r * 1.24f, r * 1.24f), style = Stroke(4f, cap = StrokeCap.Round))
      }
      rotate(-giro * 1.6f, c) {
        drawArc(colore.copy(alpha = 0.6f), 40f, 120f, false, Offset(c.x - r * 0.8f, c.y - r * 0.8f),
            androidx.compose.ui.geometry.Size(r * 1.6f, r * 1.6f), style = Stroke(3f, cap = StrokeCap.Round))
        drawArc(colore.copy(alpha = 0.6f), 220f, 90f, false, Offset(c.x - r * 0.8f, c.y - r * 0.8f),
            androidx.compose.ui.geometry.Size(r * 1.6f, r * 1.6f), style = Stroke(3f, cap = StrokeCap.Round))
      }
      // barre del livello della voce, tutt'attorno
      val n = 48
      for (i in 0 until n) {
        val a = Math.toRadians(i * 360.0 / n).toFloat()
        val onda = 0.5f + 0.5f * sin(a * 3 + giro / 20f)
        val l = r * (0.04f + livello.coerceIn(0f, 1f) * 0.16f * onda)
        val da = r * 0.92f
        drawLine(colore.copy(alpha = 0.75f), Offset(c.x + cos(a) * da, c.y + sin(a) * da),
            Offset(c.x + cos(a) * (da + l), c.y + sin(a) * (da + l)), 3f, StrokeCap.Round)
      }
    }
    Text(
        if (registra) "PARLA…" else if (allarme) (if (armata) "SENTINELLA ATTIVA" else "SENTINELLA: SI ATTIVA")
        else NOMI[stato] ?: stato.uppercase(),
        color = colore, fontSize = 18.sp, fontFamily = FontFamily.Monospace, letterSpacing = 4.sp,
        modifier = Modifier.align(Alignment.BottomCenter),
    )
  }
}

/** Icosaedro di raggio 1: 12 vertici e 30 spigoli (lati lunghi 2/φ normalizzati). */
private val ICOSAEDRO: List<DoubleArray> = run {
  val f = (1 + Math.sqrt(5.0)) / 2
  val n = Math.sqrt(1 + f * f)
  listOf(
      doubleArrayOf(-1.0, f, 0.0), doubleArrayOf(1.0, f, 0.0), doubleArrayOf(-1.0, -f, 0.0), doubleArrayOf(1.0, -f, 0.0),
      doubleArrayOf(0.0, -1.0, f), doubleArrayOf(0.0, 1.0, f), doubleArrayOf(0.0, -1.0, -f), doubleArrayOf(0.0, 1.0, -f),
      doubleArrayOf(f, 0.0, -1.0), doubleArrayOf(f, 0.0, 1.0), doubleArrayOf(-f, 0.0, -1.0), doubleArrayOf(-f, 0.0, 1.0),
  ).map { v -> doubleArrayOf(v[0] / n, v[1] / n, v[2] / n) }
}

private val SPIGOLI: List<Pair<Int, Int>> = run {
  val l = mutableListOf<Pair<Int, Int>>()
  for (i in ICOSAEDRO.indices) for (j in i + 1 until ICOSAEDRO.size) {
    val a = ICOSAEDRO[i]
    val b = ICOSAEDRO[j]
    val d = Math.sqrt((a[0] - b[0]) * (a[0] - b[0]) + (a[1] - b[1]) * (a[1] - b[1]) + (a[2] - b[2]) * (a[2] - b[2]))
    if (d < 1.1) l += i to j          // i vicini: lato ≈ 1,05 sulla sfera unitaria
  }
  l
}
