# Prove di KILLA SCHERMO fuori da NVDA: moduli di NVDA finti, server Gemini finto.
import json
import os
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, "..", "addon", "globalPlugins"))

# ------------------------------------------------------------ NVDA finto
DETTI = []


def _modulo(nome, **cose):
	m = types.ModuleType(nome)
	m.__dict__.update(cose)
	sys.modules[nome] = m
	return m


class Rett(tuple):
	pass


class Oggetto:
	def __init__(self, loc, nome="", ident=""):
		self.location = loc
		self.name = nome
		self.UIAAutomationId = ident
		self.windowClassName = "Finta"
		self.windowHandle = 1
		self.role = types.SimpleNamespace(name="BUTTON", displayString="pulsante")
		self.appModule = types.SimpleNamespace(appName="prova")


class Conf(dict):
	spec = {}


def prepara_nvda(cartella):
	conf = Conf()
	conf["killaSchermo"] = {"chiave": "buona", "dettaglio": "breve", "ocr": True, "live_intervallo": 0, "live_api": False}
	navigatore = {"o": Oggetto((10, 20, 300, 200))}
	desktop = Oggetto((0, 0, 1920, 1080))
	_modulo("addonHandler", initTranslation=lambda: None)
	_modulo("api", getNavigatorObject=lambda: navigatore["o"], getDesktopObject=lambda: desktop, getForegroundObject=lambda: desktop)
	_modulo("config", conf=conf)
	_modulo("globalPluginHandler", GlobalPlugin=type("GlobalPlugin", (), {"__init__": lambda self: None}))
	_modulo("globalVars", appArgs=types.SimpleNamespace(secure=False, configPath=cartella))
	dialoghi = []

	class Dialogo:
		def __init__(self, parent, msg, titolo, valore=""):
			self.msg, self.valore = msg, valore
			dialoghi.append(self)

		def GetValue(self):
			return self.valore

	def esegui_dialogo(dlg, cb):
		dlg.callback = cb

	gui = _modulo("gui", mainFrame=types.SimpleNamespace(popupSettingsDialog=lambda *a: DETTI.append("IMPOSTAZIONI")), runScriptModalDialog=esegui_dialogo)
	sd = _modulo("gui.settingsDialogs", SettingsPanel=object, NVDASettingsDialog=types.SimpleNamespace(categoryClasses=[]))
	_modulo("gui.guiHelper")
	gui.settingsDialogs = sd
	gui.guiHelper = sys.modules["gui.guiHelper"]
	_modulo("tones", beep=lambda *a: None)
	_modulo("ui", message=lambda t: DETTI.append(t), browseableMessage=lambda *a, **k: DETTI.append(("FINESTRA", a[0])))
	coda = []
	_modulo("wx", CallAfter=lambda f, *a, **k: coda.append((f, a)), CallLater=lambda ms, f, *a: f(*a), ID_OK=5100, TextEntryDialog=Dialogo)
	_modulo("logHandler", log=types.SimpleNamespace(error=lambda *a, **k: None, debugWarning=lambda *a, **k: None, debug=lambda *a, **k: None, info=lambda *a, **k: None))
	conta = {"n": 0}
	_modulo("scriptHandler", getLastScriptRepeatCount=lambda: conta["n"], script=lambda **k: (lambda f: f))
	catture = []

	class SB:
		def __init__(self, w, h):
			self.w, self.h = w, h

		def captureImage(self, x, y, w, h):
			catture.append((x, y, w, h, self.w, self.h))
			return b"\x10\x20\x30\x00" * (self.w * self.h)

	_modulo("screenBitmap", ScreenBitmap=SB)
	_modulo("winUser", getAncestor=lambda h, f: h, GA_ROOT=2)
	return types.SimpleNamespace(conf=conf, navigatore=navigatore, coda=coda, conta=conta, catture=catture, dialoghi=dialoghi)


# ------------------------------------------------------------ server finto
STATO = {"modelli": [], "modelli_live": [], "risposte": {}, "richieste": []}


