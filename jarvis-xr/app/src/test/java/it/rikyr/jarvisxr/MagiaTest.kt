package it.rikyr.jarvisxr

import it.rikyr.jarvisxr.magia.Arcobaleno
import it.rikyr.jarvisxr.magia.Mira
import it.rikyr.jarvisxr.magia.Puntatore
import it.rikyr.jarvisxr.magia.MouseIndice
import it.rikyr.jarvisxr.magia.Fondina
import it.rikyr.jarvisxr.magia.V
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FondinaTest {
  private val polso = V(-0.15f, 1.0f, -0.35f)
  private val palmo = V(-0.15f, 1.0f, -0.42f)
  private val lato = V(1f, 0f, 0f)
  private val bacchetta = polso + V(0f, Fondina.ALTEZZA, 0f) - lato * Fondina.SCOSTO
  private val topo = polso + V(0f, Fondina.ALTEZZA, 0f) + lato * Fondina.SCOSTO

  private fun Fondina.vai(da: Long, ms: Long, presa: V?, chiusa: Boolean, inMano: Boolean = false, sinistra: Boolean = true) =
      (da until da + ms step 14).map { passo(it, if (sinistra) polso else null, if (sinistra) palmo else null, presa, chiusa, lato, inMano) }

  @Test fun avvicinando_la_mano_compaiono() {
    val f = Fondina()
    assertEquals(0f, f.vai(0, 50, polso + V(0.5f, 0f, 0f), false).last().visibile)
    assertEquals(1f, f.vai(100, 50, bacchetta + V(0.03f, 0f, 0f), false).last().visibile)
  }

  @Test fun chiudendo_la_mano_sulla_bacchetta_la_prendi() {
    val f = Fondina()
    f.vai(0, 100, bacchetta, false)
    val s = f.vai(100, 14, bacchetta, true).last()
    assertEquals(Fondina.Evento.BACCHETTA, s.evento)
  }

  @Test fun e_sul_mouse_prendi_il_mouse_anche_con_la_sinistra_coperta() {
    val f = Fondina()
    f.vai(0, 100, topo, false)
    assertEquals(Fondina.Evento.MOUSE, f.vai(100, 14, topo, true, sinistra = false).last().evento)
  }

  @Test fun arrivare_con_la_mano_gia_chiusa_non_prende() {
    val f = Fondina()
    f.vai(0, 50, polso + V(0.5f, 0f, 0f), true)
    assertTrue(f.vai(50, 300, bacchetta, true).all { it.evento == Fondina.Evento.NIENTE })
  }

  @Test fun riporti_la_mano_al_polso_e_lo_rimetti_via() {
    val f = Fondina()
    // appena presa la mano è ancora al polso: non si rimette via subito
    assertTrue(f.vai(0, 500, bacchetta, true, inMano = true).all { it.evento == Fondina.Evento.NIENTE })
    f.vai(500, 100, polso + V(0.4f, 0.1f, 0f), true, inMano = true)
    val ev = f.vai(600, 400, polso + V(0.02f, 0.05f, 0f), true, inMano = true).map { it.evento }
    assertEquals(1, ev.count { it == Fondina.Evento.RIPONI })
  }

  @Test fun la_destra_che_arriva_ferma_jarvis() {
    val f = Fondina()
    assertFalse(f.passo(1000, polso, palmo, polso + V(0.7f, 0f, 0f), false, lato, false).vicine)
    assertTrue(f.passo(1050, polso, palmo, polso + V(0.55f, 0f, 0f), false, lato, false).vicine)   // 3 m/s verso il polso
    assertTrue(f.passo(1064, polso, palmo, polso + V(0.2f, 0f, 0f), false, lato, false).vicine)
  }
}

class MiraTest {
  private val schermo = Mira.Piano(V(0f, 1.5f, -2f), V(1f, 0f, 0f), V(0f, 1f, 0f), 2f, 1f)
  private val occhio = V(0f, 1.5f, 0f)

  @Test fun al_centro_e_negli_angoli() {
    val c = Mira.colpisci(occhio, V(0f, 1.5f, -0.5f), schermo)!!
    assertEquals(0.5f, c.first, 1e-4f)
    assertEquals(0.5f, c.second, 1e-4f)
    val a = Mira.colpisci(occhio, V(0.25f, 1.625f, -0.5f), schermo)!!      // in alto a destra
    assertEquals(1f, a.first, 1e-3f)
    assertEquals(0f, a.second, 1e-3f)
  }

  private val testa = Mira.Testa(occhio, V(1f, 0f, 0f), V(0f, 1f, 0f), V(0f, 0f, -1f))
  private fun telecamera(q: FloatArray?) = Mira.Telecamera(V(0f, 0f, 0f), q, 640f, 640f, 640f, 480f, 1280, 960)

