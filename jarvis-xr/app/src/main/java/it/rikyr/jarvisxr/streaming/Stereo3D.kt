package it.rikyr.jarvisxr.streaming

import android.content.Context
import android.graphics.SurfaceTexture
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLExt
import android.opengl.EGLSurface
import android.opengl.GLES11Ext
import android.opengl.GLES30
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Log
import android.view.Surface
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.channels.FileChannel
import kotlin.math.exp
import org.tensorflow.lite.Interpreter
import org.tensorflow.lite.gpu.GpuDelegate
import org.tensorflow.lite.gpu.GpuDelegateFactory

/**
 * Il 3D di Moonlight XR dentro Jarvis XR (porting del suo renderer, GPL-3; shader da xr_shaders.c):
 *
 *     decoder → SurfaceTexture (texture esterna)
 *             → copia ridotta (media 4×4) e lettura, ZipDepth sul suo filo: 512×288 sulla GPU, se no 256×256 int8
 *               sulla CPU (come su XR2 Gen 1)
 *             → mappa mediata nel tempo per texel (30 ms) e intervallo (150 ms), da capo a ogni cambio di scena;
 *               il colore della copia resta accanto alla profondità (rgb = guida, a = profondità)
 *             → profondità ricampionata a un quarto della risoluzione guidata dal colore (bordi sugli oggetti)
 *             → ricerca degli spostamenti con le occlusioni (vince la superficie più vicina), poi il "gather warp"
 *               per ogni occhio e i comandi immagine (luminosità, contrasto, gamma, saturazione)
 *             → i due occhi fianco a fianco sulla Surface del pannello (StereoMode.LeftRight)
 *
 * Con [mono] niente profondità: un solo disegno a tutta larghezza, per i comandi immagine in 2D (o sui contenuti già
 * fianco a fianco / sopra e sotto).
 */
