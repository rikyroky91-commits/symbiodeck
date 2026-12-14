package it.rikyr.jarvisxr.jarvis

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject

/**
 * Il collegamento con Jarvis e con il pannello del PC, come web/xr.js: stessi indirizzi, stessi eventi. Quando il PC
 * espone l'HTTPS con certificato fissato (porta 47443) lo usa sempre con pinning SPKI (SicurezzaXr); resta il
 * fallback HTTP sulla 47800 solo se non è mai stata fissata un'impronta e il PC non ha HTTPS.
 */
class Jarvis(context: Context, predefinito: String) {
  private val prefs = context.getSharedPreferences("jarvis", Context.MODE_PRIVATE)
  /** Indirizzo del PC: l'ultimo che ha risposto (salvato), se no [predefinito]; se non risponde si cerca ([trovaPc]). */
  @Volatile var pc: String = prefs.getString("pc", null) ?: predefinito
    private set
  @Volatile var impronta: String = prefs.getString("impronta", null) ?: ""
    private set
  @Volatile var portaHttps: Int = prefs.getInt("porta_https", 47443)
    private set
  val base get() = if (impronta.isNotEmpty()) "https://$pc:$portaHttps" else "http://$pc:47800"
  var token: String
    get() = prefs.getString("token", null)
        ?: prefs.all.entries.firstOrNull { it.key.startsWith("token_") && (it.value as? String).orEmpty().isNotEmpty() }
            ?.value as? String ?: ""     // versioni vecchie: la chiave era per indirizzo
    set(v) { prefs.edit().putString("token", v).apply() }

  init {
    SicurezzaXr.installaPredefinito { impronta }
  }

  private fun salvaRete(nuovoPc: String, nuovaImpronta: String? = null, nuovaPorta: Int? = null) {
    pc = nuovoPc
    val ed = prefs.edit().putString("pc", nuovoPc)
    if (!nuovaImpronta.isNullOrEmpty()) {
      impronta = nuovaImpronta
      ed.putString("impronta", nuovaImpronta)
    }
    if (nuovaPorta != null && nuovaPorta > 0) {
      portaHttps = nuovaPorta
      ed.putInt("porta_https", nuovaPorta)
    }
    ed.apply()
  }

  /**
   * Il PC risponde all'indirizzo che si conosce? Se no lo si cerca in rete come fa il tablet: broadcast UDP
   * "PANNELLO-PC?" sulla porta 47801. Se l'impronta è già fissata accetta solo il PC con quell'impronta; se c'è
   * un token senza impronta la verifica prima via HMAC (/api/abbina/conferma) senza inviare il token.
   */
  fun trovaPc(): Boolean {
    val portaAttiva = if (impronta.isNotEmpty()) portaHttps else 47800
    if (raggiungibile(pc, portaAttiva)) return true
    val risposta = runCatching { cercaInRete() }.onFailure { Log.i(TAG, "ricerca del PC: ${it.message}") }.getOrNull()
        ?: return false
    val ip = risposta.first
    val info = risposta.second
    val impRete = info.optString("impronta", "")
    val pHttps = info.optInt("https", 47443)
    if (impronta.isNotEmpty()) {
      if (!SicurezzaXr.uguali(impRete, impronta)) {
        Log.w(TAG, "risposta UDP da $ip ignorata: impronta diversa da quella fissata")
        return false
      }
      Log.i(TAG, "PC trovato in rete (TLS fissato): $ip:$pHttps")
      salvaRete(ip, nuovaPorta = pHttps)
      return true
    }
    if (token.isNotEmpty() && impRete.isNotEmpty() && pHttps > 0) {
      if (!verificaHmac(ip, pHttps, impRete)) {
        Log.w(TAG, "risposta UDP da $ip non ha superato la verifica HMAC")
        return false
      }
      Log.i(TAG, "PC verificato via HMAC e migrato a HTTPS: $ip:$pHttps")
      salvaRete(ip, impRete, pHttps)
      return true
    }
    if (token.isNotEmpty() && impRete.isEmpty()) {
      Log.i(TAG, "PC trovato in rete (HTTP legacy): $ip")
      salvaRete(ip)
      return true
    }
    return false
  }

