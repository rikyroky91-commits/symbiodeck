package it.rikyr.jarvisxr

import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import it.rikyr.jarvisxr.jarvis.Jarvis
import it.rikyr.jarvisxr.jarvis.Voce
import it.rikyr.jarvisxr.pannelli.AppScorciatoie
import it.rikyr.jarvisxr.pannelli.Avviso
import it.rikyr.jarvisxr.pannelli.BarraSchermo
import it.rikyr.jarvisxr.pannelli.Conferma
import it.rikyr.jarvisxr.pannelli.Conversazione
import it.rikyr.jarvisxr.pannelli.Dinamico
import it.rikyr.jarvisxr.pannelli.Dock
import it.rikyr.jarvisxr.pannelli.Media
import it.rikyr.jarvisxr.pannelli.PannelloDinamico
import it.rikyr.jarvisxr.pannelli.Promemoria
import it.rikyr.jarvisxr.pannelli.Sfera
import it.rikyr.jarvisxr.pannelli.Telemetria
import kotlin.concurrent.thread
import org.json.JSONObject

/**
 * Vetrina dei pannelli (solo debug): li disegna alla stessa misura che hanno nel Quest (metri × Misure.DP_PER_METRO),
 * collegati a Jarvis vero, su uno sfondo scuro come la stanza. Serve per provarli da adb senza visore:
 *   adb shell am start -n it.rikyr.jarvisxr.nativo/it.rikyr.jarvisxr.VetrinaActivity --es pagina fissi
 * Pagine: fissi, esplora (--es percorso ...), finestre, finestra (--el hwnd ...), foto (--es percorso ...),
 * conferma, cinema.
 */
private val SB = Char(92).toString()   // la barra rovescia dei percorsi di Windows

class VetrinaActivity : ComponentActivity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    val jarvis = Jarvis(this, intent.getStringExtra("pc") ?: JarvisXrActivity.PC)
    val voce = Voce(jarvis)
    thread(name = "jarvis", isDaemon = true) {
      while (true) {
        try { if (jarvis.abbina()) break } catch (e: Exception) { Log.i(Jarvis.TAG, "vetrina: ${e.message}") }
        Thread.sleep(3000)
      }
      Log.i(Jarvis.TAG, "vetrina: collegata a Jarvis")
      jarvis.avviaFlussi()
    }
    val pagina = intent.getStringExtra("pagina") ?: "fissi"
    // percorsi con spazi o simboli: in base64 (la shell di adb toglie le barre e spezza agli spazi)
    val percorso = intent.getStringExtra("percorso64")?.let { String(android.util.Base64.decode(it, 0), Charsets.UTF_8) }
        ?: intent.getStringExtra("percorso") ?: ""
    val hwnd = intent.getLongExtra("hwnd", 0L)
    // la conferma finta si rimette dopo che i flussi di Jarvis hanno detto "nessuna conferma"
    if (pagina == "conferma") android.os.Handler(mainLooper).postDelayed({ jarvis.conferma.value = provaConferma() }, 4000)
    if (pagina == "conferma") jarvis.conferma.value = JSONObject().put("id", "prova").put("descrizione",
        "Eliminare file: C:" + SB + "Users" + SB + "rikyr" + SB + "Downloads" + SB + "vecchio-installer.exe e altri 2 file")
    if (pagina == "fissi") jarvis.mostraAvviso("Avviso di prova: pannelli rimessi attorno a te")
    if (pagina == "allarme") android.os.Handler(mainLooper).postDelayed({
      jarvis.allarme.value = JSONObject().put("attiva", true).put("armata", true)
      jarvis.stato.value = "riposo"
    }, 4000)
    setContent {
      Box(Modifier.fillMaxSize().background(Color(0xFF3A3F45)).padding(16.dp)) {
        when (pagina) {
          "fissi" -> Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
              Pannello("conversazione", Misure.CONVERSAZIONE) { Conversazione(jarvis, voce) {} }
              Pannello("telemetria", Misure.TELEMETRIA) { Telemetria(jarvis) }
              Pannello("app", Misure.APP) { AppScorciatoie(jarvis) }
              Pannello("promemoria", Misure.PROMEMORIA) { Promemoria(jarvis) }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
              Pannello("media", Misure.MEDIA) { Media(jarvis) }
              Pannello("dock", Misure.DOCK) { Dock({}, {}, {}, {}) }
              Pannello("sfera", Misure.SFERA) { Sfera(jarvis, voce) }
              Pannello("avviso", Misure.AVVISO) { Avviso(jarvis) }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
              Pannello("barra schermo", Misure.BARRA_SCHERMO) {
                BarraSchermo("In diretta · 2560×1440 a 90 fps", false, Cinema.NOMI_LUCI[0], {}, {}, {}, impostazioni = {}, mouseDelPc = false, cambiaMouse = {})
              }
            }
          }
          "conferma" -> Pannello("conferma", Misure.CONFERMA) { Conferma(jarvis, 0L) }
          "allarme" -> Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
            Pannello("sfera (sentinella)", Misure.SFERA) { Sfera(jarvis, voce) }
          }
          "cinema" -> Pannello("barra cinema", Misure.BARRA_SCHERMO) {
            BarraSchermo("Video · prova.mp4", true, Cinema.NOMI_LUCI[1], {}, {}, {}, impostazioni = {}, mouseDelPc = true, cambiaMouse = {})
          }
          else -> {
            val d = when (pagina) {
              "esplora" -> Dinamico.Esplora(percorso)
              "finestre" -> Dinamico.Finestre
              "guida" -> Dinamico.Guida
              "impostazioni" -> Dinamico.Impostazioni(it.rikyr.jarvisxr.streaming.ImpostazioniSchermo()) {}
              "finestra" -> Dinamico.Finestra(hwnd, "Finestra di prova")
              "schermo" -> Dinamico.Finestra(0, "Schermo del PC", 1).also {
                it.nota.value = "Per il refresh pieno abbina Apollo: sul PC Apollo › PIN › 1234"
              }
              else -> Dinamico.Visualizzatore(listOf(JSONObject().put("percorso", percorso)
                  .put("tipo", if (pagina == "video") "video" else "immagine")
                  .put("nome", percorso.substringAfterLast(SB))), 0)
            }
            Pannello(pagina, Misure.DINAMICO) {
              androidx.compose.runtime.CompositionLocalProvider(it.rikyr.jarvisxr.pannelli.LocalComandiFinestra provides
                  it.rikyr.jarvisxr.pannelli.ComandiFinestra({}, {}, false)) {
                PannelloDinamico(jarvis, d, apri = {}, chiudi = {}, schermo = {})
              }
            }
          }
        }
      }
    }
  }

  private fun provaConferma() = JSONObject().put("id", "prova").put("descrizione",
      "Eliminare file: C:" + SB + "Users" + SB + "rikyr" + SB + "Downloads" + SB + "vecchio-installer.exe e altri 2 file")

  @Composable
  private fun Pannello(nome: String, misura: Pair<Float, Float>, contenuto: @Composable () -> Unit) {
    Column {
      Text("$nome  ${misura.first}×${misura.second} m", color = Color(0xFFB0B8C0), fontSize = 12.sp)
      Box(Modifier.requiredSize((misura.first * Misure.DP_PER_METRO).dp, (misura.second * Misure.DP_PER_METRO).dp)) {
        contenuto()
      }
    }
  }
}