class Stereo3D(
    private val context: Context,
    private val uscita: Surface,
    private val larghezza: Int,
    private val altezza: Int,
    @Volatile var separazione: Int = 6,      // millesimi della larghezza (ZipDepth in Moonlight XR)
    @Volatile var convergenza: Int = 50,     // 0..100, 50 = sul piano dello schermo
    @Volatile var immagine: Immagine = Immagine(),
    private val mono: Boolean = false,
) {
  /** Comandi immagine come in Moonlight XR: luminosità −50..50, contrasto 50..150, gamma 50..200, saturazione 0..200. */
  data class Immagine(val luminosita: Int = 0, val contrasto: Int = 100, val gamma: Int = 100, val saturazione: Int = 100) {
    val neutra get() = luminosita == 0 && contrasto == 100 && gamma == 100 && saturazione == 100
  }

  /** La Surface su cui deve disegnare il decoder (pronta dopo [avvia]). */
  lateinit var ingresso: Surface
    private set

  private val filoGl = HandlerThread("3d-gl").apply { start() }
  private val gl = Handler(filoGl.looper)
  private val filoProf = HandlerThread("3d-profondita").apply { start() }
  private val prof = Handler(filoProf.looper)

  private var display: EGLDisplay = EGL14.EGL_NO_DISPLAY
  private var config: EGLConfig? = null
  private var contesto: EGLContext = EGL14.EGL_NO_CONTEXT
  private var superficie: EGLSurface = EGL14.EGL_NO_SURFACE
  private var texVideo = 0
  private var texMappa = 0        // rgb = colore guida, a = profondità (dal basso, come GL)
  private var texPiatta = 0       // 1×1 a profondità 0,5 per il 2D
  private var texPiccolo = 0
  private var fboPiccolo = 0
  private var texSu = 0           // profondità ricampionata, un quarto della risoluzione
  private var fboSu = 0
  private var texSpost = 0        // spostamenti per occhio (r, g), stessa risoluzione
  private var fboSpost = 0
  private var progWarp = 0
  private var progRiduci = 0
  private var progSu = 0
  private var progSpost = 0
  private val latoSu = maxOf(1, larghezza / 4)
  private val altoSu = maxOf(1, altezza / 4)
  private lateinit var st: SurfaceTexture
  private val matrice = FloatArray(16)
  @Volatile private var acceso = false
  @Volatile private var mappaPronta = false

  // modello
  private var interprete: Interpreter? = null
  private var delegato: GpuDelegate? = null
  private var contestoProf: EGLContext = EGL14.EGL_NO_CONTEXT
  private var superficieProf: EGLSurface = EGL14.EGL_NO_SURFACE
  @Volatile private var latoIn = 256
  @Volatile private var altoIn = 256
  @Volatile private var profOccupato = false
  private var ultimaProf = 0L
  private val periodoProf = 50L                // ms: 20 mappe al secondo come Moonlight XR
  private var mappa: FloatArray? = null
  private var guidaPrima: ByteArray? = null
  private var basso = 0f
  private var alto = 1f
  private var tempoMappa = 0L
  private var sullaGpu = false
  private var totFotogrammi = 0
  private var totMappe = 0
  private var msInferenza = 0L

  fun avvia(): Boolean {
    var ok = false
    val pronto = java.util.concurrent.CountDownLatch(1)
    gl.post {
      ok = runCatching { preparaGl() }.onFailure { Log.e(TAG, "3D: GL non pronto", it) }.isSuccess
      pronto.countDown()
    }
    pronto.await()
    if (!ok) return false
    if (!mono) prof.post { runCatching { caricaModello() }.onFailure { Log.e(TAG, "3D: modello non caricato", it) } }
    acceso = true
    return true
  }

  fun ferma() {
    Log.i(TAG, "3D: fermo dopo $totFotogrammi fotogrammi e $totMappe mappe (" + (if (sullaGpu) "GPU" else "CPU") +
        ", ultima inferenza $msInferenza ms, ${latoIn}x$altoIn)")
    acceso = false
    gl.post {
      runCatching { st.release() }
      runCatching { ingresso.release() }
      if (display != EGL14.EGL_NO_DISPLAY) {
        EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
        EGL14.eglDestroySurface(display, superficie)
        EGL14.eglDestroyContext(display, contesto)
        // niente eglTerminate: il display predefinito è lo stesso della scena del visore
      }
      filoGl.quitSafely()
    }
    prof.post {
      runCatching { interprete?.close() }
      runCatching { delegato?.close() }
      interprete = null
      if (contestoProf != EGL14.EGL_NO_CONTEXT) {
        EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
        EGL14.eglDestroySurface(display, superficieProf)
        EGL14.eglDestroyContext(display, contestoProf)
      }
      filoProf.quitSafely()
    }
  }

  // ---------------------------------------------------------------- GL
  private fun preparaGl() {
    display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
    val v = IntArray(2)
    check(EGL14.eglInitialize(display, v, 0, v, 1)) { "eglInitialize" }
    val attr = intArrayOf(EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
        EGL14.EGL_RENDERABLE_TYPE, EGLExt.EGL_OPENGL_ES3_BIT_KHR, EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT or EGL14.EGL_PBUFFER_BIT,
        EGL14.EGL_NONE)
    val cfg = arrayOfNulls<EGLConfig>(1)
    val n = IntArray(1)
    check(EGL14.eglChooseConfig(display, attr, 0, cfg, 0, 1, n, 0) && n[0] > 0) { "eglChooseConfig" }
    config = cfg[0]
    contesto = EGL14.eglCreateContext(display, cfg[0], EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 3, EGL14.EGL_NONE), 0)
    superficie = EGL14.eglCreateWindowSurface(display, cfg[0], uscita, intArrayOf(EGL14.EGL_NONE), 0)
    check(EGL14.eglMakeCurrent(display, superficie, superficie, contesto)) { "eglMakeCurrent" }

    val t = IntArray(6)
    GLES30.glGenTextures(6, t, 0)
    texVideo = t[0]; texMappa = t[1]; texPiatta = t[2]; texPiccolo = t[3]; texSu = t[4]; texSpost = t[5]
    GLES30.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, texVideo)
    for ((k, v2) in listOf(GLES30.GL_TEXTURE_MIN_FILTER to GLES30.GL_LINEAR, GLES30.GL_TEXTURE_MAG_FILTER to GLES30.GL_LINEAR,
        GLES30.GL_TEXTURE_WRAP_S to GLES30.GL_CLAMP_TO_EDGE, GLES30.GL_TEXTURE_WRAP_T to GLES30.GL_CLAMP_TO_EDGE)) {
      GLES30.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, k, v2)
    }
    GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, texPiatta)
    GLES30.glTexImage2D(GLES30.GL_TEXTURE_2D, 0, GLES30.GL_RGBA8, 1, 1, 0, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE,
        ByteBuffer.allocateDirect(4).put(byteArrayOf(127, 127, 127, 127)).also { it.position(0) })
    parametri2d()
    fboPiccolo = fbo(texPiccolo, latoIn, altoIn)
    fboSu = fbo(texSu, latoSu, altoSu)
    fboSpost = fbo(texSpost, latoSu, altoSu)

    progWarp = programma(VERTICI, WARP)
    progRiduci = programma(VERTICI, RIDUCI)
    progSu = programma(VERTICI, RICAMPIONA)
    progSpost = programma(VERTICI, SPOSTAMENTI)

    st = SurfaceTexture(texVideo)
    st.setDefaultBufferSize(larghezza, altezza)
    st.setOnFrameAvailableListener({ disegna() }, gl)
    ingresso = Surface(st)
  }

  private fun parametri2d() {
    GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MIN_FILTER, GLES30.GL_LINEAR)
    GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MAG_FILTER, GLES30.GL_LINEAR)
    GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_CLAMP_TO_EDGE)
    GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_T, GLES30.GL_CLAMP_TO_EDGE)
  }

  private fun fbo(tex: Int, w: Int, h: Int): Int {
    GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, tex)
    GLES30.glTexImage2D(GLES30.GL_TEXTURE_2D, 0, GLES30.GL_RGBA8, w, h, 0, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, null)
    parametri2d()
    val f = IntArray(1)
    GLES30.glGenFramebuffers(1, f, 0)
    GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, f[0])
    GLES30.glFramebufferTexture2D(GLES30.GL_FRAMEBUFFER, GLES30.GL_COLOR_ATTACHMENT0, GLES30.GL_TEXTURE_2D, tex, 0)
    check(GLES30.glCheckFramebufferStatus(GLES30.GL_FRAMEBUFFER) == GLES30.GL_FRAMEBUFFER_COMPLETE) { "framebuffer" }
    GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
    return f[0]
  }

  private fun programma(vs: String, fs: String): Int {
    fun shader(tipo: Int, src: String): Int {
      val s = GLES30.glCreateShader(tipo)
      GLES30.glShaderSource(s, src)
      GLES30.glCompileShader(s)
      val ok = IntArray(1)
      GLES30.glGetShaderiv(s, GLES30.GL_COMPILE_STATUS, ok, 0)
      check(ok[0] != 0) { "shader: " + GLES30.glGetShaderInfoLog(s) }
      return s
    }
    val p = GLES30.glCreateProgram()
    GLES30.glAttachShader(p, shader(GLES30.GL_VERTEX_SHADER, vs))
    GLES30.glAttachShader(p, shader(GLES30.GL_FRAGMENT_SHADER, fs))
    GLES30.glBindAttribLocation(p, 0, "a_position")
    GLES30.glLinkProgram(p)
    val ok = IntArray(1)
    GLES30.glGetProgramiv(p, GLES30.GL_LINK_STATUS, ok, 0)
    check(ok[0] != 0) { "link: " + GLES30.glGetProgramInfoLog(p) }
    return p
  }

  private val quad: java.nio.FloatBuffer = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).asFloatBuffer()
      .put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f)).also { it.position(0) }

  private fun disegnaQuad() {
    GLES30.glVertexAttribPointer(0, 2, GLES30.GL_FLOAT, false, 0, quad)
    GLES30.glEnableVertexAttribArray(0)
    GLES30.glDrawArrays(GLES30.GL_TRIANGLE_STRIP, 0, 4)
  }

  private fun u(p: Int, nome: String) = GLES30.glGetUniformLocation(p, nome)

  private fun legaVideo(p: Int, unita: Int = 0) {
    GLES30.glActiveTexture(GLES30.GL_TEXTURE0 + unita)
    GLES30.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, texVideo)
    GLES30.glUniform1i(u(p, "u_texture"), unita)
    GLES30.glUniformMatrix4fv(u(p, "u_texmatrix"), 1, false, matrice, 0)
  }

  private fun lega2d(p: Int, nome: String, tex: Int, unita: Int) {
    GLES30.glActiveTexture(GLES30.GL_TEXTURE0 + unita)
    GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, tex)
    GLES30.glUniform1i(u(p, nome), unita)
  }

  /** Un fotogramma nuovo dal decoder. */
  private fun disegna() {
    if (!acceso) return
    EGL14.eglMakeCurrent(display, superficie, superficie, contesto)
    st.updateTexImage()
    st.getTransformMatrix(matrice)
    val ora = SystemClock.uptimeMillis()
    val stereo = !mono && mappaPronta
    val sep = separazione / 1000f
    val conv = convergenza / 100f

    // copia per il modello: media 4×4 per texel (riduzione di Moonlight XR), letta e passata al filo della profondità
    if (!mono && interprete != null && !profOccupato && ora - ultimaProf >= periodoProf) {
      ultimaProf = ora
      GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fboPiccolo)
      GLES30.glViewport(0, 0, latoIn, altoIn)
      GLES30.glUseProgram(progRiduci)
      legaVideo(progRiduci)
      GLES30.glUniform2f(u(progRiduci, "u_texel"), 1f / latoIn, 1f / altoIn)
      disegnaQuad()
      val pixel = ByteBuffer.allocateDirect(latoIn * altoIn * 4).order(ByteOrder.nativeOrder())
      GLES30.glReadPixels(0, 0, latoIn, altoIn, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, pixel)
      GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
      profOccupato = true
      val (w, h) = latoIn to altoIn
      prof.post { profondita(pixel, w, h) }
    }

    if (stereo) {
      // profondità ricampionata guidata dal colore, poi la ricerca degli spostamenti (entrambi gli occhi)
      GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fboSu)
      GLES30.glViewport(0, 0, latoSu, altoSu)
      GLES30.glUseProgram(progSu)
      legaVideo(progSu)
      lega2d(progSu, "u_depth", texMappa, 1)
      GLES30.glUniform1f(u(progSu, "u_sigmaR"), 0.25f)
      GLES30.glUniform1f(u(progSu, "u_sharp"), 0f)
      GLES30.glUniform2f(u(progSu, "u_depthSize"), latoIn.toFloat(), altoIn.toFloat())
      disegnaQuad()
      GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fboSpost)
      GLES30.glUseProgram(progSpost)
      lega2d(progSpost, "u_depth", texSu, 1)
      GLES30.glUniform1f(u(progSpost, "u_dispTexels"), sep * latoSu)
      GLES30.glUniform1f(u(progSpost, "u_convergence"), conv)
      disegnaQuad()
      GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
    }

    // gli occhi: in 3D sinistro a sinistra e destro a destra; in 2D (o finché la prima mappa non c'è) uno solo
    GLES30.glUseProgram(progWarp)
    legaVideo(progWarp)
    lega2d(progWarp, "u_depth", if (stereo) texSu else texPiatta, 1)
    lega2d(progWarp, "u_offsets", texSpost, 2)
    GLES30.glUniform1f(u(progWarp, "u_occlusion"), if (stereo && sep > 0f) 1f else 0f)
    GLES30.glUniform1f(u(progWarp, "u_convergence"), conv)
    GLES30.glUniform1f(u(progWarp, "u_dispTexels"), sep * latoSu)
    GLES30.glUniform1f(u(progWarp, "u_lowResWidth"), latoSu.toFloat())
    GLES30.glUniform1f(u(progWarp, "u_frameWidth"), larghezza.toFloat())
    GLES30.glUniform1f(u(progWarp, "u_srcInset"), 0.5f / larghezza)
    GLES30.glUniform1f(u(progWarp, "u_edgeFade"), 8f / larghezza)
    val im = immagine
    GLES30.glUniform1f(u(progWarp, "u_gradeOn"), if (im.neutra) 0f else 1f)
    GLES30.glUniform4f(u(progWarp, "u_grade"), im.luminosita / 100f, im.contrasto / 100f, 100f / im.gamma.coerceAtLeast(1), im.saturazione / 100f)
    val disp = u(progWarp, "u_disparity")
    val occhio = u(progWarp, "u_eyeIndex")
    if (mono) {
      GLES30.glViewport(0, 0, larghezza, altezza)
      GLES30.glUniform1f(disp, 0f)
      GLES30.glUniform1f(occhio, 0f)
      disegnaQuad()
    } else {
      for (e in 0..1) {
        GLES30.glViewport(e * larghezza, 0, larghezza, altezza)
        GLES30.glUniform1f(disp, if (!stereo) 0f else if (e == 0) sep else -sep)
        GLES30.glUniform1f(occhio, e.toFloat())
        disegnaQuad()
      }
    }
    EGLExt.eglPresentationTimeANDROID(display, superficie, st.timestamp)
    EGL14.eglSwapBuffers(display, superficie)
    totFotogrammi++
  }

  // ---------------------------------------------------------------- profondità
  private fun caricaModello() {
    // prima la strada di Moonlight XR su XR2 Gen 2: ZipDepth 512×288 sulla GPU (con un contesto EGL suo su questo filo)
    try {
      val attr = intArrayOf(EGL14.EGL_RENDERABLE_TYPE, EGLExt.EGL_OPENGL_ES3_BIT_KHR, EGL14.EGL_SURFACE_TYPE, EGL14.EGL_PBUFFER_BIT, EGL14.EGL_NONE)
      val cfg = arrayOfNulls<EGLConfig>(1)
      val n = IntArray(1)
      EGL14.eglChooseConfig(display, attr, 0, cfg, 0, 1, n, 0)
      contestoProf = EGL14.eglCreateContext(display, cfg[0], EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 3, EGL14.EGL_NONE), 0)
      superficieProf = EGL14.eglCreatePbufferSurface(display, cfg[0], intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
      check(EGL14.eglMakeCurrent(display, superficieProf, superficieProf, contestoProf)) { "contesto della profondità" }
      val modello = mappaModello(MODELLO_GPU)
      val cache = java.io.File(context.codeCacheDir, "depth-kernels").apply { mkdirs() }
      val opz = GpuDelegateFactory.Options().apply {
        setPrecisionLossAllowed(true)
        setInferencePreference(GpuDelegateFactory.Options.INFERENCE_PREFERENCE_SUSTAINED_SPEED)
        // i kernel compilati restano: la seconda volta il 3D parte subito (come Moonlight XR)
        setSerializationParams(cache.absolutePath, "$MODELLO_GPU-${modello.capacity()}")
      }
      val d = GpuDelegate(opz)
      val i = Interpreter(modello, Interpreter.Options().addDelegate(d))
      delegato = d
      apri(i, MODELLO_GPU, true)
      return
    } catch (e: Throwable) {
      Log.w(TAG, "3D: GPU non disponibile per la profondità (${e.message}), uso la CPU")
      runCatching { delegato?.close() }
      delegato = null
    }
    apri(Interpreter(mappaModello(MODELLO_CPU), Interpreter.Options().setNumThreads(2).setUseXNNPACK(true)), MODELLO_CPU, false)
  }

  private fun mappaModello(nome: String): java.nio.MappedByteBuffer {
    val fd = context.assets.openFd(nome)
    return FileInputStream(fd.fileDescriptor).channel.map(FileChannel.MapMode.READ_ONLY, fd.startOffset, fd.declaredLength)
  }

  private fun apri(i: Interpreter, nome: String, gpu: Boolean) {
    val forma = i.getInputTensor(0).shape()                     // [1, A, L, 3]
    val a = forma.getOrElse(1) { 256 }
    val l = forma.getOrElse(2) { 256 }
    sullaGpu = gpu
    Log.i(TAG, "3D: $nome su " + (if (gpu) "GPU" else "CPU") + ", ingresso ${forma.contentToString()}, uscita " +
        i.getOutputTensor(0).shape().contentToString())
    // la copia ridotta e la mappa prendono la misura del modello
    val pronto = java.util.concurrent.CountDownLatch(1)
    gl.post {
      if (a != altoIn || l != latoIn) {
        EGL14.eglMakeCurrent(display, superficie, superficie, contesto)
        altoIn = a; latoIn = l
        GLES30.glDeleteFramebuffers(1, intArrayOf(fboPiccolo), 0)
        fboPiccolo = fbo(texPiccolo, latoIn, altoIn)
      }
      pronto.countDown()
    }
    pronto.await()
    interprete = i
  }

  /**
   * Sul filo della profondità: dalla copia ridotta (RGBA dal basso) alla mappa: rgb = colore guida, a = profondità
   * 0 lontano .. 1 vicino, normalizzata sul 2°-98° percentile e mediata nel tempo come in Moonlight XR.
   */
  private fun profondita(pixel: ByteBuffer, l: Int, a: Int) {
    val i = interprete ?: run { profOccupato = false; return }
    try {
      val n = l * a
      val ingressoM = ByteBuffer.allocateDirect(n * 3 * 4).order(ByteOrder.nativeOrder())
      val guida = ByteArray(n * 4)
      pixel.position(0)
      pixel.get(guida)
      for (y in 0 until a) {
        val riga = (a - 1 - y) * l * 4                // dal basso (GL) all'alto (modello)
        for (x in 0 until l) {
          val o = riga + x * 4
          ingressoM.putFloat((guida[o].toInt() and 255) / 255f)
          ingressoM.putFloat((guida[o + 1].toInt() and 255) / 255f)
          ingressoM.putFloat((guida[o + 2].toInt() and 255) / 255f)
        }
      }
      ingressoM.rewind()
      val usc = ByteBuffer.allocateDirect(i.getOutputTensor(0).numBytes()).order(ByteOrder.nativeOrder())
      val t0 = SystemClock.uptimeMillis()
      i.run(ingressoM, usc)
      msInferenza = SystemClock.uptimeMillis() - t0
      usc.rewind()
      val grezza = FloatArray(n) { usc.float }

      // cambio di scena: la guida cambia molto → si ricomincia senza mediare col passato
      val prima = guidaPrima
      var taglio = prima == null || prima.size != guida.size
      if (!taglio) {
        var somma = 0L
        var k = 0
        while (k < guida.size) { somma += Math.abs((guida[k].toInt() and 255) - (prima!![k].toInt() and 255)); k += 16 }
        taglio = somma / (guida.size / 16) > 40
      }
      guidaPrima = guida

      val adesso = SystemClock.uptimeMillis()
      val dt = (adesso - tempoMappa).coerceAtLeast(1).toFloat()
      tempoMappa = adesso
      val aMappa = if (taglio) 1f else 1f - exp(-dt / 30f)          // per texel su 30 ms
      val aIntervallo = if (taglio) 1f else 1f - exp(-dt / 150f)    // intervallo su 150 ms
      val campione = FloatArray(1024) { grezza[(it.toLong() * n / 1024).toInt()] }.also { it.sort() }
      basso += (campione[20] - basso) * aIntervallo
      alto += (campione[1003] - alto) * aIntervallo
      val gamma = (alto - basso).coerceAtLeast(1e-6f)
      val m = mappa?.takeIf { it.size == n } ?: FloatArray(n).also { mappa = it }
      val rgba = ByteBuffer.allocateDirect(n * 4)
      for (y in 0 until a) {                         // righe in ordine GL (dal basso)
        val rigaModello = (a - 1 - y) * l
        for (x in 0 until l) {
          val k = rigaModello + x
          val d = ((grezza[k] - basso) / gamma).coerceIn(0f, 1f)
          m[k] = if (taglio) d else m[k] + (d - m[k]) * aMappa
          val o = (y * l + x) * 4
          rgba.put(guida[o]).put(guida[o + 1]).put(guida[o + 2]).put((m[k] * 255f).toInt().coerceIn(0, 255).toByte())
        }
      }
      rgba.rewind()
      totMappe++
      gl.post {
        if (!acceso) return@post
        EGL14.eglMakeCurrent(display, superficie, superficie, contesto)
        GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, texMappa)
        GLES30.glPixelStorei(GLES30.GL_UNPACK_ALIGNMENT, 1)
        GLES30.glTexImage2D(GLES30.GL_TEXTURE_2D, 0, GLES30.GL_RGBA8, l, a, 0, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, rgba)
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MIN_FILTER, GLES30.GL_NEAREST)
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MAG_FILTER, GLES30.GL_NEAREST)
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_CLAMP_TO_EDGE)
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_T, GLES30.GL_CLAMP_TO_EDGE)
        mappaPronta = true
      }
    } catch (e: Exception) {
      Log.w(TAG, "3D: profondità non riuscita: ${e.message}")
    } finally {
      profOccupato = false
    }
  }

  companion object {
    const val TAG = "JarvisXR"
    const val MODELLO_GPU = "zipdepth_512x288_fp16.tflite"
    const val MODELLO_CPU = "zipdepth_256_int8dr.tflite"

    private const val VERTICI = """#version 300 es
in vec2 a_position;
out vec2 v_plain;
void main() {
  gl_Position = vec4(a_position, 0.0, 1.0);
  v_plain = a_position * 0.5 + 0.5;
}
"""

    // DOWNSCALE_FRAGMENT_SRC: media 4×4 per texel d'uscita, così la mappa non tremola
    private const val RIDUCI = """#version 300 es
#extension GL_OES_EGL_image_external_essl3 : require
precision highp float;
in vec2 v_plain;
uniform samplerExternalOES u_texture;
uniform mat4 u_texmatrix;
uniform vec2 u_texel;
out vec4 fragColor;
void main() {
  vec3 sum = vec3(0.0);
  for (int y = 0; y < 4; y++) {
    for (int x = 0; x < 4; x++) {
      vec2 off = (vec2(float(x), float(y)) - 1.5) * (0.25 * u_texel);
      sum += texture(u_texture, (u_texmatrix * vec4(v_plain + off, 0.0, 1.0)).xy).rgb;
    }
  }
  fragColor = vec4(sum * (1.0 / 16.0), 1.0);
}
"""

    // UPSAMPLE_FRAGMENT_SRC: ricampionamento bilaterale guidato dal colore (5×5), il bordo della profondità va sul bordo
    // del colore invece di stare a cavallo
    private const val RICAMPIONA = """#version 300 es
#extension GL_OES_EGL_image_external_essl3 : require
precision highp float;
in vec2 v_plain;
uniform samplerExternalOES u_texture;
uniform sampler2D u_depth;
uniform mat4 u_texmatrix;
uniform float u_sigmaR;
uniform float u_sharp;
uniform vec2 u_depthSize;
out vec4 fragColor;
const float SIGMA_S = 1.5;
const float FLAT = 0.05;
void main() {
  vec3 hi = texture(u_texture, (u_texmatrix * vec4(v_plain, 0.0, 1.0)).xy).rgb;
  vec2 lp = v_plain * u_depthSize - 0.5;
  ivec2 base = ivec2(floor(lp));
  float num = 0.0;
  float den = 0.0;
  float dlo = 1.0;
  float dhi = 0.0;
  for (int dy = -2; dy <= 2; dy++) {
    for (int dx = -2; dx <= 2; dx++) {
      ivec2 q = clamp(base + ivec2(dx, dy), ivec2(0), ivec2(u_depthSize) - 1);
      vec4 s = texelFetch(u_depth, q, 0);
      vec2 off = vec2(q) - lp;
      float ws = exp(-dot(off, off) / (2.0 * SIGMA_S * SIGMA_S));
      vec3 cd = hi - s.rgb;
      float wr = exp(-dot(cd, cd) / (2.0 * u_sigmaR * u_sigmaR));
      float w = ws * wr;
      num += w * s.a;
      den += w;
      dlo = min(dlo, s.a);
      dhi = max(dhi, s.a);
    }
  }
  float d = num / max(den, 1e-6);
  float span = dhi - dlo;
  if (u_sharp > 0.0 && span >= FLAT) {
    float u = clamp((d - dlo) / max(span, 1e-6), 0.0, 1.0);
    float snapped = dlo + span / (1.0 + exp(-24.0 * (u - 0.5)));
    d = mix(d, snapped, u_sharp);
  }
  fragColor = vec4(d);
}
"""

    // OFFSET_FRAGMENT_SRC: per ogni pixel e occhio, quale sorgente ci cade davvero; se più d'una, vince la più vicina
    private const val SPOSTAMENTI = """#version 300 es
precision highp float;
in vec2 v_plain;
uniform sampler2D u_depth;
uniform float u_dispTexels;
uniform float u_convergence;
out vec4 fragColor;
void main() {
  ivec2 sz = textureSize(u_depth, 0);
  int x = int(gl_FragCoord.x);
  int y = int(gl_FragCoord.y);
  int reach = int(ceil(abs(u_dispTexels) * max(u_convergence, 1.0 - u_convergence))) + 2;
  vec2 result = vec2(0.0);
  for (int eye = 0; eye < 2; eye++) {
    float disp = (eye == 0) ? u_dispTexels : -u_dispTexels;
    float here = texelFetch(u_depth, ivec2(x, y), 0).a;
    float bestD = -1.0;
    float bestOff = -disp * (here - u_convergence);
    float pd = texelFetch(u_depth, ivec2(clamp(x - reach, 0, sz.x - 1), y), 0).a;
    float pe = float(-reach) + disp * (pd - u_convergence);
    for (int t = -reach + 1; t <= reach; t++) {
      float cd = texelFetch(u_depth, ivec2(clamp(x + t, 0, sz.x - 1), y), 0).a;
      float ce = float(t) + disp * (cd - u_convergence);
      float span = ce - pe;
      if (pe * ce <= 0.0 && abs(span) > 1e-6) {
        float f = clamp(-pe / span, 0.0, 1.0);
        float rd = pd + f * (cd - pd);
        if (rd > bestD) {
          bestD = rd;
          bestOff = float(t - 1) + f;
        }
      }
      pd = cd;
      pe = ce;
    }
    result[eye] = bestOff;
  }
  fragColor = vec4(result / (2.0 * float(reach)) + 0.5, 0.0, 1.0);
}
"""

    // FRAGMENT_SRC (gather warp con occlusioni e due passi di Newton) + GRADE_GLSL, senza le prove di debug
    private const val WARP = """#version 300 es
#extension GL_OES_EGL_image_external_essl3 : require
precision highp float;
in vec2 v_plain;
uniform samplerExternalOES u_texture;
uniform sampler2D u_depth;
uniform sampler2D u_offsets;
uniform mat4 u_texmatrix;
uniform float u_disparity;
uniform float u_occlusion;
uniform float u_eyeIndex;
uniform float u_convergence;
uniform float u_dispTexels;
uniform float u_lowResWidth;
uniform float u_frameWidth;
uniform float u_srcInset;
uniform float u_edgeFade;
uniform float u_gradeOn;
uniform vec4 u_grade;
out vec4 fragColor;
vec3 grade(vec3 c) {
  c = clamp(c, 0.0, 1.0);
  c = clamp((c - 0.5) * u_grade.y + 0.5 + u_grade.x, 0.0, 1.0);
  c = pow(c, vec3(u_grade.z));
  float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
  return clamp(mix(vec3(l), c, u_grade.w), 0.0, 1.0);
}
float depthAt(float x) { return texture(u_depth, vec2(x, v_plain.y)).a; }
void main() {
  vec2 tc = v_plain;
  float edgeW = smoothstep(0.0, max(u_edgeFade, 1e-6), min(v_plain.x, 1.0 - v_plain.x));
  float disp = edgeW * u_disparity;
  if (u_occlusion > 0.5) {
    int reach = int(ceil(abs(u_dispTexels) * max(u_convergence, 1.0 - u_convergence))) + 2;
    vec2 enc = texture(u_offsets, v_plain).rg;
    float off = (u_eyeIndex < 0.5 ? enc.r : enc.g) - 0.5;
    tc.x = v_plain.x + edgeW * off * 2.0 * float(reach) / u_lowResWidth;
    float h = 1.0 / u_frameWidth;
    for (int i = 0; i < 2; i++) {
      float d0 = depthAt(tc.x);
      float dm = texture(u_depth, vec2(tc.x - h, v_plain.y)).a;
      float dp = texture(u_depth, vec2(tc.x + h, v_plain.y)).a;
      float e = (tc.x - v_plain.x) + disp * (d0 - u_convergence);
      float slope = 1.0 + disp * (dp - dm) / (2.0 * h);
      if (abs(slope) < 0.25) slope = 0.25;
      tc.x -= clamp(e / slope, -4.0 * h, 4.0 * h);
    }
  } else {
    tc.x -= disp * (depthAt(v_plain.x) - u_convergence);
  }
  tc.x = clamp(tc.x, u_srcInset, 1.0 - u_srcInset);
  fragColor = texture(u_texture, (u_texmatrix * vec4(tc, 0.0, 1.0)).xy);
  if (u_gradeOn > 0.5) fragColor.rgb = grade(fragColor.rgb);
}
"""
  }
}