class Finto(BaseHTTPRequestHandler):
	def log_message(self, *a):
		pass

	def _manda(self, codice, dati):
		b = json.dumps(dati).encode()
		self.send_response(codice)
		self.send_header("Content-Type", "application/json")
		self.send_header("Content-Length", str(len(b)))
		self.end_headers()
		self.wfile.write(b)

	def do_GET(self):
		if self.headers.get("x-goog-api-key") != "buona":
			return self._manda(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})
		modelli = [{"name": "models/" + n, "supportedGenerationMethods": ["generateContent"]} for n in STATO["modelli"]]
		modelli += [{"name": "models/" + n, "supportedGenerationMethods": ["bidiGenerateContent"]} for n in STATO["modelli_live"]]
		self._manda(200, {"models": modelli})

	def do_POST(self):
		corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
		modello = self.path.split("/models/")[1].split(":")[0]
		STATO["richieste"].append((modello, corpo))
		codice, dati = STATO["risposte"].get(modello, (404, {"error": {"message": "not found"}}))
		self._manda(codice, dati)


server = HTTPServer(("127.0.0.1", 0), Finto)
threading.Thread(target=server.serve_forever, daemon=True).start()


def risposta(testo):
	return 200, {"candidates": [{"content": {"parts": [{"text": "pensiero", "thought": True}, {"text": testo}]}}]}


prepara_nvda(tempfile.mkdtemp())
from killaSchermo import immagine, live, nomi, servizi  # noqa: E402

servizi.INDIRIZZO = f"http://127.0.0.1:{server.server_port}/v1beta"


class ProveImmagine(unittest.TestCase):
	def test_png_valido(self):
		# 2x2: rosso, verde / blu, bianco (in BGRA)
		bgra = bytes([0, 0, 255, 0, 0, 255, 0, 0, 255, 0, 0, 0, 255, 255, 255, 0])
		png = immagine.png_da_bgra(bgra, 2, 2)
		self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
		w, h = struct.unpack(">II", png[16:24])
		self.assertEqual((w, h), (2, 2))
		idat = png[png.index(b"IDAT") + 4 : png.index(b"IEND") - 8]
		grezzo = zlib.decompress(idat)
		self.assertEqual(grezzo, bytes([0, 255, 0, 0, 0, 255, 0, 0, 0, 0, 255, 255, 255, 255]))

	def test_misura(self):
		self.assertEqual(immagine.misura(3840, 2160), (1568, 882))
		self.assertEqual(immagine.misura(800, 600), (800, 600))
		self.assertEqual(immagine.misura(24, 24, minimo=160), (96, 96))  # al massimo 4 volte
		self.assertEqual(immagine.misura(100, 50, minimo=160), (160, 80))

	def test_dati_incompleti(self):
		with self.assertRaises(ValueError):
			immagine.png_da_bgra(b"\x00" * 10, 2, 2)