  @Test fun un_punto_davanti_cade_al_centro_della_foto_inclinata() {
    val t = telecamera(null)
    val a = Math.toRadians(Mira.INCLINAZIONE)
    // punta lungo l'asse della telecamera (11° in giù)
    val punta = occhio + V(0f, -Math.sin(a).toFloat(), -Math.cos(a).toFloat()) * 0.5f
    val (u, v) = Mira.nellaFoto(punta, occhio, testa, t)!!
    assertEquals(0.5f, u, 1e-3f)
    assertEquals(0.5f, v, 1e-3f)
    // dritto davanti agli occhi: nella foto sta sopra il centro
    assertTrue(Mira.nellaFoto(occhio + V(0f, 0f, -0.5f), occhio, testa, t)!!.second < 0.45f)
    // a destra nella stanza = a destra nella foto
    assertTrue(Mira.nellaFoto(occhio + V(0.1f, 0f, -0.5f), occhio, testa, t)!!.first > 0.6f)
  }

  @Test fun il_quaternione_di_android_da_la_stessa_inclinazione() {
    // telecamera dritta = mezzo giro attorno a x; inclinata di 11° in giù = (180 − 11)° o (180 + 11)°
    for (gradi in listOf(169.0, 191.0)) {
      val m = Math.toRadians(gradi) / 2
      val t = telecamera(floatArrayOf(Math.sin(m).toFloat(), 0f, 0f, Math.cos(m).toFloat()))
      val avanti = t.assi.third
      assertEquals("$gradi", -Math.sin(Math.toRadians(11.0)).toFloat(), avanti.y, 1e-3f)
      assertTrue(avanti.z > 0.9f)
      assertTrue(t.assi.second.y < -0.9f)
    }
  }
}

class PuntatoreTest {
  private fun vicino(a: V, b: V) = (a - b).lunghezza() < 1e-3f

  @Test fun destra_sposta_verso_la_destra_di_chi_guarda() {
    // guardi verso +Z: la tua destra è +X (mondo del visore)
    val d = Puntatore.ruota(V(0f, 0f, 1f), 100f, 0f)
    assertTrue(d.x > 0.05f)
    // guardi verso -Z: la destra è -X
    assertTrue(Puntatore.ruota(V(0f, 0f, -1f), 100f, 0f).x < -0.05f)
  }

  @Test fun giu_sullo_schermo_e_giu_nella_stanza_e_resta_unitaria() {
    val d = Puntatore.ruota(V(0f, 0f, 1f), 0f, 200f)
    assertTrue(d.y < -0.1f)
    assertEquals(1f, d.lunghezza(), 1e-4f)
  }

  @Test fun non_si_ribalta_oltre_lo_zenit() {
    var d = V(0f, 0f, 1f)
    repeat(100) { d = Puntatore.ruota(d, 0f, -400f) }
    assertTrue(d.y < 0.99f && d.z > 0.2f)
  }

  @Test fun resta_nel_cono_dello_sguardo() {
    val g = V(0f, 0f, 1f)
    assertTrue(vicino(Puntatore.nelCono(V(0.3f, 0f, 1f).unitario(), g), V(0.3f, 0f, 1f).unitario()))
    val dietro = Puntatore.nelCono(V(1f, 0f, -0.2f).unitario(), g)
    assertEquals(kotlin.math.cos(Puntatore.CONO), dietro.dot(g), 1e-3f)
    assertTrue(dietro.x > 0f)
  }
}

class ArcobalenoTest {
  @Test fun i_colori_si_richiudono() {
    val a = Arcobaleno.colore(0f)
    val b = Arcobaleno.colore(1f)
    for (i in 0..2) assertEquals(a[i], b[i], 1e-4f)
    assertEquals(Arcobaleno.COLORI[2][0], Arcobaleno.colore(2f / 5f)[0], 1e-4f)
  }

  @Test fun il_lampo_si_spegne_tutto_entro_la_sua_durata() {
    for (i in 0 until 120) assertEquals(0f, Arcobaleno.onda(i, 120, 3f, Arcobaleno.DURATA_LAMPO), 1e-4f)
    assertTrue(Arcobaleno.onda(60, 120, 3f, 0.3f) > Arcobaleno.onda(60, 120, 3f))   // prima si gonfia
    assertTrue((0 until 200).all { Arcobaleno.onda(it, 200, it * 0.01f) in 0.8f..1.7f })
  }
}

