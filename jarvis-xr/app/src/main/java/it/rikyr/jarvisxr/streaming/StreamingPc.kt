package it.rikyr.jarvisxr.streaming

import android.app.Activity
import android.content.Context
import android.graphics.Canvas
import android.graphics.Rect
import android.util.Base64
import android.util.Log
import android.view.Surface
import android.view.SurfaceHolder
import com.limelight.binding.audio.AndroidAudioRenderer
import com.limelight.binding.crypto.AndroidCryptoProvider
import com.limelight.binding.video.CrashListener
import com.limelight.binding.video.MediaCodecDecoderRenderer
import com.limelight.binding.video.MediaCodecHelper
import com.limelight.binding.video.PerfOverlayListener
import com.limelight.nvstream.NvConnection
import com.limelight.nvstream.NvConnectionListener
import com.limelight.nvstream.StreamConfiguration
import com.limelight.nvstream.http.ComputerDetails
import com.limelight.nvstream.http.NvApp
import com.limelight.nvstream.http.NvHTTP
import com.limelight.nvstream.http.PairingManager
import com.limelight.nvstream.jni.MoonBridge
import com.limelight.preferences.PreferenceConfiguration
import java.io.ByteArrayInputStream
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate

/**
 * Lo streaming del PC con il motore di Moonlight, come Moonlight XR: Apollo crea lo schermo virtuale e codifica
 * con NVENC, qui il decoder hardware del Quest disegna direttamente sulla Surface di un pannello del compositore
 * (niente copie). Tutto bloccante: va chiamato da un thread di lavoro.
 */
class StreamingPc(private val activity: Activity, private val indirizzo: () -> String) {
  private val host get() = indirizzo()
  private val prefs = activity.getSharedPreferences("streaming", Context.MODE_PRIVATE)
  private val crypto = AndroidCryptoProvider(activity)
  private var connessione: NvConnection? = null
  private var decoder: MediaCodecDecoderRenderer? = null

  /** Il certificato di Apollo salvato all'abbinamento (null = mai abbinati). */
  private var certificato: X509Certificate?
    get() =
        (prefs.getString("cert", null) ?: prefs.getString("cert_$host", null))?.let {
          CertificateFactory.getInstance("X.509")
              .generateCertificate(ByteArrayInputStream(Base64.decode(it, Base64.DEFAULT))) as X509Certificate
        }
    set(c) {
      prefs.edit().putString("cert", c?.let { Base64.encodeToString(it.encoded, Base64.NO_WRAP) }).apply()
    }

  private fun http() =
      NvHTTP(ComputerDetails.AddressTuple(host, NvHTTP.DEFAULT_HTTP_PORT), 0, ID_CLIENT, certificato, crypto)

  /**
   * Il nome della GPU per MediaCodecHelper (sceglie solo qualche correzione dei decoder). Sul Quest 3 / 3S è sempre
   * l'Adreno 740: niente contesto EGL di prova, che con eglTerminate sul display predefinito rischierebbe di togliere
   * il display alla scena del visore nello stesso processo.
   */
  private fun rendererGl(): String = "Adreno (TM) 740"

  fun abbinato(): Boolean = certificato != null && http().pairState == PairingManager.PairState.PAIRED

  /**
   * Abbinamento ad Apollo: l'utente inserisce [pin] nell'interfaccia di Apollo sul PC (pagina PIN). Blocca finché
   * Apollo non risponde. True se riuscito.
   */
  fun abbina(pin: String): Boolean {
    val h = http()
    val stato = h.pairingManager.pair(h.getServerInfo(true), pin)
    Log.i(TAG, "abbinamento con Apollo: $stato")
    if (stato == PairingManager.PairState.PAIRED) certificato = h.pairingManager.pairedCert
    return stato == PairingManager.PairState.PAIRED
  }

  fun app(): List<NvApp> = http().appList

