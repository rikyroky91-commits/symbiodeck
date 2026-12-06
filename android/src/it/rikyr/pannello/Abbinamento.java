package it.rikyr.pannello;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.util.Log;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

import javax.net.ssl.HttpsURLConnection;

/**
 * Trova il PC da solo, senza ricompilare l'APK. Ogni 3 s:
 *  1. chiede la chiave a http://127.0.0.1:47800/api/abbina (tablet col cavo USB e adb reverse attivo);
 *  2. manda in broadcast "PANNELLO-PC?" sulla porta UDP 47801 e aspetta la risposta del server.
 * Il server dà la chiave solo con l'abbinamento aperto (primo avvio o pulsante "Abbina un tablet" sul PC).
 * Senza chiave la risposta serve comunque a ritrovare il PC già abbinato se il suo IP è cambiato.
 *
 * Dal 2026-12-06, se il PC ha l'HTTPS (risposta UDP con "https" e "impronta"), in Wi-Fi si passa solo da lì, con
 * il certificato fissato (Sicurezza.java):
 *  - tablet già abbinato, impronta uguale a quella salvata: si aggiorna solo l'indirizzo (https);
 *  - tablet già abbinato senza impronta (o con un'impronta diversa): il PC prova di conoscere la nostra chiave con
 *    un HMAC (/api/abbina/conferma) e allora l'impronta si fissa; la chiave non viaggia;
 *  - tablet nuovo, abbinamento aperto: si chiede in TLS con un nonce (/api/abbina/rete), il tablet mostra il codice
 *    di 6 cifre che compare anche sul PC, e dopo il Consenti la chiave arriva sulla stessa connessione fissata.
 * PC senza HTTPS (manca il pacchetto cryptography): il giro di prima.
 */
final class Abbinamento extends Thread {
    interface Esito {
        void riuscito();
        /** Codice da confrontare con quello sul PC (null: niente da mostrare) e stato: "confronta", "rifiutata"
         *  o null (la pagina d'attesa ha i testi in italiano e in inglese). */
        void codice(String codice, String nota);
    }

    private static final String TAG = "PannelloAbbinamento";
    private static final int PORTA = 47800;
    private final Context contesto;
    private final Esito esito;
    private volatile boolean attivo = true;
    // abbinamento in HTTPS in corso: un nonce per tutto il giro (così il codice non cambia a ogni tentativo)
    private String nonce, idRichiesta, baseRichiesta, improntaRichiesta;
    private int erroriRichiesta = 0;
    private JSONObject ultimaRisposta;   // l'ultima risposta UDP del PC (nome, app del monitor, schede per il risveglio)
    private final int giri;              // 0: finché non riesce; altrimenti si smette dopo tanti giri (migrazione)

    Abbinamento(Context c, Esito esito) { this(c, esito, 0); }

    Abbinamento(Context c, Esito esito, int giri) {
        super("abbinamento");
        setDaemon(true);
        this.contesto = c.getApplicationContext();
        this.esito = esito;
        this.giri = giri;
    }

    void ferma() { attivo = false; interrupt(); }

    @Override public void run() {
        for (int n = 1; attivo; n++) {
            if (provaUsb() || provaRete()) {
                if (attivo) esito.riuscito();
                return;
            }
            if (giri > 0 && n >= giri && idRichiesta == null) return;
            try { Thread.sleep(3000); } catch (InterruptedException e) { return; }
        }
    }

