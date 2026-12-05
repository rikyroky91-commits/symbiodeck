package it.rikyr.jarvisxr

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Prove di PuntatoreMano (il clic con le mani sullo schermo del PC). */
class PuntatoreManoTest {
  @Test
  fun tocco_fa_un_clic() {
    val p = PuntatoreMano()
    p.punto(0, 0.5f, 0.5f, false, false)
    p.punto(200, 0.5f, 0.5f, true, false)
    val ev = p.punto(300, 0.5f, 0.5f, false, true)
    assertTrue(ev.contains(PuntatoreMano.Evento.GiuSinistro) && ev.contains(PuntatoreMano.Evento.SuSinistro))
  }

  private fun muovi(ev: List<PuntatoreMano.Evento>) = ev.filterIsInstance<PuntatoreMano.Evento.Muovi>()

  @Test
  fun tremolio_filtrato() {
    val p = PuntatoreMano()
    for (i in 0 until 30) {
      val x = if (i % 2 == 0) 0.500f else 0.503f
      p.punto(i * 10L, x, 0.5f, false, false)
    }
    assertTrue(Math.abs(p.cursore.first - 0.5f) < 0.003f)
  }

  @Test
  fun movimento_grande_segue_subito() {
    val p = PuntatoreMano()
    p.punto(0, 0.2f, 0.5f, false, false)
    p.punto(10, 0.6f, 0.5f, false, false)
    assertEquals(0.6f, p.cursore.first, 1e-4f)
  }

  @Test
  fun clic_dove_puntavi_prima() {
    val p = PuntatoreMano()
    for (t in 0..200 step 10) p.punto(t.toLong(), 0.5f, 0.5f, false, false)
    p.punto(210, 0.5f, 0.505f, false, false)
    p.punto(220, 0.5f, 0.51f, false, false)
    p.punto(230, 0.5f, 0.515f, false, false)
    p.punto(240, 0.5f, 0.52f, false, false)
    val ev = p.punto(250, 0.5f, 0.52f, true, false)
    assertEquals(listOf(PuntatoreMano.Evento.Muovi(0.5f, 0.5f)), ev)
    val ev2 = p.punto(300, 0.5f, 0.52f, false, true)
    assertEquals(
      listOf(
        PuntatoreMano.Evento.Muovi(0.5f, 0.5f),
        PuntatoreMano.Evento.GiuSinistro,
        PuntatoreMano.Evento.SuSinistro
      ),
      ev2
    )
  }

  @Test
  fun trascinamento() {
    val p = PuntatoreMano()
    for (t in 0..200 step 10) p.punto(t.toLong(), 0.5f, 0.5f, false, false)
    p.punto(210, 0.5f, 0.5f, true, false)
    val ev = p.punto(220, 0.6f, 0.5f, false, false)
    assertTrue(ev.contains(PuntatoreMano.Evento.GiuSinistro))
    val m = muovi(ev)
    assertEquals(0.5f, m.first().x, 1e-4f)
    assertEquals(0.5f, m.first().y, 1e-4f)
    val ev2 = p.punto(230, 0.6f, 0.5f, false, true)
    assertEquals(listOf(PuntatoreMano.Evento.SuSinistro), ev2)
  }

  @Test
  fun pizzico_lungo_clic_destro() {
    val p = PuntatoreMano()
    for (t in 0..200 step 10) p.punto(t.toLong(), 0.5f, 0.5f, false, false)
    p.punto(210, 0.5f, 0.5f, true, false)
    var destri = 0
    for (t in 260..1000 step 50) {   // oltre 210 + 700 ms: lì scatta il clic destro
      val ev = p.punto(t.toLong(), 0.5f, 0.5f, false, false)
      destri += ev.count { it is PuntatoreMano.Evento.ClicDestro }
    }
    assertEquals(1, destri)
    assertTrue(p.punto(1050, 0.5f, 0.5f, false, true).isEmpty())
  }

  @Test
  fun doppio_clic_stesso_punto() {
    val p = PuntatoreMano()
    for (t in 0..200 step 10) p.punto(t.toLong(), 0.5f, 0.5f, false, false)
    p.punto(210, 0.5f, 0.5f, true, false)
    p.punto(260, 0.5f, 0.5f, false, true)
    for (t in 270..450 step 10) p.punto(t.toLong(), 0.51f, 0.5f, false, false)
    val ev = p.punto(460, 0.51f, 0.5f, true, false)
    val m = muovi(ev)
    assertEquals(0.5f, m.first().x, 1e-4f)
    assertEquals(0.5f, m.first().y, 1e-4f)
  }

  @Test
  fun niente_doppio_se_tardi() {
    val p = PuntatoreMano()
    for (t in 0..200 step 10) p.punto(t.toLong(), 0.5f, 0.5f, false, false)
    p.punto(210, 0.5f, 0.5f, true, false)
    p.punto(260, 0.5f, 0.5f, false, true)
    for (t in 270..900 step 10) p.punto(t.toLong(), 0.51f, 0.5f, false, false)
    val ev = p.punto(910, 0.51f, 0.5f, true, false)
    val m = muovi(ev)
    assertEquals(0.51f, m.first().x, 1e-4f)
    assertEquals(0.5f, m.first().y, 1e-4f)
  }

  @Test
  fun lascia_chiude_trascinamento() {
    val p = PuntatoreMano()
    for (t in 0..200 step 10) p.punto(t.toLong(), 0.5f, 0.5f, false, false)
    p.punto(210, 0.5f, 0.5f, true, false)
    p.punto(220, 0.6f, 0.5f, false, false)
    assertEquals(listOf(PuntatoreMano.Evento.SuSinistro), p.lascia())
    assertTrue(PuntatoreMano().lascia().isEmpty())
  }

  @Test
  fun fermo_dopo_il_rilascio() {
    val p = PuntatoreMano()
    for (t in 0..200 step 10) p.punto(t.toLong(), 0.5f, 0.5f, false, false)
    p.punto(210, 0.5f, 0.505f, false, false)
    p.punto(220, 0.5f, 0.51f, false, false)
    p.punto(230, 0.5f, 0.515f, false, false)
    p.punto(240, 0.5f, 0.52f, false, false)
    p.punto(250, 0.5f, 0.52f, true, false)
    p.punto(300, 0.5f, 0.52f, false, true)
    assertTrue(p.punto(400, 0.7f, 0.5f, false, false).isEmpty())
    val ev = p.punto(500, 0.7f, 0.5f, false, false)
    assertEquals(1, ev.size)
    assertTrue(ev[0] is PuntatoreMano.Evento.Muovi)
  }

  @Test
  fun coordinate_fuori_schermo() {
    val p = PuntatoreMano()
    p.punto(0, 1.5f, -0.2f, false, false)
    assertEquals(1f, p.cursore.first, 1e-4f)
    assertEquals(0f, p.cursore.second, 1e-4f)
  }
}
