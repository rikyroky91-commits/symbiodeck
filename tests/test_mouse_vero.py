"""Mouse vero del PC (2026-11-26): i dispositivi virtuali non contano, gli avvisi non sono più di due al secondo, la
finestra di Raw Input si registra. Senza visore: python tests/test_mouse_vero.py"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import mouse_vero as mv  # noqa: E402


def test_virtuali():
    assert not mv.virtuale(r"\\?\HID#VID_046D&PID_C539&MI_01&Col01#8&2a1b&0&0000#{378de44c-56ef-11d1-bc8c-00a0c91e6bf6}")
    assert mv.virtuale(r"\\?\HID#VMULTI&Col02#1&2d595ca7&0&0001#{378de44c}")
    assert mv.virtuale(r"\\?\ROOT#HIDCLASS#0000#{378de44c}")
    assert mv.virtuale("Sunshine Virtual Mouse")
    assert not mv.virtuale("")


def test_avvisatore():
    ora = [100.0]
    avvisi = []
    a = mv.Avvisatore(lambda: avvisi.append(ora[0]), ogni=0.5, orologio=lambda: ora[0])
    for _ in range(10):          # 10 movimenti in 0,1 s: un solo avviso
        a.mosso()
        ora[0] += 0.01
    assert len(avvisi) == 1
    ora[0] += 0.5
    a.mosso()
    assert len(avvisi) == 2


def test_spostamento_relativo_e_assoluto():
    assert mv.spostamento(0, 5, -3, None) == (5, -3, None)
    dx, dy, prec = mv.spostamento(1, 1000, 1000, None, 1920, 1080)
    assert (dx, dy) == (0, 0) and prec == (1000, 1000), "primo evento assoluto: solo il riferimento"
    dx, dy, prec = mv.spostamento(1, 1000 + 65535 // 10, 1000, prec, 1920, 1080)
    assert abs(dx - 192) <= 1 and dy == 0


def test_strutture_raw_input():
    import ctypes
    # RAWMOUSE: 24 byte, lLastX all'offset 12; RAWINPUT del mouse = intestazione + RAWMOUSE
    assert ctypes.sizeof(mv._RAWMOUSE) == 24 and mv._RAWMOUSE.lLastX.offset == 12
    assert ctypes.sizeof(mv._RAWINPUT_MOUSE) == ctypes.sizeof(mv._RAWINPUTHEADER) + 24


def test_finestra_si_registra():
    righe = []
    threading.Thread(target=mv.ascolta, args=(lambda: None, lambda *p: righe.append(" ".join(map(str, p)))),
                     daemon=True).start()
    for _ in range(50):
        if righe:
            break
        time.sleep(0.05)
    assert righe and righe[0] == "mouse vero: in ascolto", righe


def test_pronto_solo_a_registrazione_riuscita_e_due_finestre():
    """[pronto] arriva dopo RegisterRawInputDevices; due finestre nello stesso processo tengono ognuna la sua
    procedura (prima la seconda sovrascriveva la prima)."""
    prima = len(mv._procedure)
    pronti = []
    for nome in ("ProvaMouseVeroA", "ProvaMouseVeroB"):
        mv.avvia(lambda: None, log=lambda *p: None, classe_nome=nome, pronto=lambda n=nome: pronti.append(n))
    for _ in range(50):
        if len(pronti) == 2:
            break
        time.sleep(0.05)
    assert sorted(pronti) == ["ProvaMouseVeroA", "ProvaMouseVeroB"], pronti
    assert len(mv._procedure) == prima + 2
    # classe già registrata (stesso nome): RegisterClass fallisce e pronto non si chiama
    falliti = []
    mv.ascolta(lambda: None, log=lambda *p: falliti.append(" ".join(map(str, p))), classe_nome="ProvaMouseVeroA",
               pronto=lambda: falliti.append("pronto"))
    assert "pronto" not in falliti and any("fallita" in r for r in falliti), falliti


if __name__ == "__main__":
    test_virtuali()
    test_avvisatore()
    test_finestra_si_registra()
    test_pronto_solo_a_registrazione_riuscita_e_due_finestre()
    print("ok")
