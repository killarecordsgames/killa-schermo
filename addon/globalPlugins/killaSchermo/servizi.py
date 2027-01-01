# KILLA SCHERMO - dialogo con Gemini. Nessun import di NVDA: si può provare anche fuori da NVDA.
import base64
import json
import re
import socket
import urllib.error
import urllib.request

INDIRIZZO = "https://generativelanguage.googleapis.com/v1beta"
TEMPO = 40  # secondi
# Se l'elenco dei modelli non si può leggere, si provano questi, in ordine.
RISERVA = ["gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]

ISTRUZIONI = (
	"Sei l'assistente di una persona non vedente che usa il lettore di schermo NVDA. "
	"Rispondi sempre in {lingua}, con frasi brevi e semplici, adatte a essere lette da una voce sintetica. "
	"Non usare elenchi puntati, asterischi, cancelletti, tabelle né altra formattazione. "
	"Non inventare niente che non si vede; se qualcosa non è chiaro, dillo. "
	"Non dire mai chi è una persona reale a partire dal suo viso: descrivi solo quello che si vede."
)

# Descrizione dal vivo: si descrive solo quello che cambia.
NIENTE = "NIENTE"
LUNGHEZZA_LIVE = {
	"breve": "in una o al massimo due frasi brevi",
	"dettagliata": "in tre, cinque frasi, con i dettagli importanti: persone, vestiti, espressioni, azioni, luogo, colori e scritte",
}
SOLO_CONTENUTO = (
	" Descrivi solo il contenuto del video. Non parlare mai del lettore video: non dire se è in pausa o in riproduzione, "
	"e non descrivere pulsanti, barra di avanzamento, tempo o sottotitoli automatici del sito."
)
RICHIESTA_LIVE_PRIMA = (
	"Sto guardando un video o un'animazione sullo schermo. Descrivi {lunghezza} che cosa si vede adesso: "
	"chi c'è, dove si trova, che cosa succede, e il testo importante sullo schermo." + SOLO_CONTENUTO
)
RICHIESTA_LIVE = (
	"Questa è l'immagine di adesso dello stesso video. Finora hai detto: «{prima}». "
	"Di' {lunghezza} che cosa si vede o succede adesso, "
	"senza ripetere con le stesse parole quello che hai già detto." + SOLO_CONTENUTO + " "
	"Rispondi solo " + NIENTE + " se l'immagine mostra esattamente la stessa cosa che hai appena descritto."
)
ISTRUZIONI_LIVE = (
	"Sei l'audiodescrittore di una persona non vedente che usa il lettore di schermo NVDA e sta guardando un video. "
	"Ricevi immagini dello schermo una dopo l'altra. Rispondi sempre in {lingua}, con frasi brevi, "
	"senza formattazione. Descrivi solo le cose nuove; se non è cambiato niente di importante rispondi solo: " + NIENTE + ". "
	"Non inventare e non dire mai chi è una persona reale a partire dal suo viso."
)

RICHIESTE = {
	"breve": (
		"Descrivi questa parte dello schermo. Comincia dicendo che cos'è (per esempio una foto, un grafico, "
		"un pulsante, un'icona, un messaggio di errore). Poi di' le cose importanti in due, quattro frasi. "
		"Se c'è testo importante, riportalo parola per parola."
	),
	"dettagliata": (
		"Descrivi in modo completo questa parte dello schermo. Comincia dicendo che cos'è, poi descrivi "
		"tutto quello che c'è, dall'alto in basso e da sinistra a destra, dicendo dove si trova ogni cosa "
		"(in alto, al centro, in basso a destra). Riporta tutto il testo che si legge. Al massimo dodici frasi."
	),
	"schermo": (
		"Questa è l'intera schermata del computer. Di' prima quale programma o sito è aperto e che cosa sta "
		"mostrando. Poi descrivi le parti principali dall'alto in basso, dicendo dove si trovano. "
		"Se c'è una finestra di avviso o un messaggio di errore in primo piano, dillo per primo."
	),
	"nome": (
		"Questa immagine mostra un elemento di un programma (ruolo: {ruolo}) che il lettore di schermo legge "
		"senza nome. Rispondi solo con il nome da dargli: al massimo quattro parole in {lingua} che dicono "
		"che cosa fa, per esempio «Invia», «Impostazioni», «Aggiungi ai preferiti». Niente altro."
	),
}


BLOCCATA = "Google non ha voluto descrivere questa immagine."

# Lingua delle risposte: quella di NVDA (codice come "it", "en_GB", "ar").
LINGUE = {"it": "italiano", "en": "inglese", "es": "spagnolo", "fr": "francese", "ar": "arabo"}


def nome_lingua(codice):
	return LINGUE.get((codice or "it").split("_")[0].lower(), "inglese")


def istruzioni(lingua="italiano"):
	return ISTRUZIONI.format(lingua=lingua)


class ErroreChiave(Exception):
	"""La chiave manca o Google la rifiuta: inutile provare altri modelli."""


class ErroreRete(Exception):
	"""Internet non raggiungibile."""


class ErroreServizio(Exception):
	"""Tutti i modelli hanno risposto con un errore."""


def _chiama(metodo, percorso, chiave, corpo=None, tempo=TEMPO):
	dati = json.dumps(corpo).encode("utf-8") if corpo is not None else None
	req = urllib.request.Request(
		INDIRIZZO + percorso,
		data=dati,
		method=metodo,
		headers={"x-goog-api-key": chiave, "Content-Type": "application/json", "User-Agent": "KillaSchermo-NVDA"},
	)
	with urllib.request.urlopen(req, timeout=tempo) as r:
		return json.loads(r.read().decode("utf-8"))


def _versione(nome):
	m = re.fullmatch(r"gemini-(\d+(?:\.\d+)*)-flash(-lite)?", nome)
	if not m:
		return None
	return tuple(int(x) for x in m.group(1).split(".")), bool(m.group(2))


def scegli_modelli(nomi):
	"""Dall'elenco di Google: i due Flash stabili più nuovi, poi il Flash-Lite più nuovo (veloce, di riserva)."""
	flash, lite = [], []
	for n in nomi:
		n = n.split("/")[-1]
		v = _versione(n)
		if v:
			(lite if v[1] else flash).append((v[0], n))
	flash.sort(reverse=True)
	lite.sort(reverse=True)
	scelti = [n for _, n in flash[:2]] + [n for _, n in lite[:1]]
	return scelti or list(RISERVA)


def modelli_live(chiave):
	"""Modelli che funzionano con la Live API (collegamento continuo), dal più nuovo. Lista vuota se non ce ne sono."""
	try:
		r = _chiama("GET", "/models?pageSize=1000", chiave, tempo=15)
	except Exception:
		return []
	nomi = []
	for m in r.get("models", []):
		if "bidiGenerateContent" in m.get("supportedGenerationMethods", []):
			nomi.append(m.get("name", "").split("/")[-1])

	def ordine(n):
		v = re.search(r"gemini-(\d+(?:\.\d+)*)", n)
		num = tuple(int(x) for x in v.group(1).split(".")) if v else (0,)
		# prima i modelli senza ragionamento lungo (rispondono prima), poi i più nuovi, poi quelli non di prova
		return ("thinking" not in n, num, "preview" not in n)

	return sorted([n for n in nomi if n], key=ordine, reverse=True)


def elenco_modelli(chiave):
	try:
		r = _chiama("GET", "/models?pageSize=1000", chiave, tempo=15)
	except urllib.error.HTTPError as e:
		if e.code in (400, 401, 403):
			raise ErroreChiave(_motivo(e)) from e
		return list(RISERVA)
	except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
		raise ErroreRete(str(e)) from e
	nomi = [
		m.get("name", "")
		for m in r.get("models", [])
		if "generateContent" in m.get("supportedGenerationMethods", ["generateContent"])
	]
	return scegli_modelli(nomi)


def _motivo(e):
	try:
		return json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "") or str(e)
	except Exception:
		return str(e)


