package it.rikyr.pannello;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.util.LinkedHashSet;

/**
 * Accende il PC dal tablet (Wake-on-LAN, dal 2026-11-29, app 1.13.0). Mentre il PC è acceso il server manda
 * all'abbinamento e alla pagina le sue schede di rete ({"mac", "broadcast", "wifi"}); il tablet le salva in
 * "pannello" -> "wol". A PC spento il pulsante "Accendi il PC" (pagina del pannello o pagina d'attesa) manda il
 * pacchetto magico: 6 byte 0xFF e 16 volte il MAC, UDP sulle porte 9 e 7, al broadcast di ogni scheda e a
 * 255.255.255.255, tre volte. Lo stesso pacchetto di server/risveglio.py (provato in tests/test_risveglio.py).
 */
final class Risveglio {
    private static final String TAG = "PannelloRisveglio";
    private static final int[] PORTE = { 9, 7 };

    private Risveglio() { }

    /** Salva le schede ricevute dal PC (JSON array). Ignora valori vuoti o non validi. */
    static void salva(Context c, String json) {
        if (json == null) return;
        try {
            JSONArray schede = new JSONArray(json);
            JSONArray buone = new JSONArray();
            for (int i = 0; i < schede.length() && buone.length() < 4; i++) {
                JSONObject s = schede.optJSONObject(i);
                if (s == null || mac(s.optString("mac")) == null) continue;
                buone.put(s);
            }
            if (buone.length() == 0) return;
            SharedPreferences p = c.getSharedPreferences("pannello", Context.MODE_PRIVATE);
            String nuovo = buone.toString();
            if (!nuovo.equals(p.getString("wol", ""))) {
                p.edit().putString("wol", nuovo).commit();
                Log.i(TAG, "schede per accendere il PC: " + nuovo);
            }
        } catch (Exception e) {
            Log.w(TAG, "schede non valide: " + e);
        }
    }

    /** true se il tablet conosce almeno una scheda del PC. */
    static boolean pronto(Context c) {
        String s = c.getSharedPreferences("pannello", Context.MODE_PRIVATE).getString("wol", "");
        return s != null && s.startsWith("[") && s.length() > 2;
    }

    /** Manda il pacchetto magico in un thread a parte. false se il tablet non conosce il PC. */
    static boolean accendi(Context c) {
        final String salvato = c.getSharedPreferences("pannello", Context.MODE_PRIVATE).getString("wol", "");
        if (salvato == null || salvato.isEmpty()) return false;
        new Thread("risveglio") {
            @Override public void run() { manda(salvato); }
        }.start();
        return true;
    }

    private static void manda(String salvato) {
        DatagramSocket s = null;
        try {
            JSONArray schede = new JSONArray(salvato);
            s = new DatagramSocket();
            s.setBroadcast(true);
            for (int giro = 0; giro < 3; giro++) {
                for (int i = 0; i < schede.length(); i++) {
                    JSONObject sc = schede.getJSONObject(i);
                    byte[] p = pacchetto(sc.optString("mac"));
                    if (p == null) continue;
                    LinkedHashSet<String> dove = new LinkedHashSet<>();
                    String b = sc.optString("broadcast", "");
                    if (!b.isEmpty()) dove.add(b);
                    dove.add("255.255.255.255");
                    for (String d : dove) {
                        for (int porta : PORTE) {
                            try {
                                s.send(new DatagramPacket(p, p.length, InetAddress.getByName(d), porta));
                            } catch (Exception e) {
                                Log.d(TAG, "invio a " + d + ":" + porta + ": " + e);
                            }
                        }
                    }
                }
                Thread.sleep(300);
            }
            Log.i(TAG, "pacchetto magico mandato a " + schede.length() + " schede del PC");
        } catch (Exception e) {
            Log.w(TAG, "accensione del PC non riuscita: " + e);
        } finally {
            if (s != null) s.close();
        }
    }

    /** 'AA:BB:CC:DD:EE:FF' (o con '-') -> 6 byte; null se non è un MAC utilizzabile. */
    static byte[] mac(String testo) {
        if (testo == null) return null;
        String cifre = testo.replaceAll("[^0-9A-Fa-f]", "");
        if (cifre.length() != 12 || cifre.matches("0+") || cifre.matches("[fF]+")) return null;
        byte[] b = new byte[6];
        for (int i = 0; i < 6; i++) b[i] = (byte) Integer.parseInt(cifre.substring(2 * i, 2 * i + 2), 16);
        return b;
    }

    static byte[] pacchetto(String testoMac) {
        byte[] m = mac(testoMac);
        if (m == null) return null;
        byte[] p = new byte[6 + 16 * 6];
        for (int i = 0; i < 6; i++) p[i] = (byte) 0xFF;
        for (int r = 0; r < 16; r++) System.arraycopy(m, 0, p, 6 + r * 6, 6);
        return p;
    }
}