class ProveServizi(unittest.TestCase):
	def setUp(self):
		STATO["richieste"].clear()

	def test_scelta_modelli(self):
		nomi_ = ["models/gemini-3.7-flash", "models/gemini-3.6-flash", "models/gemini-3.5-flash-lite", "models/gemini-3.1-pro-preview",
			"models/gemini-3.1-flash-live-preview", "models/gemini-2.5-flash", "models/gemini-3.10-flash"]
		self.assertEqual(servizi.scegli_modelli(nomi_), ["gemini-3.10-flash", "gemini-3.7-flash", "gemini-3.5-flash-lite"])
		self.assertEqual(servizi.scegli_modelli([]), servizi.RISERVA)

	def test_elenco_e_chiave_sbagliata(self):
		STATO["modelli"] = ["gemini-3.6-flash", "gemini-3.7-flash", "gemini-3.5-flash-lite"]
		self.assertEqual(servizi.elenco_modelli("buona"), ["gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"])
		with self.assertRaises(servizi.ErroreChiave):
			servizi.elenco_modelli("cattiva")

	def test_passa_al_modello_dopo(self):
		STATO["risposte"] = {"gemini-3.7-flash": (429, {"error": {"message": "quota"}}), "gemini-3.6-flash": risposta("**Una foto** di un gatto.\n- nero")}
		t, m = servizi.chiedi("buona", ["gemini-3.7-flash", "gemini-3.6-flash"], [{"role": "user", "parts": [{"text": "ciao"}]}])
		self.assertEqual((t, m), ("Una foto di un gatto.\nnero", "gemini-3.6-flash"))
		self.assertEqual([r[0] for r in STATO["richieste"]], ["gemini-3.7-flash", "gemini-3.6-flash"])
		corpo = STATO["richieste"][1][1]
		self.assertIn("italiano", corpo["system_instruction"]["parts"][0]["text"])
		servizi.chiedi("buona", ["gemini-3.6-flash"], [], servizi.nome_lingua("ar"))
		self.assertIn("arabo", STATO["richieste"][-1][1]["system_instruction"]["parts"][0]["text"])

	def test_lingue(self):
		self.assertEqual(servizi.nome_lingua("en_GB"), "inglese")
		self.assertEqual(servizi.nome_lingua("es"), "spagnolo")
		self.assertEqual(servizi.nome_lingua("fr_FR"), "francese")
		self.assertEqual(servizi.nome_lingua("it"), "italiano")
		self.assertEqual(servizi.nome_lingua("de"), "inglese")  # lingue che non conosciamo: inglese

	def test_chiave_rifiutata_si_ferma(self):
		STATO["risposte"] = {"a": (400, {"error": {"message": "API key not valid."}}), "b": risposta("x")}
		with self.assertRaises(servizi.ErroreChiave):
			servizi.chiedi("buona", ["a", "b"], [])
		self.assertEqual(len(STATO["richieste"]), 1)

	def test_tutti_falliscono(self):
		STATO["risposte"] = {}
		with self.assertRaises(servizi.ErroreServizio):
			servizi.chiedi("buona", ["x", "y"], [])

	def test_rete_assente(self):
		vecchio = servizi.INDIRIZZO
		servizi.INDIRIZZO = "http://127.0.0.1:9/v1beta"
		try:
			with self.assertRaises(servizi.ErroreRete):
				servizi.chiedi("buona", ["x"], [])
		finally:
			servizi.INDIRIZZO = vecchio

	def test_bloccata(self):
		self.assertEqual(servizi.testo_risposta({"promptFeedback": {"blockReason": "SAFETY"}}), "Google non ha voluto descrivere questa immagine.")


class ProveNomi(unittest.TestCase):
	def test_archivio(self):
		with tempfile.TemporaryDirectory() as d:
			p = os.path.join(d, "n.json")
			a = nomi.Archivio(p)
			k = nomi.descrizione("Chrome_RenderWidgetHostHWND", "BUTTON", "", (101, 47, 24, 24))
			vicino = nomi.descrizione("Chrome_RenderWidgetHostHWND", "BUTTON", "", (99, 49, 25, 23))
			lontano = nomi.descrizione("Chrome_RenderWidgetHostHWND", "BUTTON", "", (140, 47, 24, 24))
			a.salva("spotify", k, "Riproduci")
			b = nomi.Archivio(p)
			self.assertEqual(b.nome("spotify", vicino), "Riproduci")
			self.assertIsNone(b.nome("spotify", lontano))
			a.salva("spotify", vicino, "Play")  # lo stesso elemento: si sostituisce
			self.assertEqual(a.quanti(), 1)
			a.salva("spotify", k, "")
			self.assertFalse(nomi.Archivio(p).ha_app("spotify"))
			self.assertIsNone(nomi.descrizione("c", "BUTTON", "", None))
			conid = nomi.descrizione("c", "BUTTON", "invia", (1, 2, 3, 4))
			a.salva("x", conid, "Invia")
			self.assertEqual(a.nome("x", nomi.descrizione("c", "BUTTON", "invia", (500, 2, 3, 4))), "Invia")
			self.assertIsNone(a.nome("x", nomi.descrizione("c", "BUTTON", "altro", (1, 2, 3, 4))))
			self.assertIsNone(a.nome("x", None))


