"""Lettura della CPU da LibreHardwareMonitor (server/lhm.py, dal 2026-12-11). python tests/test_lhm.py"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import lhm  # noqa: E402

# come il /data.json di LibreHardwareMonitor (ridotto), con la virgola italiana
DATI = {"id": 0, "Text": "Sensor", "Children": [{"Text": "DESKTOP", "Children": [
    {"Text": "AMD Ryzen 7 7800X3D", "ImageURL": "images_icon/cpu.png", "Children": [
        {"Text": "Clocks", "Children": [
            {"Text": "Core #1", "Value": "4.950,0 MHz", "SensorId": "/amdcpu/0/clock/1", "Type": "Clock"},
            {"Text": "Core #2", "Value": "4950,0 MHz", "SensorId": "/amdcpu/0/clock/2", "Type": "Clock"},
            {"Text": "Bus Speed", "Value": "100 MHz", "SensorId": "/amdcpu/0/clock/0", "Type": "Clock"}]},
        {"Text": "Temperatures", "Children": [
            {"Text": "Core (Tctl/Tdie)", "Value": "71,5 °C", "SensorId": "/amdcpu/0/temperature/2"},
            {"Text": "CCD1 (Tdie)", "Value": "69,0 °C", "SensorId": "/amdcpu/0/temperature/3"}]},
        {"Text": "Powers", "Children": [
            {"Text": "Package", "Value": "88,2 W", "SensorId": "/amdcpu/0/power/0", "Type": "Power"}]}]},
    {"Text": "NVIDIA GeForce RTX 3080 Ti", "ImageURL": "images_icon/nvidia.png", "Children": [
        {"Text": "GPU Core", "Value": "60,0 °C", "SensorId": "/gpu-nvidia/0/temperature/0"}]}]}]}


def test_interpreta():
    c = lhm.interpreta(DATI)
    assert c["temp"] == 71.5 and c["watt"] == 88.2
    assert c["clock"] == 4950.0
    assert lhm._valore("1,234.5 MHz") == 1234.5 and lhm._valore("4.950 MHz") == 4950.0
    assert lhm._valore("0,85 V") == 0.85 and lhm._valore("—") is None


def test_intel():
    d = {"Children": [{"Text": "Intel Core i7", "Children": [
        {"Text": "CPU Package", "Value": "55.0 °C", "SensorId": "/intelcpu/0/temperature/6", "Type": "Temperature"},
        {"Text": "Core Max", "Value": "60.0 °C", "SensorId": "/intelcpu/0/temperature/7", "Type": "Temperature"},
        {"Text": "CPU Package", "Value": "40.5 W", "SensorId": "/intelcpu/0/power/0", "Type": "Power"}]}]}
    c = lhm.interpreta(d)
    assert c == {"temp": 55.0, "watt": 40.5, "clock": None}


def test_senza_cpu():
    assert lhm.interpreta({"Children": []}) == {"temp": None, "watt": None, "clock": None}


def test_server_vero_e_ripiego():
    class G(BaseHTTPRequestHandler):
        def do_GET(self):
            corpo = json.dumps(DATI).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), G)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    t = [0.0]
    l = lhm.LibreHardwareMonitor(f"http://127.0.0.1:{srv.server_port}/data.json", adesso=lambda: t[0])
    assert l.leggi()["temp"] == 71.5
    srv.shutdown()
    srv.server_close()
    t[0] = 1
    assert l.leggi()["temp"] == 71.5          # cache di 2 s
    t[0] = 3
    assert l.leggi() is None                  # non risponde più
    t[0] = 10
    assert l.leggi() is None and l.fallito == 3   # non riprova prima di 30 s


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f()
            print("ok", nome)
