package it.rikyr.jarvisxr.jarvis

import java.nio.charset.StandardCharsets
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.Certificate
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSession
import javax.net.ssl.TrustManager
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import okhttp3.OkHttpClient

/**
 * Collegamento HTTPS verso il PC con certificato fissato (SHA-256 della SubjectPublicKeyInfo), stesso schema di
 * server/xr_https.py e del tablet (Sicurezza.java). Così la chiave e l'audio del visore non passano in chiaro
 * sulla Wi-Fi e la ricerca UDP non può essere dirottata da un altro dispositivo.
 */
object SicurezzaXr {
  private val CASO = SecureRandom()

  fun improntaSpki(cert: Certificate): String {
    val spki = cert.publicKey.encoded
    val digest = MessageDigest.getInstance("SHA-256").digest(spki)
    return digest.joinToString("") { "%02x".format(it) }
  }

  fun firmaConferma(token: String, nonce: String, improntaHex: String): String {
    val mac = Mac.getInstance("HmacSHA256")
    mac.init(SecretKeySpec(token.toByteArray(StandardCharsets.UTF_8), "HmacSHA256"))
    val h = mac.doFinal("symbiodeck:$nonce:$improntaHex".toByteArray(StandardCharsets.UTF_8))
    return h.joinToString("") { "%02x".format(it) }
  }

  fun nuovoNonce(): String {
    val caratteri = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
    return buildString(24) {
      repeat(24) { append(caratteri[CASO.nextInt(caratteri.length)]) }
    }
  }

  fun uguali(a: String?, b: String?): Boolean {
    if (a.isNullOrEmpty() || b.isNullOrEmpty()) return false
    return MessageDigest.isEqual(
        a.lowercase().toByteArray(StandardCharsets.US_ASCII),
        b.lowercase().toByteArray(StandardCharsets.US_ASCII),
    )
  }

  private fun sistema(): X509TrustManager {
    val f = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
    f.init(null as KeyStore?)
    return f.trustManagers.filterIsInstance<X509TrustManager>().first()
  }

  fun trustManager(getImpronta: () -> String, soloQuesta: String? = null): X509TrustManager {
    val sis = if (soloQuesta == null) sistema() else null
    return object : X509TrustManager {
      override fun checkServerTrusted(catena: Array<X509Certificate>?, tipo: String?) {
        if (catena.isNullOrEmpty()) throw CertificateException("nessun certificato")
        val attesa = soloQuesta ?: getImpronta()
        if (soloQuesta != null) {
          if (uguali(improntaSpki(catena[0]), attesa)) return
          throw CertificateException("non è il certificato del PC")
        }
        try {
          sis!!.checkServerTrusted(catena, tipo)
        } catch (e: CertificateException) {
          if (!uguali(improntaSpki(catena[0]), attesa)) throw e
        }
      }

      override fun checkClientTrusted(catena: Array<X509Certificate>?, tipo: String?) {
        sis?.checkClientTrusted(catena, tipo) ?: throw CertificateException("non usato")
      }

      override fun getAcceptedIssuers(): Array<X509Certificate> = sis?.acceptedIssuers ?: emptyArray()
    }
  }

  fun verifier(getImpronta: () -> String, soloQuesta: String? = null): HostnameVerifier {
    val base = HttpsURLConnection.getDefaultHostnameVerifier()
    return HostnameVerifier { host, session: SSLSession ->
      val attesa = soloQuesta ?: getImpronta()
      val peer = runCatching { session.peerCertificates.firstOrNull() }.getOrNull()
      val fissato = peer != null && uguali(improntaSpki(peer), attesa)
      if (soloQuesta != null) fissato else (base.verify(host, session) || fissato)
    }
  }

  fun clientFissato(base: OkHttpClient, getImpronta: () -> String, soloQuesta: String? = null): OkHttpClient {
    val tm = trustManager(getImpronta, soloQuesta)
    val ctx = SSLContext.getInstance("TLS").apply { init(null, arrayOf<TrustManager>(tm), null) }
    return base.newBuilder()
        .sslSocketFactory(ctx.socketFactory, tm)
        .hostnameVerifier(verifier(getImpronta, soloQuesta))
        .build()
  }

  /** Anche VideoView (HttpsURLConnection) usa il certificato fissato del PC per i video in HTTPS. */
  fun installaPredefinito(getImpronta: () -> String) {
    runCatching {
      val tm = trustManager(getImpronta)
      val ctx = SSLContext.getInstance("TLS").apply { init(null, arrayOf<TrustManager>(tm), null) }
      HttpsURLConnection.setDefaultSSLSocketFactory(ctx.socketFactory)
      HttpsURLConnection.setDefaultHostnameVerifier(verifier(getImpronta))
    }
  }
}