class WSFinto:
	"""Fa finta di essere il collegamento Live di Google."""

	def __init__(self, risposte):
		self.mandati, self.risposte, self.chiuso = [], list(risposte), False

	def manda(self, t):
		self.mandati.append(json.loads(t))

	def ricevi(self):
		if not self.risposte:
			raise live.ErroreWebSocket("collegamento chiuso")
		return json.dumps(self.risposte.pop(0))

	def chiudi(self):
		self.chiuso = True


class ProveLive(unittest.TestCase):
	def test_impronta_e_cambio(self):
		nero = b"\x00\x00\x00\x00" * 256
		bianco = b"\xff\xff\xff\x00" * 256
		a, b = live.impronta(nero, 16, 16), live.impronta(bianco, 16, 16)
		self.assertEqual(a[:2], (16, 16))
		self.assertFalse(live.cambiata(a, a))
		self.assertTrue(live.cambiata(a, b))
		self.assertTrue(live.cambiata(None, a))
		# un pixel solo: non è una scena nuova
		poco = bytearray(a[2]); poco[0] = 255
		self.assertFalse(live.cambiata(a, (16, 16, bytes(poco))))
		self.assertTrue(live.mossa(a, (16, 16, bytes(poco))))
		# un video piccolo (un ottavo della pagina) che cambia scena: conta
		video = bytearray(a[2])
		for y in range(4):
			for x in range(8):
				video[y * 16 + x] = 200
		self.assertTrue(live.cambiata(a, (16, 16, bytes(video))))
		self.assertLess(live.differenza(a, (16, 16, bytes(video))), 0.13)

	def test_niente(self):
		self.assertTrue(live.niente("NIENTE."))
		self.assertTrue(live.niente(" niente "))
		self.assertTrue(live.niente(""))
		self.assertTrue(live.niente("Nothing"))
		self.assertFalse(live.niente("Niente di grave: entra un uomo."[:0] + "Entra un uomo con un cane."))

	def test_cornice_websocket(self):
		c = live.cornice("ciao", b"\x01\x02\x03\x04")
		self.assertEqual(c[0], 0x81)
		self.assertEqual(c[1], 0x80 | 4)
		self.assertEqual(bytes(x ^ c[2 + i % 4] for i, x in enumerate(c[6:])), b"ciao")
		lunga = live.cornice("x" * 300)
		self.assertEqual(lunga[1], 0x80 | 126)
		self.assertEqual(struct.unpack(">H", lunga[2:4])[0], 300)

	def test_sessione_testo(self):
		ws = WSFinto([
			{"setupComplete": {}},
			{"serverContent": {"modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm", "data": "AAAA"}}]}}},
			{"serverContent": {"outputTranscription": {"text": "Entra una "}}},
			{"serverContent": {"outputTranscription": {"text": "ragazza."}}},
			{"serverContent": {"turnComplete": True}},
		])
		s = live.SessioneLive("k", "gemini-live", "istr", aperta=lambda: ws).apri()
		self.assertEqual(s.chiedi(b"png", "cosa cambia?"), "Entra una ragazza.")
		setup = ws.mandati[0]["setup"]
		self.assertEqual(setup["generationConfig"]["responseModalities"], ["AUDIO"])
		self.assertIn("outputAudioTranscription", setup)
		self.assertEqual(ws.mandati[1]["realtimeInput"]["video"]["mimeType"], "image/png")
		self.assertEqual(ws.mandati[2]["realtimeInput"]["text"], "cosa cambia?")

	def test_ordine_modelli_live(self):
		nomi_ = ["gemini-3.1-flash-live-preview", "gemini-3.8-live-extended-thinking", "gemini-3.8-live"]
		STATO["modelli_live"] = nomi_
		self.assertEqual(servizi.modelli_live("buona"), ["gemini-3.8-live", "gemini-3.1-flash-live-preview", "gemini-3.8-live-extended-thinking"])
		STATO["modelli_live"] = []

	def test_sessione_solo_testo_se_la_voce_non_va(self):
		prima = WSFinto([{"error": {"message": "AUDIO non supportato"}}])
		seconda = WSFinto([
			{"setupComplete": {}},
			{"serverContent": {"modelTurn": {"parts": [{"text": "Una macchina rossa."}]}, "turnComplete": True}},
		])
		coda = [prima, seconda]
		s = live.SessioneLive("k", "m", "i", aperta=lambda: coda.pop(0)).apri()
		self.assertTrue(prima.chiuso)
		self.assertEqual(seconda.mandati[0]["setup"]["generationConfig"]["responseModalities"], ["TEXT"])
		self.assertEqual(s.chiedi(b"png", "?"), "Una macchina rossa.")

	def test_sessione_chiusa_dal_server(self):
		ws = WSFinto([{"setupComplete": {}}])
		s = live.SessioneLive("k", "m", "i", aperta=lambda: ws).apri()
		with self.assertRaises(live.ErroreLive):
			s.chiedi(b"png", "?")
		self.assertTrue(ws.chiuso)

	def test_setup_sempre_rifiutato(self):
		with self.assertRaises(live.ErroreLive):
			live.SessioneLive("k", "m", "i", aperta=lambda: WSFinto([{"error": {}}])).apri()


