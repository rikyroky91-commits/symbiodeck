package it.rikyr.jarvisxr.jarvis

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.util.Log
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.EOFException
import kotlin.concurrent.thread
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request

/**
 * La voce col visore addosso, come web/xr.js: "pizzica e tieni la sfera" registra dal microfono del Quest e manda
 * la frase intera a Jarvis (POST /jarvis/voce, PCM 16 bit 16 kHz); le risposte arrivano da
 * GET /jarvis/altoparlante-visore (trame [tipo 1 byte][lunghezza 4 byte][dati]: 1 = PCM 24 kHz, 3 = taci) e
 * escono dallo speaker del Quest.
 */
class Voce(private val jarvis: Jarvis) {
  @Volatile var registra = false
    private set
  @Volatile private var ascolta = false
  @Volatile var livelloMicrofono = 0f
    private set
  private var traccia: AudioTrack? = null
  @Volatile private var butta = false          // la registrazione in corso non va mandata

  // ---------------------------------------------------------------- microfono (premi e parla)
  @SuppressLint("MissingPermission")   // RECORD_AUDIO chiesto dall'attività prima
  fun iniziaParlato(): Boolean {
    if (registra) return true
    // l'ascolto continuo ("Hey Jarvis") lascia il microfono prima: due registrazioni insieme si rubano l'audio
    occupato = true
    val fine = System.currentTimeMillis() + 500
    while (ascoltoInCorso && System.currentTimeMillis() < fine) Thread.sleep(20)
    val min = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    val rec = try {
      AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, AudioFormat.CHANNEL_IN_MONO,
          AudioFormat.ENCODING_PCM_16BIT, maxOf(min, 16000))
    } catch (e: Exception) {
      jarvis.mostraAvviso("Microfono non disponibile: ${e.message}")
      occupato = false
      return false
    }
    if (rec.state != AudioRecord.STATE_INITIALIZED) {
      jarvis.mostraAvviso("Microfono non disponibile")
      rec.release()
      occupato = false
      return false
    }
    butta = false
    registra = true
    occupato = false
    it.rikyr.jarvisxr.Suoni.inizio()
    thread(name = "microfono") {
      val frase = ByteArrayOutputStream()
      val buf = ByteArray(3200)
      rec.startRecording()
      try {
        while (registra) {
          val n = rec.read(buf, 0, buf.size)
          if (n <= 0) continue
          frase.write(buf, 0, n)
          var s = 0.0
          var i = 0
          while (i + 1 < n) {
            val v = ((buf[i + 1].toInt() shl 8) or (buf[i].toInt() and 0xff)).toShort() / 32768.0
            s += v * v
            i += 16
          }
          livelloMicrofono = Math.sqrt(s / (n / 16).coerceAtLeast(1)).toFloat()
        }
      } finally {
        rec.stop()
        rec.release()
        livelloMicrofono = 0f
      }
      if (butta) return@thread
      val pcm = frase.toByteArray()
      if (pcm.size < 16000 * 2 * 35 / 100) {   // meno di 0,35 s
        jarvis.mostraAvviso("Troppo breve: tieni il pizzico mentre parli")
        return@thread
      }
      try {
        jarvis.postBinario("/jarvis/voce", pcm, "application/octet-stream")
      } catch (e: Exception) {
        jarvis.mostraAvviso("Jarvis non raggiungibile: ${e.message}")
      }
    }
    return true
  }

  /** Smette di registrare senza mandare niente (il gesto non era per Jarvis). */
  fun annullaParlato() {
    butta = true
    registra = false
  }

  fun fineParlato() {
    if (registra) it.rikyr.jarvisxr.Suoni.fine()
    registra = false
  }

  // ---------------------------------------------------------------- "Hey Jarvis" senza toccare niente
  /**
   * Ascolto continuo: il microfono del Quest va al PC come quello del tablet (POST /jarvis/microfono?da=visore,
   * PCM 16 kHz a pezzi), dove la parola chiave "Hey Jarvis" è verificata. Cancellazione dell'eco e riduzione del rumore
   * di Android, così la voce di Jarvis dallo speaker non torna indietro; il PC comunque non lo ascolta mentre Jarvis
   * parla. Si ferma da solo mentre tieni la sfera (quella registrazione ha il microfono per sé).
   */
  @Volatile private var sempre = false
  @Volatile private var occupato = false            // una registrazione "premi e parla" sta per partire
  @Volatile var ascoltoInCorso = false
    private set
  /** Scelta dell'utente (pulsante 🎙 HEY JARVIS nella conversazione); la salva l'attività. */
  val heyJarvis = androidx.compose.runtime.mutableStateOf(true)

  private val generazione = java.util.concurrent.atomic.AtomicInteger()

  @Synchronized fun avviaAscolto() {
    if (sempre) return
    sempre = true
    val mia = generazione.incrementAndGet()        // un solo filo d'ascolto: quelli vecchi escono
    thread(name = "ascolto", isDaemon = true) {
      while (sempre && generazione.get() == mia) {
        if (registra || occupato || jarvis.token.isEmpty()) { Thread.sleep(150); continue }
        try { ascoltaFinche(mia) } catch (e: Exception) { Log.i(Jarvis.TAG, "ascolto: ${e.message}") }
        ascoltoInCorso = false
        if (sempre && !registra && generazione.get() == mia) Thread.sleep(2000)
      }
    }
  }

  @Synchronized fun fermaAscolto() { sempre = false; generazione.incrementAndGet() }

  @SuppressLint("MissingPermission")
  private fun ascoltaFinche(mia: Int) {
    val min = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, 16000, AudioFormat.CHANNEL_IN_MONO,
        AudioFormat.ENCODING_PCM_16BIT, maxOf(min, 6400))
    if (rec.state != AudioRecord.STATE_INITIALIZED) { rec.release(); throw IllegalStateException("microfono occupato") }
    val eco = if (android.media.audiofx.AcousticEchoCanceler.isAvailable())
      android.media.audiofx.AcousticEchoCanceler.create(rec.audioSessionId)?.apply { enabled = true } else null
    val rumore = if (android.media.audiofx.NoiseSuppressor.isAvailable())
      android.media.audiofx.NoiseSuppressor.create(rec.audioSessionId)?.apply { enabled = true } else null
    try {
      rec.startRecording()
      val corpo = object : okhttp3.RequestBody() {
        override fun contentType() = "application/octet-stream".toMediaType()
        override fun contentLength() = -1L                          // a pezzi, finché si ascolta
        override fun writeTo(sink: okio.BufferedSink) {
          val buf = ByteArray(1280)                                 // 40 ms
          if (generazione.get() != mia) return             // superato da un ascolto più nuovo
          ascoltoInCorso = true
          Log.i(Jarvis.TAG, "ascolto continuo: microfono del Quest al PC (eco ${eco != null}, rumore ${rumore != null})")
          while (sempre && !registra && !occupato && generazione.get() == mia) {
            val n = rec.read(buf, 0, buf.size)
            if (n > 0) { sink.write(buf, 0, n); sink.flush() }
          }
        }
      }
      val req = Request.Builder().url(jarvis.base + "/jarvis/microfono?da=visore").header("X-Token", jarvis.token)
          .post(corpo).build()
      jarvis.httpFlusso.newCall(req).execute().close()
    } finally {
      runCatching { rec.stop() }
      rec.release()
      eco?.release()
      rumore?.release()
    }
  }

  // ---------------------------------------------------------------- speaker (voce di Jarvis dal Quest)
  fun avviaAltoparlante() {
    if (ascolta) return
    ascolta = true
    thread(name = "altoparlante", isDaemon = true) {
      while (ascolta) {
        try {
          val req = Request.Builder().url(jarvis.base + "/jarvis/altoparlante-visore").header("X-Token", jarvis.token).build()
          jarvis.httpFlusso.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw java.io.IOException("errore ${r.code}")
            Log.i(Jarvis.TAG, "voce di Jarvis dal visore")
            val dentro = DataInputStream(r.body!!.byteStream())
            val buf = ByteArray(256 * 1024)
            while (ascolta) {
              val tipo = dentro.readUnsignedByte()
              val n = dentro.readInt()
              if (n < 0 || n > buf.size) throw java.io.IOException("trama troppo grande: $n")
              dentro.readFully(buf, 0, n)
              when (tipo) {
                1 -> suona(buf, n)
                3 -> taci()
              }
            }
          }
        } catch (e: EOFException) {
          Log.i(Jarvis.TAG, "altoparlante: Jarvis ha chiuso")
        } catch (e: Exception) {
          Log.i(Jarvis.TAG, "altoparlante: ${e.message}")
        }
        if (ascolta) Thread.sleep(1500)   // Jarvis riavviato: ci si ricollega
      }
    }
  }

  fun fermaAltoparlante() {
    ascolta = false
    taci()
  }

  private fun suona(pcm: ByteArray, n: Int) {
    val t = traccia ?: AudioTrack.Builder()
        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
        .setAudioFormat(AudioFormat.Builder().setSampleRate(24000).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
        .setBufferSizeInBytes(24000)   // ~0,5 s
        .setTransferMode(AudioTrack.MODE_STREAM)
        .build().also { it.play(); traccia = it }
    t.write(pcm, 0, n)
  }

  private fun taci() {
    traccia?.apply { pause(); flush(); play() }
  }
}
