package it.rikyr.pannello;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.http.SslCertificate;
import android.os.Build;
import android.os.Bundle;
import android.util.Base64;
import android.util.Log;

import java.io.ByteArrayInputStream;
import java.math.BigInteger;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSession;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/**
 * Il collegamento in Wi-Fi col PC in HTTPS, con il certificato del PC "fissato" (idea dall'abbinamento di PhoneBox,
 * riscritta). Il PC si fa da solo un certificato (server/xr_https.py); il tablet tiene l'impronta della sua chiave
 * pubblica (SHA-256 della SubjectPublicKeyInfo, esadecimale) e accetta quel certificato e nessun altro. Così la chiave
 * del pannello, il microfono e la voce di Jarvis non passano più in chiaro sulla rete di casa.
 *
 * L'impronta arriva col cavo USB (canale fidato), oppure in Wi-Fi con l'abbinamento a codice (Abbinamento.java), oppure,
 * per un tablet già abbinato, con la prova HMAC della sua chiave ({@link #firma}). Col cavo USB si resta in http su
 * 127.0.0.1 (adb reverse: non passa dalla rete).
 */
final class Sicurezza {
    private static final String TAG = "PannelloSicurezza";
    private static volatile Context app;
    private static final SecureRandom CASO = new SecureRandom();

    private Sicurezza() {}

    /** All'avvio dell'app: ogni HttpsURLConnection (anche quella di MediaPlayer per le clip della sentinella) accetta
     *  i certificati normali e, in più, quello del PC con l'impronta fissata. */
    static void installa(Context c) {
        app = c.getApplicationContext();
        semina(app);
        try {
            SSLContext ctx = SSLContext.getInstance("TLS");
            ctx.init(null, new TrustManager[] { new Fiducia(sistema(), null) }, null);
            HttpsURLConnection.setDefaultSSLSocketFactory(ctx.getSocketFactory());
            final HostnameVerifier normale = HttpsURLConnection.getDefaultHostnameVerifier();
            HttpsURLConnection.setDefaultHostnameVerifier(new HostnameVerifier() {
                @Override public boolean verify(String host, SSLSession s) {
                    // il certificato del PC porta gli IP che aveva quando è stato fatto: conta l'impronta, non il nome
                    return normale.verify(host, s) || sessioneFissata(s, impronta());
                }
            });
        } catch (Exception e) {
            Log.w(TAG, "HTTPS col certificato del PC non disponibile: " + e);
        }
    }

    /** APK personale (costruisci.py) fatto su un PC con l'HTTPS: chiave e impronta scritte nell'APK diventano quelle
     *  del tablet, così in Wi-Fi si parte già in HTTPS. */
    private static void semina(Context c) {
        SharedPreferences p = prefs(c);
        if (Config.IMPRONTA.isEmpty() || !p.getString("impronta", "").isEmpty()) return;
        SharedPreferences.Editor e = p.edit().putString("impronta", Config.IMPRONTA);
        String t = Config.URL_USB.isEmpty() ? null : android.net.Uri.parse(Config.URL_USB).getQueryParameter("t");
        if (p.getString("token", "").isEmpty() && t != null && !t.equals(p.getString("chiave_rifiutata", "")))
            e.putString("token", t);
        e.commit();
    }

    /** L'impronta fissata ("" se il tablet non ne ha ancora una). */
    static String impronta() {
        Context c = app;
        return c == null ? "" : prefs(c).getString("impronta", "");
    }

