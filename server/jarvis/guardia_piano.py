"""Guardia contro i cicli ripetitivi del pilota GUI (tolleranza spaziale + suggerimento correttivo).

Idea da DeskDive (`RepeatGuard` con tolleranza sulle coordinate) e da airglide (`PlanLoopGuard` con
suggerimento di autocorrezione prima di arrendersi):
- Se il pilota ripete la stessa azione (o clicca entro `tolleranza` su scala 0-1000 con stesso pulsante/doppio)
  per `soglia_avviso` volte (default 2), inietta un avviso nella risposta dello strumento per fargli cambiare
  approccio («guarda bene lo schermo, usa trova o scorri»).
- Se arriva a `max_ripetizioni` volte di fila (default 4), ferma il pilota passando all'esecutore.
- Azioni naturalmente ripetibili (`scorri`, `tasti`, `attendi`) non vengono bloccate.
"""
import json

TOLLERANZA_COORD = 8
SOGLIA_AVVISO = 2
MAX_RIPETIZIONI = 4
RIPETIBILI = frozenset({"scorri", "tasti", "attendi"})
_AZIONI_PUNTATORE = frozenset({"clic", "trascina", "trova"})


def _num(valore):
    try:
        return float(valore)
    except (TypeError, ValueError):
        return None


def _stessa_azione(nome_a: str, args_a: dict, firma_a: str,
                   nome_b: str, args_b: dict, firma_b: str, tolleranza: int) -> bool:
    if nome_a != nome_b:
        return False
    if firma_a == firma_b:
        return True
    if nome_a not in _AZIONI_PUNTATORE:
        return False
    if nome_a == "clic":
        if (str(args_a.get("pulsante", "sinistro")).lower() != str(args_b.get("pulsante", "sinistro")).lower()
                or bool(args_a.get("doppio", False)) != bool(args_b.get("doppio", False))):
            return False
        xa, ya = _num(args_a.get("x")), _num(args_a.get("y"))
        xb, yb = _num(args_b.get("x")), _num(args_b.get("y"))
        return None not in (xa, ya, xb, yb) and abs(xa - xb) <= tolleranza and abs(ya - yb) <= tolleranza
    if nome_a == "trascina":
        chiavi = ("x0", "y0", "x1", "y1")
        va = [_num(args_a.get(k)) for k in chiavi]
        vb = [_num(args_b.get(k)) for k in chiavi]
        if any(v is None for v in va + vb):
            return False
        return all(abs(a - b) <= tolleranza for a, b in zip(va, vb))
    if nome_a == "trova":
        da = str(args_a.get("descrizione") or "").strip().lower()
        db = str(args_b.get("descrizione") or "").strip().lower()
        aa = str(args_a.get("azione") or "").strip().lower()
        ab = str(args_b.get("azione") or "").strip().lower()
        return bool(da) and da == db and aa == ab
    return False


class GuardiaPiano:
    """Rileva azioni ripetute consecutivamente dal pilota e guida la correzione prima di fermare."""

    def __init__(self, soglia_avviso: int = SOGLIA_AVVISO, max_ripetizioni: int = MAX_RIPETIZIONI,
                 tolleranza: int = TOLLERANZA_COORD, ripetibili=None):
        self.soglia_avviso = max(2, int(soglia_avviso))
        self.max_ripetizioni = max(self.soglia_avviso + 1, int(max_ripetizioni))
        self.tolleranza = max(0, int(tolleranza))
        self.ripetibili = frozenset(RIPETIBILI if ripetibili is None else ripetibili)
        self._ultimo_nome = ""
        self._ultimi_args = {}
        self._ultima_firma = ""
        self._conteggio = 0

    def azzera(self):
        self._ultimo_nome = ""
        self._ultimi_args = {}
        self._ultima_firma = ""
        self._conteggio = 0

    def registra(self, nome: str, args: dict) -> tuple[str, int]:
        """Registra una chiamata di strumento e restituisce `(stato, conteggio)`:
        stato in {'ok', 'avviso', 'ferma'}."""
        nome_p = str(nome or "")
        args_p = dict(args or {})
        if nome_p in self.ripetibili:
            self.azzera()
            return "ok", 1
        firma = json.dumps(args_p, sort_keys=True, ensure_ascii=False)
        if self._conteggio > 0 and _stessa_azione(
            self._ultimo_nome, self._ultimi_args, self._ultima_firma,
            nome_p, args_p, firma, self.tolleranza,
        ):
            self._conteggio += 1
        else:
            self._ultimo_nome = nome_p
            self._ultimi_args = args_p
            self._ultima_firma = firma
            self._conteggio = 1

        if self._conteggio >= self.max_ripetizioni:
            return "ferma", self._conteggio
        if self._conteggio >= self.soglia_avviso:
            return "avviso", self._conteggio
        return "ok", self._conteggio


def nota_ripetizione(desc: str, conteggio: int) -> str:
    """Messaggio correttivo iniettato nella risposta dello strumento al secondo tentativo uguale."""
    azione = str(desc or "questa azione").strip()
    return (f"ATTENZIONE: hai già eseguito «{azione}» {conteggio} volte di fila senza effetto visibile. "
            "Guarda bene lo schermo e prova un controllo o un approccio diverso (es. usa trova, scorri, o un altro pulsante).")
