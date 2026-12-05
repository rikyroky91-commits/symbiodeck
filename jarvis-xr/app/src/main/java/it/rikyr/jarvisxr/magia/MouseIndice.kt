package it.rikyr.jarvisxr.magia

import kotlin.math.abs
import kotlin.math.hypot

/**
 * Il mouse virtuale, terza versione (richiesta dell'utente, 2026-11-27: "fai sì che segue il mio indice; quando devo
 * cliccare unisco l'indice con il mouse; se devo usare il tasto destro lo faccio due volte"). Logica pura, prove in
 * app/src/test.
 *
 * - **Muovere**: la freccia segue la punta dell'indice (destra/sinistra e su/giù rispetto a dove guardi). Muovendo il
 *   polso la punta fa molta strada: si arriva dappertutto. Filtro One Euro ([UnEuro]): niente tremolio da fermi.
 * - **Clic**: unisci l'indice al pollice (pizzico) **oppure** piegalo fino al mouse che hai nel palmo. Mentre lo fai la
 *   punta si sposta: la freccia torna dov'era un attimo prima ([Evento.Riavvolgi]) e resta ferma.
 * - **Due volte di fila** (entro [DOPPIO] ms) = tasto **destro**. Per questo il clic sinistro parte quando è chiaro che
 *   non arriva il secondo (≈ 0,3 s dopo).
 * - **Tenere** chiuso più di [TIENI] ms = tasto sinistro giù e trascini finché non riapri.
 */
class MouseIndice {
  sealed interface Evento {
    data class Muovi(val dx: Int, val dy: Int) : Evento
    data class Tasto(val destro: Boolean, val giu: Boolean) : Evento
    /** La freccia torni dov'era [ms] millisecondi fa (prima che il dito partisse per il clic). */
    data class Riavvolgi(val ms: Long) : Evento
  }

  /**
   * [x] destra e [y] su (metri, accumulati, punta dell'indice); [pollice] = distanza punta dell'indice – punta del
   * pollice, [mouse] = distanza punta dell'indice – mouse nel palmo.
   */
  class Dati(val x: Float, val y: Float, val pollice: Float, val mouse: Float)

  private enum class Fase { LIBERO, PREMUTO, ATTESA, SECONDO, TRASCINA }

  private var fase = Fase.LIBERO
  private var faseDa = 0L
  private var chiuso = false
  private var fermoFinoA = 0L
  private var primaOra = 0L
  private var avviato = false
  private val fx = UnEuro()
  private val fy = UnEuro()
  private var lx = 0f
  private var ly = 0f
  private var restoX = 0f
  private var restoY = 0f

  /** Tasto sinistro giù (trascini): la fondina non deve rimettere via il mouse. */
  val tastoGiu: Boolean get() = fase == Fase.TRASCINA || fase == Fase.PREMUTO || fase == Fase.SECONDO

  /** Per il registro. */
  var diagPunti = 0f
  var diagClic = 0

  /** Mano sparita o mouse messo via: lascia il tasto giù. */
  fun lascia(): List<Evento> {
    val ev = if (fase == Fase.TRASCINA) listOf(Evento.Tasto(false, false)) else emptyList()
    fase = Fase.LIBERO; avviato = false; chiuso = false; restoX = 0f; restoY = 0f
    return ev
  }

