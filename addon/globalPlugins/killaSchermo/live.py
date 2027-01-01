# KILLA SCHERMO - descrizione dal vivo dei video.
# Nessun import di NVDA: si può provare anche fuori da NVDA.
#
# Due modi di parlare con Gemini:
# - SessioneLive: un solo collegamento continuo (Live API di Gemini, WebSocket). Più veloce.
# - se la Live API non funziona, l'add-on usa le richieste normali di servizi.chiedi, una per immagine.
# In tutti e due i casi si manda un'immagine solo quando lo schermo è cambiato davvero (vedi cambiata).
import base64
import json
import os
import socket
import ssl
import struct
import threading
import urllib.parse

HOST_LIVE = "generativelanguage.googleapis.com"
PERCORSO_LIVE = "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
TEMPO_LIVE = 20  # secondi per ogni risposta


# ---------------------------------------------------------------- differenza tra due immagini
def impronta(bgra, larghezza, altezza):
	"""Immagine piccolissima in scala di grigi dai byte BGRA di Windows: (larghezza, altezza, un byte per pixel)."""
	dati = bytes(bgra)
	n = larghezza * altezza
	if len(dati) < n * 4:
		raise ValueError("dati dell'immagine incompleti")
	b, g, r = dati[0 : n * 4 : 4], dati[1 : n * 4 : 4], dati[2 : n * 4 : 4]
	return larghezza, altezza, bytes((r[i] * 30 + g[i] * 59 + b[i] * 11) // 100 for i in range(n))


GRIGLIA = 8  # lo schermo si divide in 8 x 8 riquadri


def riquadri_cambiati(a, b):
	"""Quanti riquadri della griglia sono cambiati. Così anche un video piccolo in una pagina grande conta."""
	if not a or not b or a[:2] != b[:2]:
		return GRIGLIA * GRIGLIA
	w, h, pa = a
	pb = b[2]
	conta = {}
	for i, (x, y) in enumerate(zip(pa, pb)):
		if abs(x - y) > 24:
			k = ((i % w) * GRIGLIA // w, (i // w) * GRIGLIA // h)
			conta[k] = conta.get(k, 0) + 1
	per_riquadro = max(1, (w * h) // (GRIGLIA * GRIGLIA))
	return sum(1 for v in conta.values() if v >= per_riquadro * 0.3)


def differenza(a, b):
	"""Quanta parte dell'immagine è cambiata, da 0 a 1."""
	if not a or not b or a[:2] != b[:2]:
		return 1.0
	return sum(1 for x, y in zip(a[2], b[2]) if abs(x - y) > 24) / max(1, len(a[2]))


def cambiata(a, b, riquadri=2):
	"""True se la scena è cambiata abbastanza da meritare una nuova descrizione."""
	return riquadri_cambiati(a, b) >= riquadri


def mossa(a, b):
	"""True se sullo schermo si muove qualcosa, anche poco (per il controllo ogni tanto)."""
	return differenza(a, b) > 0.003


def niente(testo, parola="NIENTE"):
	"""True se Gemini dice che non è cambiato niente (o risponde vuoto)."""
	t = (testo or "").strip().strip(".!«»\"' ").upper()
	return not t or t == parola or t.startswith(parola + " ") or t in ("NOTHING", "NADA", "RIEN", "لا شيء")


# ---------------------------------------------------------------- WebSocket minimo (RFC 6455)
class ErroreWebSocket(Exception):
	pass


def cornice(testo, maschera=None):
	"""Cornice di testo mascherata, come deve mandarla un client."""
	dati = testo.encode("utf-8") if isinstance(testo, str) else testo
	maschera = maschera or os.urandom(4)
	testa = bytearray([0x81])
	n = len(dati)
	if n < 126:
		testa.append(0x80 | n)
	elif n < 65536:
		testa.append(0x80 | 126)
		testa += struct.pack(">H", n)
	else:
		testa.append(0x80 | 127)
		testa += struct.pack(">Q", n)
	testa += maschera
	return bytes(testa) + bytes(c ^ maschera[i % 4] for i, c in enumerate(dati))


class WebSocket:
	def __init__(self, sock):
		self.sock = sock
		self.resto = b""
		self.lock = threading.Lock()

	@classmethod
	def apri(cls, host, percorso, porta=443, sicuro=True, tempo=TEMPO_LIVE):
		s = socket.create_connection((host, porta), timeout=tempo)
		if sicuro:
			s = ssl.create_default_context().wrap_socket(s, server_hostname=host)
		chiave = base64.b64encode(os.urandom(16)).decode("ascii")
		richiesta = (
			f"GET {percorso} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
			f"Sec-WebSocket-Key: {chiave}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: KillaSchermo-NVDA\r\n\r\n"
		)
		s.sendall(richiesta.encode("ascii"))
		ws = cls(s)
		testa = ws._leggi_fino(b"\r\n\r\n")
		prima = testa.split(b"\r\n", 1)[0].decode("latin-1")
		if " 101 " not in prima + " ":
			s.close()
			raise ErroreWebSocket(prima)
		return ws

	def _ricevi(self, n):
		while len(self.resto) < n:
			pezzo = self.sock.recv(65536)
			if not pezzo:
				raise ErroreWebSocket("collegamento chiuso")
			self.resto += pezzo
		dati, self.resto = self.resto[:n], self.resto[n:]
		return dati

	def _leggi_fino(self, fine):
		while fine not in self.resto:
			pezzo = self.sock.recv(65536)
			if not pezzo:
				raise ErroreWebSocket("collegamento chiuso")
			self.resto += pezzo
		i = self.resto.index(fine) + len(fine)
		dati, self.resto = self.resto[:i], self.resto[i:]
		return dati

	def manda(self, testo):
		with self.lock:
			self.sock.sendall(cornice(testo))

	def _controllo(self, opcode, dati=b""):
		maschera = os.urandom(4)
		testa = bytes([0x80 | opcode, 0x80 | len(dati)]) + maschera
		with self.lock:
			self.sock.sendall(testa + bytes(c ^ maschera[i % 4] for i, c in enumerate(dati)))

	def ricevi(self):
		"""Messaggio intero (testo o binario) come stringa. Risponde da solo ai ping."""
		messaggio = b""
		while True:
			b1, b2 = self._ricevi(2)
			fin, opcode = b1 & 0x80, b1 & 0x0F
			n = b2 & 0x7F
			if n == 126:
				n = struct.unpack(">H", self._ricevi(2))[0]
			elif n == 127:
				n = struct.unpack(">Q", self._ricevi(8))[0]
			maschera = self._ricevi(4) if b2 & 0x80 else None
			dati = self._ricevi(n)
			if maschera:
				dati = bytes(c ^ maschera[i % 4] for i, c in enumerate(dati))
			if opcode == 0x8:
				motivo = dati[2:].decode("utf-8", "replace") if len(dati) > 2 else ""
				raise ErroreWebSocket("chiuso dal server: " + motivo)
			if opcode == 0x9:
				self._controllo(0xA, dati)
				continue
			if opcode == 0xA:
				continue
			messaggio += dati
			if fin:
				return messaggio.decode("utf-8", "replace")

	def chiudi(self):
		try:
			self._controllo(0x8, struct.pack(">H", 1000))
		except Exception:
			pass
		try:
			self.sock.close()
		except Exception:
			pass


# ---------------------------------------------------------------- sessione Live di Gemini
class ErroreLive(Exception):
	pass


class SessioneLive:
	"""Un collegamento continuo con un modello Live di Gemini. Si chiede la risposta a voce con la trascrizione
	(la voce non si ascolta: si legge la trascrizione con NVDA); se non va, si prova la risposta in solo testo."""

	def __init__(self, chiave, modello, istruzioni, aperta=None):
		self.chiave, self.modello, self.istruzioni = chiave, modello, istruzioni
		self.ws = None
		self._apri = aperta or self._apri_vero

	def _apri_vero(self):
		q = urllib.parse.urlencode({"key": self.chiave})
		return WebSocket.apri(HOST_LIVE, f"{PERCORSO_LIVE}?{q}")

	def _setup(self, solo_testo):
		config = {"responseModalities": ["TEXT"]} if solo_testo else {"responseModalities": ["AUDIO"]}
		setup = {
			"model": f"models/{self.modello}",
			"generationConfig": config,
			"systemInstruction": {"parts": [{"text": self.istruzioni}]},
		}
		if not solo_testo:
			setup["outputAudioTranscription"] = {}
		return {"setup": setup}

	def apri(self):
		ultimo = None
		# I modelli Live di oggi parlano solo a voce: si chiede la voce con la trascrizione.
		# Se il modello sa rispondere in testo, va bene anche così.
		for solo_testo in (False, True):
			ws = None
			try:
				ws = self._apri()
				ws.manda(json.dumps(self._setup(solo_testo)))
				risposta = json.loads(ws.ricevi())
				if "setupComplete" in risposta:
					self.ws = ws
					return self
				ultimo = json.dumps(risposta)[:200]
			except (ErroreWebSocket, OSError, ValueError) as e:
				ultimo = str(e)
			if ws:
				ws.chiudi()
		raise ErroreLive(ultimo or "setup non riuscito")

	def chiedi(self, png, testo):
		"""Manda un'immagine con la domanda e aspetta la risposta intera."""
		if not self.ws:
			raise ErroreLive("sessione chiusa")
		# l'immagine va come fotogramma video, poi la domanda chiude il turno
		fotogramma = {"realtimeInput": {"video": {"mimeType": "image/png", "data": base64.b64encode(png).decode("ascii")}}}
		# anche la domanda va nello stesso flusso in tempo reale, così arriva dopo l'immagine
		domanda = {"realtimeInput": {"text": testo}}
		try:
			self.ws.manda(json.dumps(fotogramma))
			self.ws.manda(json.dumps(domanda))
			pezzi = []
			while True:
				m = json.loads(self.ws.ricevi())
				if "goAway" in m:
					raise ErroreLive("il server chiude la sessione")
				sc = m.get("serverContent") or {}
				for p in (sc.get("modelTurn") or {}).get("parts", []):
					if p.get("text") and not p.get("thought"):
						pezzi.append(p["text"])
				tr = (sc.get("outputTranscription") or {}).get("text")
				if tr:
					pezzi.append(tr)
				if sc.get("turnComplete") or sc.get("interrupted"):
					return "".join(pezzi).strip()
		except (ErroreWebSocket, OSError, ValueError) as e:
			self.chiudi()
			raise ErroreLive(str(e)) from e

	def chiudi(self):
		if self.ws:
			self.ws.chiudi()
			self.ws = None
