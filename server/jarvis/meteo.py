"""Meteo reale senza chiave API tramite MET Norway (CC BY 4.0) e ricerca città OpenStreetMap Nominatim.

Idea da Mark-LVIII (core/weather_met.py, CC BY-NC 4.0, https://github.com/FatihMakes/Mark-LVIII),
riscritta da zero in italiano per SymbioDeck (GPLv3).

Rispetta i termini di MET Norway e Nominatim:
- User-Agent identificativo.
- Coordinate arrotondate a 4 decimali.
- Cache su disco (coordinate città salvate a lungo termine; previsioni rispettano `Expires` / `If-Modified-Since`).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

URL_METEO = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
URL_GEOCODE = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "SymbioDeck-Jarvis/1.0 (https://github.com/rikyroky91-commits/symbiodeck)"
CACHE_PREDEFINITA_S = 1800

SIMBOLI_IT = {
    "clearsky": ("Sereno", "☀️"),
    "fair": ("Poco nuvoloso", "🌤️"),
    "partlycloudy": ("Parzialmente nuvoloso", "⛅"),
    "cloudy": ("Nuvoloso", "☁️"),
    "fog": ("Nebbia", "🌫️"),
    "lightrain": ("Pioggia debole", "🌦️"),
    "rain": ("Pioggia", "🌧️"),
    "heavyrain": ("Pioggia forte", "🌧️"),
    "lightrainshowers": ("Rovesci deboli", "🌦️"),
    "rainshowers": ("Rovesci", "🌦️"),
    "heavyrainshowers": ("Rovesci forti", "⛈️"),
    "lightsleet": ("Nevischio debole", "🌨️"),
    "sleet": ("Nevischio", "🌨️"),
    "snow": ("Neve", "❄️"),
    "lightsnow": ("Neve debole", "❄️"),
    "heavysnow": ("Neve forte", "❄️"),
    "thunder": ("Temporale", "⛈️"),
}


def descrivi_simbolo(codice: str) -> tuple[str, str]:
    base = str(codice or "").split("_")[0]
    if "thunder" in base:
        return SIMBOLI_IT["thunder"]
    return SIMBOLI_IT.get(base, (base.replace("_", " ").capitalize() or "Variabile", "🌡️"))


class Meteo:
    """Client meteo thread-safe con cache su file JSON."""

    def __init__(self, cartella_dati: Path, fetcher=None, orologio=time.time):
        self.cartella = Path(cartella_dati)
        self.cartella.mkdir(parents=True, exist_ok=True)
        self.file_cache = self.cartella / "meteo-cache.json"
        self._fetcher = fetcher
        self._orologio = orologio
        self._blocco = threading.Lock()
        self._cache = self._carica()

    def _carica(self) -> dict:
        try:
            d = json.loads(self.file_cache.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {"citta": {}, "previsioni": {}}
        except Exception:
            return {"citta": {}, "previsioni": {}}

    def _salva(self) -> None:
        try:
            tmp = self.file_cache.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._cache, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.file_cache)
        except Exception:
            pass

    def _http_json(self, url: str, headers: dict | None = None):
        if self._fetcher is not None:
            return self._fetcher(url, headers or {})
        import ssl
        ctx = None
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            ctx = ssl.create_default_context()
            try:
                ctx.load_default_certs(ssl.Purpose.SERVER_AUTH)
            except Exception:
                pass
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                dati = json.loads(resp.read().decode("utf-8"))
                return 200, dati, dict(resp.headers.items())
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return 304, None, dict(e.headers.items())
            raise

    def coordinate(self, citta: str) -> dict | None:
        nome = " ".join(str(citta or "").split()).strip()
        if not nome:
            return None
        chiave = nome.lower()
        with self._blocco:
            gia = self._cache.setdefault("citta", {}).get(chiave)
            if isinstance(gia, dict) and "lat" in gia and "lon" in gia:
                return gia
        q = urllib.parse.urlencode({"q": nome, "format": "json", "limit": 1, "accept-language": "it"})
        codice, dati, _hdr = self._http_json(f"{URL_GEOCODE}?{q}")
        if codice != 200 or not isinstance(dati, list) or not dati:
            return None
        primo = dati[0]
        ris = {
            "nome": str(primo.get("name") or nome),
            "etichetta": str(primo.get("display_name") or nome).split(",")[0].strip(),
            "lat": round(float(primo["lat"]), 4),
            "lon": round(float(primo["lon"]), 4),
        }
        with self._blocco:
            self._cache.setdefault("citta", {})[chiave] = ris
            self._salva()
        return ris

    def previsione(self, citta: str, forza: bool = False) -> dict:
        """Restituisce meteo attuale + prossime 6 ore per `citta`."""
        coord = self.coordinate(citta)
        if not coord:
            return {"ok": False, "errore": f"Città non trovata: {citta}"}
        chiave = f"{coord['lat']:.4f},{coord['lon']:.4f}"
        ora = self._orologio()
        with self._blocco:
            salvata = self._cache.setdefault("previsioni", {}).get(chiave)
        if not forza and isinstance(salvata, dict) and salvata.get("scade", 0) > ora:
            return {**salvata["dati"], "da_cache": True}
        headers = {}
        if isinstance(salvata, dict) and salvata.get("last_modified"):
            headers["If-Modified-Since"] = salvata["last_modified"]
        url = f"{URL_METEO}?lat={coord['lat']:.4f}&lon={coord['lon']:.4f}"
        try:
            codice, dati, hdr = self._http_json(url, headers)
        except Exception as e:
            if isinstance(salvata, dict) and salvata.get("dati"):
                return {**salvata["dati"], "da_cache": True, "avviso": str(e)}
            return {"ok": False, "errore": str(e)}
        scade = ora + CACHE_PREDEFINITA_S
        hdr_low = {str(k).lower(): str(v) for k, v in (hdr or {}).items()}
        if hdr_low.get("expires"):
            try:
                dt = parsedate_to_datetime(hdr_low["expires"])
                scade = max(ora + 300, dt.timestamp())
            except Exception:
                pass
        if codice == 304 and isinstance(salvata, dict) and salvata.get("dati"):
            with self._blocco:
                salvata["scade"] = scade
                self._salva()
            return {**salvata["dati"], "da_cache": True}
        ris = self._parse_met(dati, coord)
        with self._blocco:
            self._cache.setdefault("previsioni", {})[chiave] = {
                "scade": scade,
                "last_modified": hdr_low.get("last-modified", ""),
                "dati": ris,
            }
            self._salva()
        return ris

    def _parse_met(self, dati: dict, coord: dict) -> dict:
        serie = ((dati or {}).get("properties") or {}).get("timeseries") or []
        if not serie:
            return {"ok": False, "errore": "Nessun dato meteo disponibile"}
        adesso = serie[0]
        inst = ((adesso.get("data") or {}).get("instant") or {}).get("details") or {}
        prossima = (adesso.get("data") or {}).get("next_1_hours") or (adesso.get("data") or {}).get("next_6_hours") or {}
        simbolo = ((prossima.get("summary") or {}).get("symbol_code")) or ""
        desc, icona = descrivi_simbolo(simbolo)
        ore = []
        for voce in serie[1:7]:
            det = ((voce.get("data") or {}).get("instant") or {}).get("details") or {}
            p1 = (voce.get("data") or {}).get("next_1_hours") or {}
            sc = ((p1.get("summary") or {}).get("symbol_code")) or simbolo
            _d, ic = descrivi_simbolo(sc)
            t_str = str(voce.get("time") or "")
            ora_etichetta = t_str[11:16] if len(t_str) >= 16 else t_str
            ore.append({
                "ora": ora_etichetta,
                "temperatura": round(float(det.get("air_temperature", 0.0)), 1),
                "pioggia_mm": round(float((p1.get("details") or {}).get("precipitation_amount", 0.0)), 1),
                "icona": ic,
            })
        return {
            "ok": True,
            "citta": coord.get("etichetta") or coord.get("nome"),
            "lat": coord["lat"],
            "lon": coord["lon"],
            "temperatura": round(float(inst.get("air_temperature", 0.0)), 1),
            "umidita": round(float(inst.get("relative_humidity", 0.0))),
            "vento_kmh": round(float(inst.get("wind_speed", 0.0)) * 3.6, 1),
            "pressione_hpa": round(float(inst.get("air_pressure_at_sea_level", 0.0))),
            "descrizione": desc,
            "icona": icona,
            "pioggia_1h": round(float(((prossima.get("details") or {}).get("precipitation_amount", 0.0))), 1),
            "ore": ore,
            "fonte": "MET Norway (CC BY 4.0)",
            "aggiornato": datetime.now().strftime("%H:%M"),
        }