  fun passo(ora: Long, d: Dati): List<Evento> {
    if (!avviato || ora - primaOra > 250) {
      val ev = if (avviato) lascia() else emptyList()
      avviato = true; primaOra = ora
      lx = fx.azzera(d.x); ly = fy.azzera(d.y)
      chiuso = chiusoOra(d, false)
      return ev
    }
    val dt = ((ora - primaOra) / 1000f).coerceAtLeast(0.004f)
    primaOra = ora
    val ev = mutableListOf<Evento>()

    // ---- clic
    val ora_chiuso = chiusoOra(d, chiuso)
    val preme = ora_chiuso && !chiuso
    val lascia = !ora_chiuso && chiuso
    chiuso = ora_chiuso
    when (fase) {
      Fase.LIBERO -> if (preme) { fase = Fase.PREMUTO; faseDa = ora; ev += Evento.Riavvolgi(RIAVVOLGI) }
      Fase.PREMUTO -> when {
        lascia -> { fase = Fase.ATTESA; faseDa = ora }
        ora - faseDa > TIENI -> { fase = Fase.TRASCINA; ev += Evento.Tasto(false, true); diagClic++ }
      }
      Fase.ATTESA -> when {
        preme -> {                                         // la seconda volta: tasto destro
          fase = Fase.SECONDO; faseDa = ora
          ev += Evento.Riavvolgi(RIAVVOLGI)
          ev += listOf(Evento.Tasto(true, true), Evento.Tasto(true, false)); diagClic++
        }
        ora - faseDa > DOPPIO -> {                         // non è arrivata: era un clic sinistro
          fase = Fase.LIBERO; fermoFinoA = ora + 60
          ev += listOf(Evento.Tasto(false, true), Evento.Tasto(false, false)); diagClic++
        }
      }
      Fase.SECONDO -> if (lascia) { fase = Fase.LIBERO; fermoFinoA = ora + FERMO_DOPO }
      Fase.TRASCINA -> if (lascia) { fase = Fase.LIBERO; fermoFinoA = ora + FERMO_DOPO; ev += Evento.Tasto(false, false) }
    }

    // ---- movimento (fermo mentre premi, mentre aspetti il secondo e subito dopo aver riaperto)
    val nx = fx.passo(d.x, dt)
    val ny = fy.passo(d.y, dt)
    val dx = nx - lx
    val dy = ny - ly
    lx = nx; ly = ny
    val muove = (fase == Fase.LIBERO && ora >= fermoFinoA) || fase == Fase.TRASCINA
    if (!muove) { restoX = 0f; restoY = 0f; return ev }
    val v = hypot(dx, dy) / dt
    if (v < FERMA) return ev
    val g = guadagno(v)
    restoX += dx * g
    restoY -= dy * g                                     // sullo schermo y cresce verso il basso
    diagPunti += hypot(dx, dy) * g
    val px = restoX.toInt()
    val py = restoY.toInt()
    if (abs(px) + abs(py) > 0) { restoX -= px; restoY -= py; ev += Evento.Muovi(px, py) }
    return ev
  }

  private fun chiusoOra(d: Dati, era: Boolean): Boolean =
      if (era) d.pollice < POLLICE_APRE || d.mouse < MOUSE_APRE
      else d.pollice < POLLICE_CHIUDE || d.mouse < MOUSE_CHIUDE

  companion object {
    /** Punti per metro di punta dell'indice alla velocità [v] (m/s). */
    fun guadagno(v: Float): Float {
      val k = ((v - LENTO) / (VELOCE - LENTO)).coerceIn(0f, 1f)
      return PUNTI_LENTO + (PUNTI_VELOCE - PUNTI_LENTO) * k * k * (3f - 2f * k)
    }

    /** ≈ 2° di freccia per cm di dito da lento (preciso), fino a ≈ 8° per cm da veloce (giri il polso e ci arrivi). */
    const val PUNTI_LENTO = 5600f
    const val PUNTI_VELOCE = 22000f
    const val LENTO = 0.05f
    const val VELOCE = 0.6f
    const val FERMA = 0.004f
    const val POLLICE_CHIUDE = 0.020f
    const val POLLICE_APRE = 0.035f
    const val MOUSE_CHIUDE = 0.050f
    const val MOUSE_APRE = 0.072f
    const val RIAVVOLGI = 150L
    const val TIENI = 350L
    const val DOPPIO = 320L
    const val FERMO_DOPO = 120L
  }
}

/**
 * Filtro One Euro (Casiez, Roussel, Vogel 2012) per una coordinata in metri: taglio basso da fermi (niente tremolio),
 * che si alza con la velocità (niente ritardo). Valori scelti per il tracciamento delle mani del Quest.
 */
class UnEuro(private val minimo: Float = 1.4f, private val beta: Float = 22f, private val taglioDerivata: Float = 1.2f) {
  private var x = 0f
  private var dx = 0f

  fun azzera(valore: Float): Float { x = valore; dx = 0f; return valore }

  fun passo(valore: Float, dt: Float): Float {
    val d = (valore - x) / dt
    dx += (d - dx) * alfa(taglioDerivata, dt)
    val taglio = minimo + beta * abs(dx)
    x += (valore - x) * alfa(taglio, dt)
    return x
  }

  private fun alfa(taglio: Float, dt: Float): Float {
    val tau = 1f / (2f * Math.PI.toFloat() * taglio)
    return 1f / (1f + tau / dt)
  }
}