  private fun verificaHmac(ip: String, porta: Int, impCand: String): Boolean = runCatching {
    val nonce = SicurezzaXr.nuovoNonce()
    val cli = SicurezzaXr.clientFissato(httpBase, { impCand }, soloQuesta = impCand)
    val req = Request.Builder().url("https://$ip:$porta/api/abbina/conferma?n=$nonce").build()
    cli.newCall(req).execute().use { r ->
      if (!r.isSuccessful) return@runCatching false
      val firma = JSONObject(r.body?.string() ?: "{}").optString("firma", "")
      SicurezzaXr.uguali(firma, SicurezzaXr.firmaConferma(token, nonce, impCand))
    }
  }.getOrDefault(false)

  private fun raggiungibile(ip: String, porta: Int) = ip.isNotEmpty() && try {
    java.net.Socket().use { it.connect(java.net.InetSocketAddress(ip, porta), 1500) }
    true
  } catch (e: java.io.IOException) { false }

  private fun cercaInRete(): Pair<String, JSONObject>? {
    java.net.DatagramSocket().use { s ->
      s.broadcast = true
      s.soTimeout = 1500
      val domanda = "PANNELLO-PC?".toByteArray()
      s.send(java.net.DatagramPacket(domanda, domanda.size, java.net.InetAddress.getByName("255.255.255.255"), 47801))
      val buf = ByteArray(2048)
      val p = java.net.DatagramPacket(buf, buf.size)
      s.receive(p)
      val r = JSONObject(String(buf, 0, p.length, Charsets.UTF_8))
      return if (r.optInt("pannello") == 1) (p.address.hostAddress ?: return null) to r else null
    }
  }

