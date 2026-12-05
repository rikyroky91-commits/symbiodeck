package it.rikyr.jarvisxr

/**
 * Il cursore del PC mosso da una mano (raggio sullo schermo), senza niente del visore: entra un punto (x, y in 0..1,
 * coordinate della texture dello schermo) a ogni fotogramma con l'ora e lo stato del pizzico, escono gli eventi da
 * mandare al PC. Pura logica, così si prova sul PC (test in app/src/test).
 *
 * - **Filtro**: sotto ~0,4 % dello schermo il cursore quasi non si muove (tremolio della mano), sopra 3 % segue subito.
 * - **Clic fermo**: al pizzico il clic va dove puntavi [RITARDO_CLIC] ms prima (chiudere le dita sposta il raggio
 *   verso il basso: era il clic impreciso). Il tasto si preme solo al rilascio (tocco) o quando la mano si sposta di
 *   più di [SOGLIA_TRASCINA] (trascinamento, che parte dal punto del pizzico).
 * - **Pizzico lungo e fermo** ([TEMPO_DESTRO] ms) = clic destro, e il rilascio dopo non fa altro.
 * - **Doppio clic**: un secondo pizzico entro [TEMPO_DOPPIO] ms e a meno di [RAGGIO_DOPPIO] dal primo clic cade
 *   esattamente nello stesso punto.
 * - Dopo il rilascio il cursore resta fermo [FERMO_DOPO] ms (anche aprire le dita sposta il raggio).
 */
class PuntatoreMano {
  sealed interface Evento {
    data class Muovi(val x: Float, val y: Float) : Evento
    data object GiuSinistro : Evento
    data object SuSinistro : Evento
    data object ClicDestro : Evento
  }

  private val storia = ArrayDeque<Triple<Long, Float, Float>>()   // punti grezzi degli ultimi 300 ms
  private var fx = -1f
  private var fy = -1f
  private var pizzico = false
  private var pizzicoDa = 0L
  private var fermo: Pair<Float, Float>? = null    // dove si clicca (null = trascinamento in corso)
  private var trascina = false
  private var destroFatto = false
  private var fermoFinoA = 0L
  private var ultimoClic: Triple<Long, Float, Float>? = null

  /** Il cursore filtrato (per le prove). */
  val cursore get() = fx to fy
  val premuto get() = pizzico

  /** Ricomincia (mano sparita, cambio di mano o di modo): chiude un trascinamento in corso. */
  fun lascia(): List<Evento> {
    val ev = if (pizzico && trascina) listOf<Evento>(Evento.SuSinistro) else emptyList()
    pizzico = false; trascina = false; fermo = null
    storia.clear(); fx = -1f; fy = -1f
    return ev
  }

  /**
   * Un fotogramma: [ora] in ms, punto grezzo, [inizia] = il pizzico si è chiuso adesso, [finisce] = si è aperto adesso.
   */
  fun punto(ora: Long, rx: Float, ry: Float, inizia: Boolean, finisce: Boolean): List<Evento> {
    val x = rx.coerceIn(0f, 1f)
    val y = ry.coerceIn(0f, 1f)
    if (fx < 0f) { fx = x; fy = y }
    storia.addLast(Triple(ora, x, y))
    while (storia.size > 2 && ora - storia.first().first > 300) storia.removeFirst()
    val d = Math.hypot((x - fx).toDouble(), (y - fy).toDouble()).toFloat()
    val alfa = ((d - 0.004f) / 0.026f).coerceIn(0.12f, 1f)
    fx += (x - fx) * alfa
    fy += (y - fy) * alfa

    if (inizia && !pizzico) {
      val prima = storia.lastOrNull { ora - it.first >= RITARDO_CLIC } ?: storia.first()
      var p = Pair(prima.second, prima.third)
      ultimoClic?.let { (t, ux, uy) ->
        if (ora - t < TEMPO_DOPPIO && Math.hypot((p.first - ux).toDouble(), (p.second - uy).toDouble()) < RAGGIO_DOPPIO) p = Pair(ux, uy)
      }
      pizzico = true; pizzicoDa = ora; fermo = p; trascina = false; destroFatto = false
      return listOf(Evento.Muovi(p.first, p.second))
    }
    if (pizzico && finisce) {
      val f = fermo
      val ev = when {
        destroFatto -> emptyList()
        trascina -> listOf(Evento.SuSinistro)
        f != null -> {
          ultimoClic = Triple(ora, f.first, f.second)
          listOf(Evento.Muovi(f.first, f.second), Evento.GiuSinistro, Evento.SuSinistro)
        }
        else -> emptyList()
      }
      pizzico = false; trascina = false; fermo = null
      fermoFinoA = ora + FERMO_DOPO
      return ev
    }
    if (pizzico) {
      val f = fermo
      if (f != null) {
        val via = Math.hypot((fx - f.first).toDouble(), (fy - f.second).toDouble())
        if (via > SOGLIA_TRASCINA && !destroFatto) {
          fermo = null; trascina = true
          return listOf(Evento.Muovi(f.first, f.second), Evento.GiuSinistro, Evento.Muovi(fx, fy))
        }
        if (!destroFatto && ora - pizzicoDa > TEMPO_DESTRO) {
          destroFatto = true
          return listOf(Evento.Muovi(f.first, f.second), Evento.ClicDestro)
        }
        return emptyList()
      }
      return if (trascina) listOf(Evento.Muovi(fx, fy)) else emptyList()
    }
    return if (ora >= fermoFinoA) listOf(Evento.Muovi(fx, fy)) else emptyList()
  }

  companion object {
    const val RITARDO_CLIC = 150L
    const val SOGLIA_TRASCINA = 0.025
    const val TEMPO_DESTRO = 700L
    const val TEMPO_DOPPIO = 550L
    const val RAGGIO_DOPPIO = 0.03
    const val FERMO_DOPO = 180L
  }
}
