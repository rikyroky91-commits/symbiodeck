package it.rikyr.jarvisxr.magia

/**
 * La "fondina" sul polso sinistro, come in Half-Life: Alyx (seconda versione, 2026-11-27). La prima, "destra appoggiata
 * sul palmo sinistro in su e tira su", non scattava con le mani vere: le mani sovrapposte si tracciano male e il palmo
 * in su faceva partire Jarvis (registro del visore: "palmo in su, Jarvis ascolta", mai "pesca agganciata").
 *
 * Ora: avvicini la mano destra al polso (o al palmo) sinistro, girato come vuoi → sopra il polso compaiono la bacchetta e
 * il mouse, più grandi man mano che arrivi; chiudi la mano (pizzico o pugno) su quello che vuoi e lo hai in mano.
 * Per rimetterlo via: riporta la mano al polso sinistro (dopo esserti allontanato almeno una volta). Logica pura.
 */
class Fondina {
  enum class Evento { NIENTE, BACCHETTA, MOUSE, RIPONI }

  /** [visibile] 0..1 (quanto sono comparsi gli oggetti), dove stanno, quale è a portata (-1 nessuno, 0, 1). */
  class Stato(val evento: Evento, val visibile: Float, val bacchetta: V, val mouse: V, val vicino: Int, val vicine: Boolean)

  private var polso: V? = null
  private var palmo: V? = null
  private var visto = 0L
  private var chiusaPrima = true          // per prendere serve chiudere la mano lì (non arrivarci già chiusa)
  private var armata = false              // per rimettere via bisogna prima essersi allontanati
  private var riponiDa = 0L
  private var distanzaPrima = Float.NaN
  private var distanzaOra = 0L
  private var vicineFinoA = 0L

  fun azzera() {
    armata = false; riponiDa = 0L; chiusaPrima = true
  }

  /**
   * Un fotogramma. [polsoS], [palmoS] = mano sinistra (null se non si vede); [presa] = punto fra pollice e indice
   * destri; [chiusa] = pizzico o pugno; [lato] = la destra di chi guarda (orizzontale); [inMano] = c'è già un oggetto;
   * [ferma] = non rimettere via adesso (disegni o tieni un tasto).
   */
  fun passo(ora: Long, polsoS: V?, palmoS: V?, presa: V?, chiusa: Boolean, lato: V, inMano: Boolean,
            ferma: Boolean = false): Stato {
    if (polsoS != null && palmoS != null) { polso = polsoS; palmo = palmoS; visto = ora }
    val w = polso?.takeIf { ora - visto < MEMORIA }
    val p = palmo ?: w
    if (w == null || p == null) {
      chiusaPrima = true; distanzaPrima = Float.NaN; riponiDa = 0L
      return Stato(Evento.NIENTE, 0f, V(0f, 0f, 0f), V(0f, 0f, 0f), -1, false)
    }
    val base = w + V(0f, ALTEZZA, 0f)
    val b = base - lato * SCOSTO
    val m = base + lato * SCOSTO
    val d = if (presa == null) Float.MAX_VALUE else minOf((presa - w).lunghezza(), (presa - p).lunghezza(), (presa - base).lunghezza())

    // la destra arriva: Jarvis (palmo in su) aspetta
    val dt = (ora - distanzaOra) / 1000f
    if (!distanzaPrima.isNaN() && dt in 0.001f..0.2f && (distanzaPrima - d) / dt > 0.3f && d < 0.6f) vicineFinoA = ora + 400
    distanzaPrima = if (presa == null) Float.NaN else d
    distanzaOra = ora
    val vicine = d < 0.35f || ora < vicineFinoA

    var evento = Evento.NIENTE
    var visibile = 0f
    var vicino = -1
    if (!inMano) {
      armata = false
      riponiDa = 0L
      visibile = ((COMPARE - d) / 0.12f).coerceIn(0f, 1f)
      if (presa != null && visibile > 0f) {
        val db = (presa - b).lunghezza()
        val dm = (presa - m).lunghezza()
        if (minOf(db, dm) < PORTATA) vicino = if (db <= dm) 0 else 1
      }
      if (chiusa && !chiusaPrima && vicino >= 0 && visibile > 0.5f) evento = if (vicino == 0) Evento.BACCHETTA else Evento.MOUSE
    } else if (presa != null && !ferma) {
      if (d > 0.22f) armata = true
      if (armata && d < RIPONI) {
        if (riponiDa == 0L) riponiDa = ora
        if (ora - riponiDa > 250) { evento = Evento.RIPONI; armata = false; riponiDa = 0L }
      } else riponiDa = 0L
    }
    chiusaPrima = if (presa == null) true else chiusa
    return Stato(evento, visibile, b, m, vicino, vicine)
  }

  companion object {
    const val MEMORIA = 900L       // la sinistra coperta dalla destra resta dove l'ultima volta
    const val ALTEZZA = 0.09f      // gli oggetti stanno 9 cm sopra il polso: le mani non si toccano
    const val SCOSTO = 0.055f
    const val COMPARE = 0.30f      // a 30 cm cominciano a comparire, a 18 cm sono interi
    const val PORTATA = 0.10f
    const val RIPONI = 0.12f
  }
}