  private val httpBase: OkHttpClient = OkHttpClient.Builder()
      .connectTimeout(4, TimeUnit.SECONDS)
      .readTimeout(30, TimeUnit.SECONDS)
      .build()
  val http: OkHttpClient = SicurezzaXr.clientFissato(httpBase, { impronta })
  /** Per i flussi senza fine (eventi, voce): niente scadenza di lettura. */
  val httpFlusso: OkHttpClient = http.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).build()

  // ---------------------------------------------------------------- stato osservabile (come S in xr.js)
  data class Messaggio(val tipo: String, var testo: String)
  val stato = mutableStateOf("riposo")
  val livello = mutableStateOf(0f)
  val messaggi = mutableStateListOf<Messaggio>()
  val impostazioni = mutableStateOf(JSONObject())
  val promemoria = mutableStateOf(JSONArray())
  val conferma = mutableStateOf<JSONObject?>(null)
  /** Sentinella del tablet: {"attiva", "armata"} (evento "allarme" di Jarvis). Attiva = la sfera è un allarme. */
  val allarme = mutableStateOf<JSONObject?>(null)
  val emergenza = mutableStateOf(false)
  val dettatura = mutableStateOf(false)
  val avviso = mutableStateOf<Pair<String, Long>?>(null)
  val jarvisOk = mutableStateOf(false)
  val pannelloOk = mutableStateOf(false)
  val pc_stato = mutableStateOf(JSONObject())          // telemetria del pannello (una al secondo)
  val storiaFps = mutableStateListOf<Float?>()          // ultimi 90 s, come S.storia in xr.js
  val storiaGpu = mutableStateListOf<Float?>()
  val config = mutableStateOf(JSONObject())            // app e scorciatoie del tablet
  val codiceAbbinamento = mutableStateOf<String?>(null)
  private var corrente: Messaggio? = null
  private val principale = Handler(Looper.getMainLooper())

  /** Altri che vogliono gli eventi (visore, telecamera, …). */
  var suEvento: ((JSONObject) -> Unit)? = null

  // ---------------------------------------------------------------- richieste
  private fun richiesta(percorso: String) = Request.Builder().url(base + percorso).header("X-Token", token)

  fun get(percorso: String): JSONObject {
    http.newCall(richiesta(percorso).build()).execute().use { r ->
      val corpo = r.body?.string() ?: "{}"
      if (!r.isSuccessful) throw IOException(JSONObject(corpo).optString("errore", "errore ${r.code}"))
      return JSONObject(corpo)
    }
  }

  fun post(percorso: String, dati: JSONObject = JSONObject()): JSONObject {
    val req = richiesta(percorso).post(dati.toString().toRequestBody(JSON)).build()
    http.newCall(req).execute().use { r ->
      val corpo = r.body?.string() ?: "{}"
      if (!r.isSuccessful) throw IOException(runCatching { JSONObject(corpo).optString("errore") }.getOrNull()
          ?: "errore ${r.code}")
      return runCatching { JSONObject(corpo) }.getOrDefault(JSONObject())
    }
  }

  fun postBinario(percorso: String, dati: ByteArray, tipo: String) {
    val req = richiesta(percorso).post(dati.toRequestBody(tipo.toMediaType())).build()
    http.newCall(req).execute().use { r -> if (!r.isSuccessful) throw IOException("errore ${r.code}") }
  }

  /** Come [postBinario] ma con la risposta (il ritaglio della bacchetta). */
  fun postBinarioJson(percorso: String, dati: ByteArray, tipo: String): JSONObject {
    val req = richiesta(percorso).post(dati.toRequestBody(tipo.toMediaType())).build()
    http.newCall(req).execute().use { r ->
      val corpo = r.body?.string() ?: "{}"
      val j = runCatching { JSONObject(corpo) }.getOrDefault(JSONObject())
      if (!r.isSuccessful) throw IOException(j.optString("errore").let {
        if (it.isEmpty() || it == "non trovato") "il PC non conosce la bacchetta (${r.code}): aggiorna Jarvis" else it })
      return j
    }
  }

  /** Senza aspettare: errori nel registro (pulsanti, battito, …). */
  fun manda(percorso: String, dati: JSONObject = JSONObject()) {
    thread(name = "jarvis-manda") {
      try { post(percorso, dati) } catch (e: Exception) { Log.w(TAG, "$percorso: ${e.message}") }
    }
  }

  // ---------------------------------------------------------------- abbinamento col codice (come xr.js abbina())
  /** Senza chiave, o con una chiave rifiutata: chiede il collegamento e aspetta il sì sul tablet. Bloccante. */
  fun abbina(): Boolean {
    if (token.isNotEmpty()) {
      val ok = runCatching { get("/api/config") }.isSuccess
      if (ok) return true
      token = ""
    }
    var cli = http
    var urlBase = base
    var impCand = ""
    var portaCand = 47443
    if (impronta.isEmpty()) {
      val info = runCatching { cercaInRete() }.getOrNull()
      if (info != null) {
        val (ipRete, json) = info
        impCand = json.optString("impronta", "")
        portaCand = json.optInt("https", 47443)
        if (impCand.isNotEmpty() && portaCand > 0) {
          cli = SicurezzaXr.clientFissato(httpBase, { impCand }, soloQuesta = impCand)
          urlBase = "https://$ipRete:$portaCand"
          salvaRete(ipRete)
        }
      }
    }
    val r = Request.Builder().url("$urlBase/api/xr/abbina").post(ByteArray(0).toRequestBody(null)).build()
    val richiesta = cli.newCall(r).execute().use { JSONObject(it.body?.string() ?: "{}") }
    val id = richiesta.optString("id")
    if (id.isEmpty()) throw IOException(richiesta.optString("errore", "abbinamento non disponibile"))
    principale.post { codiceAbbinamento.value = richiesta.optString("codice") }
    try {
      while (true) {
        Thread.sleep(1500)
        val e = cli.newCall(Request.Builder().url("$urlBase/api/xr/abbina?id=$id").build()).execute()
            .use { JSONObject(it.body?.string() ?: "{}") }
        if (e.optString("token").isNotEmpty()) {
          if (impCand.isNotEmpty()) salvaRete(pc, impCand, portaCand)
          token = e.getString("token")
          return true
        }
        if (e.optString("stato") in setOf("no", "scaduta", "sconosciuta")) return false
      }
    } finally {
      principale.post { codiceAbbinamento.value = null }
    }
  }

  // ---------------------------------------------------------------- flussi di eventi (SSE) con riconnessione
  fun avviaFlussi() {
    flusso("/jarvis/flusso?xr=1", jarvisOk) { eventoJarvis(it) }
    flusso("/api/flusso", pannelloOk) { d ->
      pc_stato.value = d
      fun metti(l: MutableList<Float?>, v: Double?) {
        l.add(v?.takeIf { !it.isNaN() }?.toFloat())
        while (l.size > 90) l.removeAt(0)
      }
      metti(storiaFps, d.optJSONObject("fps")?.optDouble("ora", Double.NaN))
      metti(storiaGpu, d.optJSONObject("gpu")?.optDouble("carico", Double.NaN))
    }
    thread(name = "jarvis-config", isDaemon = true) {
      while (true) {
        runCatching { get("/api/config") }.onSuccess { c -> principale.post { config.value = c } }
        Thread.sleep(60_000)
      }
    }
  }

  private fun flusso(percorso: String, ok: androidx.compose.runtime.MutableState<Boolean>, su: (JSONObject) -> Unit) {
    thread(name = "flusso $percorso", isDaemon = true) {
      while (true) {
        try {
          httpFlusso.newCall(richiesta(percorso).build()).execute().use { r ->
            if (!r.isSuccessful) throw IOException("errore ${r.code}")
            principale.post { ok.value = true }
            val sorgente = r.body!!.source()
            val dati = StringBuilder()
            while (!sorgente.exhausted()) {
              val riga = sorgente.readUtf8Line() ?: break
              if (riga.startsWith("data:")) dati.append(riga.removePrefix("data:").trim())
              else if (riga.isEmpty() && dati.isNotEmpty()) {
                val testo = dati.toString()
                // lo stato di Compose si aggiorna sul thread principale
                principale.post {
                  runCatching { su(JSONObject(testo)) }.onFailure { Log.w(TAG, "evento: ${it.message}") }
                }
                dati.clear()
              }
            }
          }
        } catch (e: Exception) {
          Log.i(TAG, "flusso $percorso: ${e.message}")
        }
        principale.post { ok.value = false }
        Thread.sleep(2000)   // Jarvis riavviato o rete caduta: ci si ricollega
      }
    }
  }

  /** Gli eventi di Jarvis, come eventoJarvis() in xr.js. */
  private fun eventoJarvis(d: JSONObject) {
    d.optJSONObject("tutto")?.let { s ->
      impostazioni.value = s.optJSONObject("impostazioni") ?: JSONObject()
      stato.value = s.optString("stato", "riposo")
      promemoria.value = s.optJSONArray("promemoria") ?: JSONArray()
      emergenza.value = s.optJSONObject("emergenza")?.optBoolean("attiva") == true
      conferma.value = s.optJSONObject("conferma")
      allarme.value = s.optJSONObject("allarme")
      suEvento?.invoke(JSONObject().put("ricollegato", true))
      return
    }
    if (d.has("stato")) stato.value = d.getString("stato")
    if (d.has("allarme")) allarme.value = d.optJSONObject("allarme")
    if (d.has("livello")) livello.value = d.optDouble("livello", 0.0).toFloat()
    if (d.has("utente")) { corrente = null; aggiungi("utente", d.getString("utente")) }
    if (d.has("jarvis_pezzo")) {
      val c = corrente ?: Messaggio("jarvis", "").also { corrente = it; messaggi.add(it) }
      c.testo += d.getString("jarvis_pezzo")
      messaggi[messaggi.lastIndex] = messaggi.last().copy()   // ridisegno
    }
    if (d.has("jarvis")) {
      val c = corrente
      if (c != null) { c.testo = d.getString("jarvis"); messaggi[messaggi.lastIndex] = c.copy() }
      else aggiungi("jarvis", d.getString("jarvis"))
      corrente = null
    }
    if (d.has("fine")) corrente = null
    if (d.has("azione")) { corrente = null; aggiungi("azione", d.getString("azione")) }
    if (d.has("errore")) aggiungi("errore", d.getString("errore"))
    if (d.has("conferma")) conferma.value = d.optJSONObject("conferma")
    if (d.has("impostazioni")) impostazioni.value = d.getJSONObject("impostazioni")
    if (d.has("emergenza")) emergenza.value = d.optJSONObject("emergenza")?.optBoolean("attiva") == true
    if (d.has("promemoria")) promemoria.value = d.optJSONArray("promemoria") ?: JSONArray()
    if (d.has("avviso")) mostraAvviso(d.getString("avviso"))
    if (d.has("dettatura")) dettatura.value = d.optBoolean("dettatura")
    if (d.has("nuova")) messaggi.clear()
    suEvento?.invoke(d)
  }

  private fun aggiungi(tipo: String, testo: String) {
    messaggi.add(Messaggio(tipo, testo))
    while (messaggi.size > 60) messaggi.removeAt(0)
  }

  fun mostraAvviso(testo: String) { avviso.value = testo to System.currentTimeMillis() }

  companion object {
    const val TAG = "JarvisXR"
    private val JSON = "application/json".toMediaType()
  }
}