def svuota(coda, attesa=5):
	"""Esegue le chiamate rimandate al filo principale finché arriva qualcosa da dire."""
	fine = time.time() + attesa
	while time.time() < fine:
		while coda:
			f, a = coda.pop(0)
			if getattr(f, "__name__", "") != "beep":
				f(*a)
		time.sleep(0.05)


class ProveAddon(unittest.TestCase):
	def setUp(self):
		self.dir = tempfile.mkdtemp()
		self.n = prepara_nvda(self.dir)
		for m in [m for m in sys.modules if m == "killaSchermo"]:
			del sys.modules[m]
		import killaSchermo

		self.mod = killaSchermo
		self.mod.servizi.INDIRIZZO = servizi.INDIRIZZO
		self.p = killaSchermo.GlobalPlugin()
		DETTI.clear()
		STATO["richieste"].clear()
		STATO["modelli"] = ["gemini-3.7-flash", "gemini-3.6-flash"]

	def test_descrive_oggetto_e_domanda(self):
		STATO["risposte"] = {"gemini-3.7-flash": risposta("Un grafico a barre con le vendite.")}
		self.p.script_descrivi(None)
		svuota(self.n.coda, 2)
		self.assertEqual(DETTI, ["Descrivo l'oggetto…", "Un grafico a barre con le vendite."])
		self.assertEqual(self.n.catture[0][:4], (10, 20, 300, 200))
		parti = STATO["richieste"][0][1]["contents"][0]["parts"]
		self.assertEqual(parti[0]["inline_data"]["mime_type"], "image/png")
		self.assertIn("due, quattro frasi", parti[1]["text"])
		# domanda dopo
		STATO["risposte"] = {"gemini-3.7-flash": risposta("Le barre sono blu.")}
		self.p.script_domanda(None)
		dlg = self.n.dialoghi[-1]
		dlg.valore = "di che colore?"
		dlg.callback(5100)
		svuota(self.n.coda, 2)
		self.assertEqual(DETTI[-1], "Le barre sono blu.")
		conv = STATO["richieste"][-1][1]["contents"]
		self.assertEqual([c["role"] for c in conv], ["user", "model", "user"])
		self.p.script_vedi(None)
		self.assertEqual(DETTI[-1], ("FINESTRA", "Le barre sono blu."))

	def test_due_volte_tutto_lo_schermo(self):
		STATO["risposte"] = {"gemini-3.7-flash": risposta("Schermo.")}
		self.n.conta["n"] = 1
		self.p.script_descrivi(None)
		svuota(self.n.coda, 2)
		self.assertEqual(self.n.catture[0][:4], (0, 0, 1920, 1080))
		self.assertEqual(self.n.catture[0][4:], (1568, 882))
		self.assertIn("intera schermata", STATO["richieste"][0][1]["contents"][0]["parts"][1]["text"])

	def test_senza_chiave(self):
		self.n.conf["killaSchermo"]["chiave"] = ""
		self.p.script_descrivi(None)
		svuota(self.n.coda, 0.3)
		self.assertIn("IMPOSTAZIONI", DETTI)
		self.assertEqual(STATO["richieste"], [])

	def test_errore_passa_a_ocr(self):
		STATO["risposte"] = {}
		chiamato = []
		self.p._ocr = lambda: chiamato.append(1)
		self.p.script_descrivi(None)
		svuota(self.n.coda, 2)
		self.assertTrue(DETTI[-1].startswith("Gemini in questo momento non risponde. Leggo il testo con l'OCR"))
		self.assertEqual(chiamato, [1])

	def test_dai_un_nome(self):
		STATO["risposte"] = {"gemini-3.7-flash": risposta("«Invia».")}
		obj = Oggetto((100, 50, 24, 24))
		self.n.navigatore["o"] = obj
		self.mod._rettangolo_radice = lambda o: (0, 0)
		self.p.script_nome(None)
		svuota(self.n.coda, 2)
		self.assertEqual(self.n.catture[0][4:], (96, 96))
		dlg = self.n.dialoghi[-1]
		self.assertEqual(dlg.valore, "Invia")
		dlg.callback(5100)
		self.assertEqual(obj.name, "Invia")
		self.assertIn("Salvato. Da ora NVDA lo legge «Invia».", DETTI)
		# un nuovo oggetto nello stesso punto prende il nome da solo
		nuovo = Oggetto((101, 51, 24, 24))
		self.p.event_NVDAObject_init(nuovo)
		self.assertEqual(nuovo.name, "Invia")
		altro = Oggetto((500, 50, 24, 24))
		self.p.event_NVDAObject_init(altro)
		self.assertEqual(altro.name, "")


	def test_dal_vivo_senza_live_api_usa_le_foto(self):
		# il server finto non ha modelli Live: si passa da soli alle richieste normali
		STATO["risposte"] = {"gemini-3.7-flash": risposta("Un uomo corre sulla spiaggia.")}
		self.p.script_dal_vivo(None)
		svuota(self.n.coda, 2.5)
		self.p.script_dal_vivo(None)
		svuota(self.n.coda, 0.3)
		self.assertTrue(DETTI[0].startswith("Descrizione dal vivo accesa."))
		self.assertIn("Un uomo corre sulla spiaggia.", DETTI)
		self.assertEqual(DETTI[-1], "Descrizione dal vivo spenta.")
		self.assertEqual(DETTI.count("Un uomo corre sulla spiaggia."), 1)  # lo schermo non cambia: una sola descrizione
		corpo = STATO["richieste"][0][1]
		testo = corpo["contents"][0]["parts"][1]["text"]
		self.assertIn("video", testo)
		self.assertIn("una o al massimo due frasi", testo)
		self.assertIn("pausa", testo)  # non deve parlare del lettore
		self.assertEqual(corpo["generationConfig"]["thinkingConfig"]["thinkingLevel"], "low")
		self.assertLessEqual(max(self.n.catture[-1][4:]), 768)

	def test_dal_vivo_con_live_api(self):
		STATO["modelli_live"] = ["gemini-3.8-live"]
		self.n.conf["killaSchermo"]["live_api"] = True
		chieste = []

		class SessioneFinta:
			def __init__(self, chiave, modello, istruzioni, aperta=None):
				self.modello, self.istruzioni = modello, istruzioni
				chieste.append(("apri", modello, istruzioni))

			def apri(self):
				return self

			def chiedi(self, png, testo):
				chieste.append(("chiedi", testo))
				return "Entra un cane."

			def chiudi(self):
				chieste.append(("chiudi",))

		vera = self.mod.live.SessioneLive
		self.mod.live.SessioneLive = SessioneFinta
		try:
			self.p.script_dal_vivo(None)
			svuota(self.n.coda, 2.5)
			self.p.script_dal_vivo(None)
			svuota(self.n.coda, 0.3)
		finally:
			self.mod.live.SessioneLive = vera
			STATO["modelli_live"] = []
		self.assertIn("Entra un cane.", DETTI)
		self.assertEqual(chieste[0][1], "gemini-3.8-live")
		self.assertIn("italiano", chieste[0][2])
		self.assertEqual(chieste[-1], ("chiudi",))
		self.assertEqual([r for r in STATO["richieste"] if "generateContent" in str(r)], [])
		self.assertEqual(STATO["richieste"], [])  # nessuna richiesta normale: ha risposto la Live API

	def test_dal_vivo_dettagliata(self):
		self.n.conf["killaSchermo"]["dettaglio"] = "dettagliata"
		STATO["risposte"] = {"gemini-3.7-flash": risposta("Una donna con un cappotto rosso.")}
		self.p.script_dal_vivo(None)
		svuota(self.n.coda, 2.5)
		self.p.script_dal_vivo(None)
		svuota(self.n.coda, 0.3)
		self.assertIn("tre, cinque frasi", STATO["richieste"][0][1]["contents"][0]["parts"][1]["text"])
		self.assertIn("Una donna con un cappotto rosso.", DETTI)

	def test_veloce_senza_ragionamento_se_rifiutato(self):
		STATO["richieste"].clear()
		STATO["risposte"] = {"m": risposta("ok")}
		vecchio = Finto.do_POST

		def post(h):
			corpo = json.loads(h.rfile.read(int(h.headers["Content-Length"])))
			STATO["richieste"].append(("m", corpo))
			if "generationConfig" in corpo:
				return h._manda(400, {"error": {"message": "thinking_level is not supported"}})
			h._manda(*risposta("ok"))

		Finto.do_POST = post
		try:
			self.assertEqual(servizi.chiedi("buona", ["m"], [], veloce=True)[0], "ok")
		finally:
			Finto.do_POST = vecchio
		self.assertEqual(len(STATO["richieste"]), 2)

	def test_dal_vivo_quota_finita(self):
		STATO["risposte"] = {"gemini-3.7-flash": (429, {"error": {"message": "quota"}}), "gemini-3.6-flash": (429, {"error": {"message": "quota"}})}
		self.p.script_dal_vivo(None)
		svuota(self.n.coda, 2.5)
		self.assertTrue(DETTI[-1].startswith("Hai finito le richieste gratuite di Gemini"))
		self.assertTrue(DETTI[-1].endswith("Descrizione dal vivo spenta."))
		self.assertIsNone(self.p.live)


class ProveTraduzioni(unittest.TestCase):
	def test_tutte_le_frasi_tradotte(self):
		import ast
		import gettext

		codice = os.path.join(QUI, "..", "addon", "globalPlugins", "killaSchermo", "__init__.py")
		albero = ast.parse(open(codice, encoding="utf-8").read())
		frasi = {
			n.args[0].value
			for n in ast.walk(albero)
			if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "_" and n.args and isinstance(n.args[0], ast.Constant)
		}
		self.assertGreater(len(frasi), 40)
		cartella = os.path.join(QUI, "..", "addon", "locale")
		for lingua in ("en", "es", "fr", "ar"):
			t = gettext.translation("nvda", cartella, [lingua])
			mancano = [f for f in frasi if t.gettext(f) == f]
			self.assertEqual(mancano, [], lingua)
			for f in frasi:
				if "{" in f:
					t.gettext(f).format(n=5, modello="m", nome="x")
			self.assertTrue(os.path.exists(os.path.join(QUI, "..", "addon", "doc", lingua, "readme.html")))
			self.assertTrue(os.path.exists(os.path.join(cartella, lingua, "manifest.ini")))


if __name__ == "__main__":
	unittest.main()
