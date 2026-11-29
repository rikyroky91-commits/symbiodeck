package it.rikyr.pannello;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.BatteryManager;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;

/**
 * Come sta il tablet (dal 2026-11-29, app 1.13.0): è uno SHIELD del 2014 sempre in carica accanto al PC, e la
 * batteria è la parte che soffre. La pagina del pannello lo chiede ogni 15 s (Pannello.saluteTablet) e mostra un
 * avviso giallo da 40 °C e rosso da 45 °C. Idea dalle tessere "batteria/temperatura" della modalità Dock di
 * Homedroid (GPL-3.0), riscritta da zero.
 *
 * {"livello": 82, "carica": true, "batteria": 31.5, "cpu": 44.0 (o assente), "salute": "buona"|"surriscaldata"|...}
 */
final class Salute {
    private Salute() { }

    static String leggi(Context c) {
        JSONObject j = new JSONObject();
        try {
            Intent b = c.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (b != null) {
                int scala = b.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
                int livello = b.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
                if (livello >= 0 && scala > 0) j.put("livello", livello * 100 / scala);
                j.put("carica", b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0);
                int decimi = b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Integer.MIN_VALUE);
                if (decimi != Integer.MIN_VALUE && decimi > -400 && decimi < 1000) j.put("batteria", decimi / 10.0);
                j.put("salute", salute(b.getIntExtra(BatteryManager.EXTRA_HEALTH, 0)));
            }
            Double cpu = temperaturaCpu();
            if (cpu != null) j.put("cpu", cpu);
        } catch (Exception e) {
            try { j.put("errore", String.valueOf(e)); } catch (Exception ignorata) { /* niente */ }
        }
        return j.toString();
    }

    private static String salute(int h) {
        switch (h) {
            case BatteryManager.BATTERY_HEALTH_GOOD: return "buona";
            case BatteryManager.BATTERY_HEALTH_OVERHEAT: return "surriscaldata";
            case BatteryManager.BATTERY_HEALTH_DEAD: return "esaurita";
            case BatteryManager.BATTERY_HEALTH_OVER_VOLTAGE: return "sovratensione";
            case BatteryManager.BATTERY_HEALTH_COLD: return "fredda";
            case BatteryManager.BATTERY_HEALTH_UNSPECIFIED_FAILURE: return "guasto";
            default: return "sconosciuta";
        }
    }

    /** La più calda delle zone termiche leggibili (millesimi o gradi), null se nessuna si legge. */
    private static Double temperaturaCpu() {
        File[] zone = new File("/sys/class/thermal").listFiles();
        if (zone == null) return null;
        Double massima = null;
        for (File z : zone) {
            if (!z.getName().startsWith("thermal_zone")) continue;
            String tipo = riga(new File(z, "type"));
            if (tipo != null && tipo.toLowerCase().matches(".*(batt|charger|pa_therm|skin|usb).*")) continue;
            String v = riga(new File(z, "temp"));
            if (v == null) continue;
            try {
                double t = Double.parseDouble(v.trim());
                if (Math.abs(t) > 1000) t /= 1000.0;
                if (t > 5 && t < 130 && (massima == null || t > massima)) massima = t;
            } catch (NumberFormatException e) { /* zona senza numero */ }
        }
        return massima == null ? null : Math.round(massima * 10) / 10.0;
    }

    private static String riga(File f) {
        BufferedReader r = null;
        try {
            r = new BufferedReader(new FileReader(f));
            return r.readLine();
        } catch (Exception e) {
            return null;
        } finally {
            if (r != null) try { r.close(); } catch (Exception e) { /* niente */ }
        }
    }
}