def parte_immagine(png):
	return {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png).decode("ascii")}}


def pulisci(testo):
	"""Toglie la formattazione che la voce leggerebbe ad alta voce."""
	testo = re.sub(r"\*\*|__|`+", "", testo)
	testo = re.sub(r"(?m)^\s*#+\s*", "", testo)
	testo = re.sub(r"(?m)^\s*[-*•]\s+", "", testo)
	testo = re.sub(r"\n{3,}", "\n\n", testo)
	return testo.strip()


def testo_risposta(r):
	for c in r.get("candidates", []):
		parti = [p.get("text", "") for p in c.get("content", {}).get("parts", []) if not p.get("thought")]
		t = "".join(parti).strip()
		if t:
			return pulisci(t)
	motivo = (r.get("promptFeedback") or {}).get("blockReason")
	if motivo:
		return BLOCCATA
	return ""


def chiedi(chiave, modelli, conversazione, lingua="italiano", veloce=False):
	"""Manda la conversazione (lista di turni Gemini) provando i modelli in ordine. Restituisce (testo, modello)."""
	if not chiave:
		raise ErroreChiave("manca la chiave")
	corpo = {"system_instruction": {"parts": [{"text": istruzioni(lingua)}]}, "contents": conversazione}
	ultimo = None
	for modello in modelli:
		try:
			if veloce:  # per la descrizione dal vivo: ragionamento al minimo, risposta più rapida
				veloce_corpo = dict(corpo, generationConfig={"thinkingConfig": {"thinkingLevel": "low"}})
				try:
					r = _chiama("POST", f"/models/{modello}:generateContent", chiave, veloce_corpo, tempo=20)
				except urllib.error.HTTPError as e:
					if e.code != 400 or "API key" in _motivo(e):
						raise
					r = _chiama("POST", f"/models/{modello}:generateContent", chiave, corpo, tempo=20)
			else:
				r = _chiama("POST", f"/models/{modello}:generateContent", chiave, corpo)
		except urllib.error.HTTPError as e:
			motivo = _motivo(e)
			if e.code in (401, 403) or (e.code == 400 and "API key" in motivo):
				raise ErroreChiave(motivo) from e
			ultimo = f"{modello}: {e.code} {motivo}"
			continue  # modello sparito (404), quota finita (429), guasto (5xx): si prova il prossimo
		except (urllib.error.URLError, OSError) as e:
			if isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError)) or isinstance(e, (socket.timeout, TimeoutError)):
				ultimo = f"{modello}: tempo scaduto"
				continue
			raise ErroreRete(str(e)) from e
		t = testo_risposta(r)
		if t:
			return t, modello
		ultimo = f"{modello}: risposta vuota"
	raise ErroreServizio(ultimo or "nessun modello disponibile")