    private boolean provaUsb() {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL("http://127.0.0.1:" + PORTA + "/api/abbina").openConnection();
            c.setConnectTimeout(1500);
            c.setReadTimeout(3000);
            if (c.getResponseCode() != 200) return false;
            return salva(new JSONObject(leggi(c.getInputStream())), "127.0.0.1", true);
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    private boolean provaRete() {
        if (idRichiesta != null) return esitoRichiesta();
        DatagramSocket s = null;
        try {
            s = new DatagramSocket();
            s.setBroadcast(true);
            s.setSoTimeout(2000);
            byte[] domanda = "PANNELLO-PC?".getBytes("UTF-8");
            s.send(new DatagramPacket(domanda, domanda.length, InetAddress.getByName("255.255.255.255"), PORTA + 1));
            byte[] buf = new byte[1024];
            DatagramPacket risposta = new DatagramPacket(buf, buf.length);
            s.receive(risposta);
            JSONObject j = new JSONObject(new String(risposta.getData(), 0, risposta.getLength(), "UTF-8"));
            return dallaRete(j, risposta.getAddress().getHostAddress());
        } catch (SocketTimeoutException e) {
            return false;
        } catch (Exception e) {
            Log.d(TAG, "broadcast: " + e);
            return false;
        } finally {
            if (s != null) s.close();
        }
    }


    /** Risposta UDP del PC: col giro HTTPS se il PC ce l'ha, altrimenti come prima. */
    private boolean dallaRete(JSONObject j, String ip) {
        if (j.optInt("pannello", 0) != 1) return false;
        ultimaRisposta = j;
        String impronta = j.optString("impronta", "");
        int https = j.optInt("https", 0);
        if (impronta.length() != 64 || https <= 0) {
            // un tablet che ha già un'impronta non torna mai in chiaro: una risposta senza HTTPS può essere finta
            if (!Sicurezza.impronta().isEmpty()) return false;
            return salva(j, ip, false);
        }
        String base = "https://" + (ip.contains(":") ? "[" + ip + "]" : ip) + ":" + https;
        SharedPreferences p = contesto.getSharedPreferences("pannello", Context.MODE_PRIVATE);
        String token = p.getString("token", "");
        if (!token.isEmpty()) {
            if (Sicurezza.uguali(impronta, p.getString("impronta", "")) || conferma(base, impronta, token)) {
                salvaHttps(j, ip, https, impronta, token);
                return true;
            }
            Log.w(TAG, "il PC " + ip + " non conosce la nostra chiave: non lo si usa senza un nuovo abbinamento");
        }
        if (!j.optBoolean("aperto", false)) return false;
        chiedi(base, impronta);
        return false;
    }

    /** Il PC dimostra di conoscere la nostra chiave (HMAC con l'impronta che vediamo noi): allora è lui. */
    private boolean conferma(String base, String impronta, String token) {
        HttpsURLConnection c = null;
        try {
            String n = Sicurezza.nonce();
            c = Sicurezza.apri(base + "/api/abbina/conferma?n=" + n, impronta);
            c.setConnectTimeout(2000);
            c.setReadTimeout(4000);
            if (c.getResponseCode() != 200) return false;
            String firma = new JSONObject(leggi(c.getInputStream())).optString("firma", "");
            boolean ok = Sicurezza.uguali(firma, Sicurezza.firma(token, n, impronta));
            Log.i(TAG, ok ? "impronta del PC confermata" : "firma del PC sbagliata");
            return ok;
        } catch (Exception e) {
            Log.d(TAG, "conferma: " + e);
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** Chiede l'abbinamento in TLS e mostra il codice; la risposta si guarda ai giri dopo (esitoRichiesta). */
    private void chiedi(String base, String impronta) {
        if (nonce == null || !impronta.equals(improntaRichiesta)) nonce = Sicurezza.nonce();
        HttpsURLConnection c = null;
        try {
            c = Sicurezza.apri(base + "/api/abbina/rete", impronta);
            c.setConnectTimeout(2000);
            c.setReadTimeout(4000);
            c.setDoOutput(true);
            c.setRequestMethod("POST");
            c.setRequestProperty("Content-Type", "application/json");
            byte[] corpo = new JSONObject().put("nonce", nonce).put("nome", Build.MODEL).toString()
                    .getBytes(StandardCharsets.UTF_8);
            OutputStream out = c.getOutputStream();
            out.write(corpo);
            out.close();
            if (c.getResponseCode() != 200) return;
            idRichiesta = new JSONObject(leggi(c.getInputStream())).optString("id", null);
            baseRichiesta = base;
            improntaRichiesta = impronta;
            erroriRichiesta = 0;
            if (idRichiesta != null)
                esito.codice(Sicurezza.codice(impronta, nonce), "confronta");
        } catch (Exception e) {
            Log.d(TAG, "richiesta di abbinamento: " + e);
        } finally {
            if (c != null) c.disconnect();
        }
    }

    private boolean esitoRichiesta() {
        HttpsURLConnection c = null;
        try {
            c = Sicurezza.apri(baseRichiesta + "/api/abbina/rete?id=" + URLEncoder.encode(idRichiesta, "UTF-8"),
                    improntaRichiesta);
            c.setConnectTimeout(2000);
            c.setReadTimeout(4000);
            if (c.getResponseCode() != 200) throw new java.io.IOException("risposta " + c.getResponseCode());
            JSONObject j = new JSONObject(leggi(c.getInputStream()));
            erroriRichiesta = 0;
            String stato = j.optString("stato", "");
            if ("attesa".equals(stato)) return false;
            if ("ok".equals(stato) && !j.optString("token", "").isEmpty()) {
                String host = new URL(baseRichiesta).getHost().replace("[", "").replace("]", "");
                int porta = new URL(baseRichiesta).getPort();
                JSONObject info = ultimaRisposta != null ? ultimaRisposta : new JSONObject().put("pannello", 1);
                salvaHttps(info, host, porta, improntaRichiesta, j.getString("token"));
                esito.codice(null, null);
                azzera(true);
                return true;
            }
            // rifiutata, scaduta o sconosciuta (abbinamento chiuso, PC riavviato): al giro dopo un codice nuovo
            esito.codice(null, "no".equals(stato) ? "rifiutata" : null);
            azzera(true);
        } catch (Exception e) {
            if (++erroriRichiesta >= 5) { esito.codice(null, null); azzera(true); }
        } finally {
            if (c != null) c.disconnect();
        }
        return false;
    }

    private void azzera(boolean ancheNonce) {
        idRichiesta = baseRichiesta = null;
        erroriRichiesta = 0;
        if (ancheNonce) { nonce = null; improntaRichiesta = null; }
    }

    /** PC in HTTPS: chiave, impronta e indirizzo https (niente più indirizzo in chiaro sulla rete). */
    private void salvaHttps(JSONObject j, String ip, int https, String impronta, String token) {
        SharedPreferences p = contesto.getSharedPreferences("pannello", Context.MODE_PRIVATE);
        String host = ip.contains(":") ? "[" + ip + "]" : ip;
        SharedPreferences.Editor e = p.edit()
                .putString("token", token)
                .putString("impronta", impronta)
                .putInt("porta_https", https)
                .putString("url_usb", "http://127.0.0.1:" + j.optInt("porta", p.getInt("porta", PORTA)) + "/?t=" + token)
                .putString("url_rete", "https://" + host + ":" + https + "/?t=" + token + "&tablet=1");
        if (j.has("pc")) e.putString("pc_nome", j.optString("pc", ""));
        if (j.has("app_monitor")) e.putString("app_monitor", j.optString("app_monitor", "Virtual Display"));
        if (j.has("app_monitor_uuid")) e.putString("app_monitor_uuid", j.optString("app_monitor_uuid", ""));
        if (j.has("porta")) e.putInt("porta", j.optInt("porta", PORTA));
        e.commit();
        if (j.optJSONArray("wol") != null) Risveglio.salva(contesto, j.optJSONArray("wol").toString());
        Log.i(TAG, "PC trovato in HTTPS: " + ip);
    }

    /** Salva gli indirizzi del PC. Senza chiave nella risposta vale solo se il tablet ne ha già una. */
    private boolean salva(JSONObject j, String ip, boolean usb) {
        if (j.optInt("pannello", 0) != 1) return false;
        SharedPreferences p = contesto.getSharedPreferences("pannello", Context.MODE_PRIVATE);
        String token = j.optString("token", p.getString("token", ""));
        if (token.isEmpty()) return false;
        int porta = j.optInt("porta", PORTA);
        SharedPreferences.Editor e = p.edit()
                .putString("token", token)
                .putString("pc_nome", j.optString("pc", ""))
                .putString("app_monitor", j.optString("app_monitor", "Virtual Display"))
                .putString("app_monitor_uuid", j.optString("app_monitor_uuid", ""))
                .putString("url_usb", "http://127.0.0.1:" + porta + "/?t=" + token);
        e.putInt("porta", porta);
        String impronta = j.optString("impronta", "");
        int https = j.optInt("https", 0);
        if (usb && impronta.length() == 64 && https > 0) {
            // col cavo l'impronta è affidabile: da qui in poi in Wi-Fi solo HTTPS, anche per l'indirizzo già noto
            e.putString("impronta", impronta).putInt("porta_https", https);
            String vecchio = p.getString("url_rete", "");
            if (vecchio.startsWith("http://")) {
                String host = android.net.Uri.parse(vecchio).getHost();
                if (host != null) e.putString("url_rete", "https://" + (host.contains(":") ? "[" + host + "]" : host)
                        + ":" + https + "/?t=" + token + "&tablet=1");
            }
        }
        if (!usb) e.putString("url_rete", "http://" + ip + ":" + porta + "/?t=" + token);
        e.commit();
        if (j.optJSONArray("wol") != null) Risveglio.salva(contesto, j.optJSONArray("wol").toString());
        Log.i(TAG, "PC trovato: " + (usb ? "USB" : ip));
        return true;
    }

    private static String leggi(InputStream in) throws java.io.IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] buf = new byte[1024];
        for (int n; (n = in.read(buf)) > 0; ) b.write(buf, 0, n);
        return b.toString("UTF-8");
    }
}
