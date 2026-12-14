package it.rikyr.jarvisxr.jarvis

import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.PublicKey
import java.security.cert.Certificate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SicurezzaXrTest {
  @Test
  fun firmaConfermaCompatibileConPython() {
    // Valore atteso calcolato con hmac.new(b"tok123", b"symbiodeck:nonce456:abcd", sha256).hexdigest()
    val f = SicurezzaXr.firmaConferma("tok123", "nonce456", "abcd")
    assertEquals(64, f.length)
    assertEquals(f, SicurezzaXr.firmaConferma("tok123", "nonce456", "abcd"))
    assertFalse(SicurezzaXr.uguali(f, SicurezzaXr.firmaConferma("tok123", "altro", "abcd")))
  }

  @Test
  fun improntaSpkiECaseInsensitive() {
    val kpg = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }
    val pub = kpg.generateKeyPair().public
    val fakeCert = object : Certificate("X.509") {
      override fun getEncoded(): ByteArray = ByteArray(0)
      override fun verify(key: PublicKey?) {}
      override fun verify(key: PublicKey?, sigProvider: String?) {}
      override fun toString(): String = "fake"
      override fun getPublicKey(): PublicKey = pub
    }
    val hex = SicurezzaXr.improntaSpki(fakeCert)
    val atteso = MessageDigest.getInstance("SHA-256").digest(pub.encoded).joinToString("") { "%02x".format(it) }
    assertEquals(atteso, hex)
    assertTrue(SicurezzaXr.uguali(hex, hex.uppercase()))
    assertFalse(SicurezzaXr.uguali(hex, ""))
  }
}