    private static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("pannello", Context.MODE_PRIVATE);
    }

    /** Tablet abbinato prima dell'HTTPS: ha la chiave ma non l'impronta, va cercato il PC per fissarla. */
    static boolean daMigrare(Context c) {
        SharedPreferences p = prefs(c);
        return !p.getString("token", "").isEmpty() && p.getString("impronta", "").isEmpty();
    }

    /** Connessione HTTPS che accetta solo il certificato con questa impronta (abbinamento: l'impronta non è ancora
     *  salvata). */
    static HttpsURLConnection apri(String url, String impronta) throws Exception {
        HttpsURLConnection c = (HttpsURLConnection) new URL(url).openConnection();
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(null, new TrustManager[] { new Fiducia(null, impronta) }, null);
        c.setSSLSocketFactory(ctx.getSocketFactory());
        final String attesa = impronta;
        c.setHostnameVerifier(new HostnameVerifier() {
            @Override public boolean verify(String host, SSLSession s) { return sessioneFissata(s, attesa); }
        });
        return c;
    }

    /** WebView: un certificato non riconosciuto passa solo se è quello del PC. */
    static boolean accetta(SslCertificate sc) {
        String fissata = impronta();
        if (sc == null || fissata.isEmpty()) return false;
        try {
            X509Certificate x;
            if (Build.VERSION.SDK_INT >= 29) {
                x = sc.getX509Certificate();
            } else {
                Bundle b = SslCertificate.saveState(sc);
                byte[] der = b == null ? null : b.getByteArray("x509-certificate");
                if (der == null) return false;
                x = (X509Certificate) CertificateFactory.getInstance("X.509")
                        .generateCertificate(new ByteArrayInputStream(der));
            }
            return x != null && uguali(impronta(x), fissata);
        } catch (Exception e) {
            Log.w(TAG, "certificato della pagina non leggibile: " + e);
            return false;
        }
    }

    static String impronta(Certificate c) throws Exception {
        return esadecimale(MessageDigest.getInstance("SHA-256").digest(c.getPublicKey().getEncoded()));
    }

    /** Le 6 cifre da confrontare con quelle sul PC (stesso calcolo di xr_https.codice_controllo). */
    static String codice(String impronta, String nonce) {
        try {
            byte[] h = MessageDigest.getInstance("SHA-256")
                    .digest((impronta + ":" + nonce).getBytes(StandardCharsets.UTF_8));
            return String.format(java.util.Locale.ROOT, "%06d", new BigInteger(1, h).mod(BigInteger.valueOf(1_000_000)).intValue());
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    /** HMAC-SHA256(chiave, "symbiodeck:nonce:impronta"), come xr_https.firma_conferma. */
    static String firma(String token, String nonce, String impronta) {
        try {
            Mac m = Mac.getInstance("HmacSHA256");
            m.init(new SecretKeySpec(token.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            return esadecimale(m.doFinal(("symbiodeck:" + nonce + ":" + impronta).getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    static String nonce() {
        byte[] b = new byte[18];
        CASO.nextBytes(b);
        return Base64.encodeToString(b, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
    }

    /** Confronto a tempo costante (le firme). */
    static boolean uguali(String a, String b) {
        return a != null && b != null && MessageDigest.isEqual(a.getBytes(StandardCharsets.UTF_8),
                b.getBytes(StandardCharsets.UTF_8));
    }

    private static boolean sessioneFissata(SSLSession s, String fissata) {
        if (fissata == null || fissata.isEmpty()) return false;
        try {
            Certificate[] catena = s.getPeerCertificates();
            return catena.length > 0 && uguali(impronta(catena[0]), fissata);
        } catch (Exception e) {
            return false;
        }
    }

    private static String esadecimale(byte[] b) {
        StringBuilder s = new StringBuilder(b.length * 2);
        for (byte x : b) s.append(Character.forDigit((x >> 4) & 0xf, 16)).append(Character.forDigit(x & 0xf, 16));
        return s.toString();
    }

    private static X509TrustManager sistema() throws Exception {
        TrustManagerFactory f = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        f.init((KeyStore) null);
        for (TrustManager t : f.getTrustManagers())
            if (t instanceof X509TrustManager) return (X509TrustManager) t;
        throw new IllegalStateException("nessun X509TrustManager di sistema");
    }

    /** Fiducia di sistema e, se non basta, l'impronta fissata. Con {@code soloQuesta} vale solo quell'impronta. */
    private static final class Fiducia implements X509TrustManager {
        private final X509TrustManager sistema;
        private final String soloQuesta;

        Fiducia(X509TrustManager sistema, String soloQuesta) {
            this.sistema = sistema;
            this.soloQuesta = soloQuesta;
        }

        @Override public void checkServerTrusted(X509Certificate[] catena, String tipo) throws CertificateException {
            if (catena == null || catena.length == 0) throw new CertificateException("nessun certificato");
            if (soloQuesta != null) {
                if (fissato(catena[0], soloQuesta)) return;
                throw new CertificateException("non è il certificato del PC");
            }
            try {
                sistema.checkServerTrusted(catena, tipo);
            } catch (CertificateException e) {
                if (!fissato(catena[0], impronta())) throw e;
            }
        }

        private static boolean fissato(X509Certificate c, String attesa) {
            try {
                return attesa != null && !attesa.isEmpty() && uguali(impronta(c), attesa);
            } catch (Exception e) {
                return false;
            }
        }

        @Override public void checkClientTrusted(X509Certificate[] catena, String tipo) throws CertificateException {
            if (sistema == null) throw new CertificateException("non usato");
            sistema.checkClientTrusted(catena, tipo);
        }

        @Override public X509Certificate[] getAcceptedIssuers() {
            return sistema == null ? new X509Certificate[0] : sistema.getAcceptedIssuers();
        }
    }
}
