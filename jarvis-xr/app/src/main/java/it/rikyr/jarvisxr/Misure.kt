package it.rikyr.jarvisxr

/**
 * Misure dei pannelli in metri e densità: le stesse per il visore e per la vetrina di prova (VetrinaActivity, solo
 * nella build di debug), così quello che si vede nella vetrina è quello che si vede nel Quest.
 * DP_PER_METRO: quanti dp di Compose stanno in un metro di pannello. Il predefinito dell'SDK (500) dava 330 dp alla
 * conversazione e schiacciava tutto; i pannelli sono disegnati per circa 1000 dp/m (come le tele di xr.js).
 */
object Misure {
  const val DP_PER_METRO = 1000f
  const val NITIDEZZA = 1.25f          // pixel in più rispetto alla densità normale del pannello

  val CONVERSAZIONE = 0.66f to 0.5f
  val TELEMETRIA = 0.62f to 0.44f
  val APP = 0.6f to 0.46f
  val MEDIA = 0.5f to 0.17f
  val PROMEMORIA = 0.46f to 0.42f
  val DOCK = 0.98f to 0.12f
  val SFERA = 0.32f to 0.34f
  val BARRA_SCHERMO = 1.1f to 0.13f
  val DINAMICO = 1.0f to 0.66f
  val CONFERMA = 0.72f to 0.46f
  val AVVISO = 0.5f to 0.12f
  val STATO = 0.9f to 0.22f
  val SCHEDA_BACCHETTA = 0.46f to 0.42f
}