  /** Avvia [app] sulla [surface] del pannello video con le impostazioni [imp] (come quelle di Moonlight XR). */
  fun avvia(app: NvApp, surface: Surface, imp: ImpostazioniSchermo, ascolta: NvConnectionListener) {
    val larghezza = imp.larghezza
    val altezza = imp.altezza
    val fps = imp.fps
    val bitrateKbps = imp.bitrateMbps * 1000
    val config = PreferenceConfiguration().apply {
      width = larghezza
      height = altezza
      this.fps = fps
      bitrate = bitrateKbps
      // solo "h264" forza: con HEVC o AV1 i decoder restano tutti disponibili, così se il PC non sa fare il codec
      // scelto si ripiega sul migliore che sa fare (prima: AV1 scelto, RTX 3080 Ti senza AV1 → H.264, il più pesante)
      videoFormat = if (imp.codec == "h264") PreferenceConfiguration.FormatOption.FORCE_H264
          else PreferenceConfiguration.FormatOption.AUTO
    }
    // la libreria di Moonlight vuole sapere quali decoder ci sono (e la GPU) prima di crearne uno: senza, il primo
    // avvio cade con "MediaCodecHelper must be initialized before use" e si ripiega sulla diretta normale
    MediaCodecHelper.initialize(activity, rendererGl())
    val dec = MediaCodecDecoderRenderer(activity, config, CrashListener { e -> Log.e(TAG, "decoder caduto", e) },
        0, false, false, rendererGl(), PerfOverlayListener { })
    dec.setRenderTarget(SupportoSurface(surface))
    // il PC sceglie fra quelli offerti, dal migliore: AV1, poi HEVC, poi H.264. "hevc" toglie AV1, "h264" lascia solo H.264
    val hevc = if (dec.isHevcSupported) MoonBridge.VIDEO_FORMAT_H265 else 0
    val av1 = if (dec.isAv1Supported) MoonBridge.VIDEO_FORMAT_AV1_MAIN8 else 0
    val formati = when (imp.codec) {
      "h264" -> MoonBridge.VIDEO_FORMAT_H264
      "hevc" -> MoonBridge.VIDEO_FORMAT_H264 or hevc
      else -> MoonBridge.VIDEO_FORMAT_H264 or hevc or av1
    }
    Log.i(TAG, "formati offerti: codec ${imp.codec}, hevc ${hevc != 0}, av1 ${av1 != 0}, hdr ${imp.hdr}")
    // HDR: non si chiede. Il pannello del visore mostra solo SDR (setHdrMode non fa niente): un flusso HDR10 (PQ,
    // BT.2020) uscirebbe slavato. Finché non c'è la conversione nel visore, l'interruttore HDR resta senza effetto.
    val stream = StreamConfiguration.Builder()
        .setResolution(larghezza, altezza)
        .setLaunchRefreshRate(fps)
        .setRefreshRate(fps)
        .setClientRefreshRateX100(fps * 100)
        .setApp(app)
        .setBitrate(bitrateKbps)
        .setEnableSops(true)
        .enableLocalAudioPlayback(false)
        .setMaxPacketSize(1392)
        .setRemoteConfiguration(StreamConfiguration.STREAM_CFG_AUTO)
        .setSupportedVideoFormats(formati)
        .setAttachedGamepadMask(1)
        .setAudioConfiguration(imp.audioMoonlight)
        .setColorSpace(dec.preferredColorSpace)
        .setColorRange(dec.preferredColorRange)
        .build()
    val conn = NvConnection(activity.applicationContext, ComputerDetails.AddressTuple(host, NvHTTP.DEFAULT_HTTP_PORT),
        0, ID_CLIENT, stream, crypto, certificato)
    decoder = dec
    connessione = conn
    conn.start(AndroidAudioRenderer(activity, false), dec, ascolta)
  }

  fun ferma() {
    connessione?.stop()
    connessione = null
    decoder = null
  }

  /**
   * Chiude la sessione su Apollo (come "Esci" in Moonlight). Se resta aperta, Apollo tiene attivo lo schermo virtuale e
   * il monitor vero del PC resta nero anche con il visore tolto. True se Apollo l'ha chiusa.
   */
  fun chiudiSessione(): Boolean {
    ferma()
    return esci()
  }

  /**
   * Visore tolto: prima "Esci" ad Apollo (il monitor del PC torna appena Apollo lo riceve), poi in un altro thread
   * si ferma lo streaming, che può metterci qualche secondo. Il Quest tolto dalla testa va in standby in pochi secondi
   * e la rete si ferma con lui: nel registro del 2026-11-26 la chiusura chiesta 4 s dopo è arrivata ad Apollo solo
   * quando il visore è stato rimesso, 2 minuti e 19 s dopo.
   */
  fun chiudiSubito(): Boolean {
    val c = connessione
    connessione = null
    decoder = null
    if (c != null) Thread({ runCatching { c.stop() } }, "ferma-streaming").start()
    return esci()
  }

  private fun esci(): Boolean = try {
    if (certificato == null) false else http().quitApp().also { Log.i(TAG, "sessione di Apollo chiusa: $it") }
  } catch (e: Exception) {
    Log.w(TAG, "sessione di Apollo non chiusa: ${e.message}")
    false
  }

  val conn: NvConnection? get() = connessione

  /** Il decoder di Moonlight vuole un SurfaceHolder: usa solo getSurface(). */
  private class SupportoSurface(private val s: Surface) : SurfaceHolder {
    override fun getSurface(): Surface = s
    override fun addCallback(callback: SurfaceHolder.Callback?) {}
    override fun removeCallback(callback: SurfaceHolder.Callback?) {}
    override fun isCreating(): Boolean = false
    @Deprecated("Deprecated in Java") override fun setType(type: Int) {}
    override fun setFixedSize(width: Int, height: Int) {}
    override fun setSizeFromLayout() {}
    override fun setFormat(format: Int) {}
    override fun setKeepScreenOn(screenOn: Boolean) {}
    override fun lockCanvas(): Canvas? = null
    override fun lockCanvas(dirty: Rect?): Canvas? = null
    override fun unlockCanvasAndPost(canvas: Canvas?) {}
    override fun getSurfaceFrame(): Rect = Rect()
  }

  companion object {
    const val TAG = "JarvisXR"
    private const val ID_CLIENT = "0123456789ABCDEF"
    fun pin(): String = PairingManager.generatePinString()
  }
}
