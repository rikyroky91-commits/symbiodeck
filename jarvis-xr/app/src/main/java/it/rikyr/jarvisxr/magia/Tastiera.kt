package it.rikyr.jarvisxr.magia

/**
 * Dai tasti di Android ai tasti virtuali di Windows (VK_*), per mandare al PC in Moonlight quello che scrivi sulla
 * tastiera "sul tavolo" di Meta (Surface Keyboard) o su una tastiera vera. Le lettere e i numeri vanno per posizione:
 * con la tastiera italiana sul PC i simboli seguono la disposizione del PC. Logica pura, prove in app/src/test.
 */
object Tastiera {
  // i codici di android.view.KeyEvent (numeri fissi dell'API, così la mappa si prova senza Android)
  private val MAPPA: Map<Int, Int> = buildMap {
    for (i in 0..25) put(29 + i, 0x41 + i)        // KEYCODE_A..Z → 'A'..'Z'
    for (i in 0..9) put(7 + i, 0x30 + i)          // KEYCODE_0..9 → '0'..'9'
    for (i in 0..11) put(131 + i, 0x70 + i)       // KEYCODE_F1..F12 → VK_F1..F12
    put(62, 0x20)    // SPACE
    put(66, 0x0D)    // ENTER
    put(160, 0x0D)   // NUMPAD_ENTER
    put(67, 0x08)    // DEL (indietro)
    put(112, 0x2E)   // FORWARD_DEL (canc)
    put(61, 0x09)    // TAB
    put(111, 0x1B)   // ESCAPE
    put(19, 0x26); put(20, 0x28); put(21, 0x25); put(22, 0x27)   // frecce su, giù, sinistra, destra
    put(59, 0xA0); put(60, 0xA1)     // SHIFT
    put(113, 0xA2); put(114, 0xA3)   // CTRL
    put(57, 0xA4); put(58, 0xA5)     // ALT
    put(117, 0x5B); put(118, 0x5C)   // META = tasto Windows
    put(115, 0x14)   // CAPS_LOCK
    put(122, 0x24); put(123, 0x23)   // HOME, END
    put(92, 0x21); put(93, 0x22)     // PAGE_UP, PAGE_DOWN
    put(124, 0x2D)   // INSERT
    put(55, 0xBC)    // COMMA
    put(56, 0xBE)    // PERIOD
    put(69, 0xBD)    // MINUS
    put(70, 0xBB)    // EQUALS
    put(71, 0xDB); put(72, 0xDD)     // [ ]
    put(73, 0xDC)    // BACKSLASH
    put(74, 0xBA)    // SEMICOLON
    put(75, 0xDE)    // APOSTROPHE
    put(76, 0xBF)    // SLASH
    put(68, 0xC0)    // GRAVE
  }

  /** Il tasto di Windows per Moonlight (VK con il bit 0x8000, come fa Moonlight), o null se non lo conosco. */
  fun perMoonlight(codiceAndroid: Int): Short? = MAPPA[codiceAndroid]?.let { (0x8000 or it).toShort() }

  /** I modificatori di Moonlight (shift 1, ctrl 2, alt 4, meta 8) dallo stato meta di Android. */
  fun modificatori(metaAndroid: Int): Byte {
    var m = 0
    if (metaAndroid and 0x1 != 0) m = m or 0x01          // META_SHIFT_ON
    if (metaAndroid and 0x1000 != 0) m = m or 0x02       // META_CTRL_ON
    if (metaAndroid and 0x2 != 0) m = m or 0x04          // META_ALT_ON
    if (metaAndroid and 0x10000 != 0) m = m or 0x08      // META_META_ON
    return m.toByte()
  }
}