class TastieraTest {
  @Test fun lettere_numeri_e_invio_vanno_come_su_windows() {
    assertEquals((0x8000 or 0x41).toShort(), it.rikyr.jarvisxr.magia.Tastiera.perMoonlight(29))   // A
    assertEquals((0x8000 or 0x5A).toShort(), it.rikyr.jarvisxr.magia.Tastiera.perMoonlight(54))   // Z
    assertEquals((0x8000 or 0x30).toShort(), it.rikyr.jarvisxr.magia.Tastiera.perMoonlight(7))    // 0
    assertEquals((0x8000 or 0x0D).toShort(), it.rikyr.jarvisxr.magia.Tastiera.perMoonlight(66))   // invio
    assertEquals(null, it.rikyr.jarvisxr.magia.Tastiera.perMoonlight(9999))
    assertEquals(0x03.toByte(), it.rikyr.jarvisxr.magia.Tastiera.modificatori(0x1 or 0x1000))     // shift + ctrl
  }
}

class MouseIndiceTest {
  private val aperto = 0.08f
  private fun d(x: Float = 0f, y: Float = 0f, pollice: Float = aperto, mouse: Float = 0.1f) = MouseIndice.Dati(x, y, pollice, mouse)
  private fun MouseIndice.vai(da: Long, ms: Long, dati: (Long) -> MouseIndice.Dati) =
      (da until da + ms step 14).flatMap { passo(it, dati(it - da)) }
  private fun tasti(ev: List<MouseIndice.Evento>) = ev.filterIsInstance<MouseIndice.Evento.Tasto>()
  private fun mosse(ev: List<MouseIndice.Evento>) = ev.filterIsInstance<MouseIndice.Evento.Muovi>()

  @Test fun l_indice_muove_la_freccia_destra_e_su() {
    val m = MouseIndice()
    m.vai(0, 200) { d() }
    val ev = m.vai(200, 400) { t -> d(x = t / 400f * 0.05f, y = t / 400f * 0.03f) } + m.vai(600, 300) { d(x = 0.05f, y = 0.03f) }
    assertTrue(mosse(ev).sumOf { it.dx } > 300)
    assertTrue(mosse(ev).sumOf { it.dy } < -150)
  }

  @Test fun pizzico_breve_e_clic_sinistro_dopo_l_attesa() {
    val m = MouseIndice()
    m.vai(0, 200) { d() }
    val ev = m.vai(200, 150) { d(pollice = 0.01f) } + m.vai(350, 600) { d() }
    assertEquals(listOf(MouseIndice.Evento.Tasto(false, true), MouseIndice.Evento.Tasto(false, false)), tasti(ev))
    assertTrue(ev.first() is MouseIndice.Evento.Riavvolgi)
  }

  @Test fun anche_l_indice_sul_mouse_e_un_clic() {
    val m = MouseIndice()
    m.vai(0, 200) { d() }
    val ev = m.vai(200, 150) { d(mouse = 0.03f) } + m.vai(350, 600) { d() }
    assertEquals(2, tasti(ev).size)
    assertFalse(tasti(ev).any { it.destro })
  }

  @Test fun due_volte_e_il_destro() {
    val m = MouseIndice()
    m.vai(0, 200) { d() }
    val ev = m.vai(200, 120) { d(pollice = 0.01f) } + m.vai(320, 140) { d() } + m.vai(460, 120) { d(pollice = 0.01f) } +
        m.vai(580, 600) { d() }
    assertEquals(listOf(MouseIndice.Evento.Tasto(true, true), MouseIndice.Evento.Tasto(true, false)), tasti(ev))
  }

  @Test fun tenere_chiuso_trascina() {
    val m = MouseIndice()
    m.vai(0, 200) { d() }
    val ev = m.vai(200, 900) { t -> d(x = if (t > 450) (t - 450) / 450f * 0.05f else 0f, pollice = 0.01f) } + m.vai(1100, 300) { d(x = 0.05f) }
    assertEquals(listOf(MouseIndice.Evento.Tasto(false, true), MouseIndice.Evento.Tasto(false, false)), tasti(ev))
    assertTrue(mosse(ev).sumOf { it.dx } > 100)
  }

  @Test fun mentre_chiudi_la_freccia_non_si_muove() {
    val m = MouseIndice()
    m.vai(0, 200) { d() }
    // il dito scende di 3 cm verso il pollice mentre pizzichi: nessun movimento
    val ev = m.vai(200, 200) { t -> d(y = -t / 200f * 0.03f, pollice = 0.01f) }
    assertTrue(mosse(ev).isEmpty())
  }

  @Test fun il_tremolio_quasi_non_muove() {
    val m = MouseIndice()
    m.vai(0, 200) { d() }
    val r = java.util.Random(4)
    val ev = m.vai(200, 2000) { d(x = (r.nextFloat() - 0.5f) * 0.003f, y = (r.nextFloat() - 0.5f) * 0.003f) }
    assertTrue(mosse(ev).sumOf { kotlin.math.abs(it.dx) + kotlin.math.abs(it.dy) } < 80)
  }
}
