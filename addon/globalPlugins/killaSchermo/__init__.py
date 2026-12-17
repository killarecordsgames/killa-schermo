# KILLA SCHERMO - add-on per NVDA di Killa Records.
# Descrive con l'intelligenza artificiale (Google Gemini) quello che NVDA non riesce a leggere:
# immagini, grafici, icone, pulsanti senza nome, finestre intere. Si possono fare domande sulla descrizione
# e dare un nome ai pulsanti senza nome, che NVDA poi leggerà da solo.
import os
import threading

import addonHandler
import api
import config
import globalPluginHandler
import globalVars
import gui
import tones
import ui
import wx
from gui import guiHelper, settingsDialogs
from logHandler import log
from scriptHandler import getLastScriptRepeatCount, script

from . import immagine, nomi, servizi

addonHandler.initTranslation()

CATEGORIA = "KILLA SCHERMO"
SEZIONE = "killaSchermo"
config.conf.spec[SEZIONE] = {
	"chiave": "string(default='')",
	"dettaglio": "option('breve', 'dettagliata', default='breve')",
	"ocr": "boolean(default=True)",
}
INDIRIZZO_CHIAVE = "https://aistudio.google.com/apikey"
INDIRIZZO_SOSTIENI = "https://www.killarecordsgames.com/sostienici"


def _impostazione(nome):
	return config.conf[SEZIONE][nome]


def _di(testo):
	wx.CallAfter(ui.message, testo)


# ---------------------------------------------------------------- cattura dello schermo
def _rettangolo(obj):
	"""Posizione dell'oggetto sullo schermo, tagliata ai bordi del desktop."""
	try:
		loc = obj.location
	except Exception:
		loc = None
	if not loc:
		return None
	x, y, w, h = loc
	dx, dy, dw, dh = api.getDesktopObject().location
	x2, y2 = min(x + w, dx + dw), min(y + h, dy + dh)
	x, y = max(x, dx), max(y, dy)
	if x2 - x < 2 or y2 - y < 2:
		return None
	return x, y, x2 - x, y2 - y


def _cattura(rett, minimo=0):
	"""PNG del rettangolo. Con la tenda dello schermo attiva usa la stessa cattura dell'OCR di NVDA."""
	x, y, w, h = rett
	lw, lh = immagine.misura(w, h, minimo)
	buf = None
	try:
		from contentRecog import RecogImageInfo, recogUi

		if getattr(recogUi, "_shouldUseWgcCapture", lambda: False)():
			info = RecogImageInfo(x, y, w, h, lw / w)
			lw, lh = info.recogWidth, info.recogHeight
			buf = recogUi._captureWithWgc(info)
	except Exception:
		log.debugWarning("KILLA SCHERMO: cattura WGC non riuscita, uso GDI", exc_info=True)
		buf = None
		lw, lh = immagine.misura(w, h, minimo)
	if buf is None:
		import screenBitmap

		buf = screenBitmap.ScreenBitmap(lw, lh).captureImage(x, y, w, h)
	return immagine.png_da_bgra(buf, lw, lh)


def _rettangolo_radice(obj):
	"""Rettangolo della finestra principale che contiene l'oggetto."""
	import ctypes
	import ctypes.wintypes
	import winUser

	hwnd = winUser.getAncestor(obj.windowHandle, winUser.GA_ROOT)
	r = ctypes.wintypes.RECT()
	if not hwnd or not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
		return None
	return r.left, r.top


def _chiave_di(obj):
	try:
		ident = getattr(obj, "UIAAutomationId", "") or ""
		if not ident:
			attr = getattr(obj, "IA2Attributes", None) or {}
			ident = attr.get("id", "") if hasattr(attr, "get") else ""
		pos = None
		if not ident:
			loc, radice = obj.location, _rettangolo_radice(obj)
			if loc and radice:
				pos = (loc[0] - radice[0], loc[1] - radice[1], loc[2], loc[3])
		ruolo = getattr(obj.role, "name", str(obj.role))
		return nomi.descrizione(obj.windowClassName, ruolo, ident, pos)
	except Exception:
		return None


# ---------------------------------------------------------------- impostazioni
class PannelloSchermo(settingsDialogs.SettingsPanel):
	title = CATEGORIA

	def makeSettings(self, sizer):
		h = guiHelper.BoxSizerHelper(self, sizer=sizer)
		h.addItem(
			wx.StaticText(
				self,
				label=(
					"KILLA SCHERMO usa Google Gemini per descrivere lo schermo. Serve una chiave gratuita: "
					"premi «Crea una chiave», accedi con il tuo account Google, crea la chiave, copiala e incollala qui."
				),
			)
		)
		self.chiave = h.addLabeledControl("Chiave di Google Gemini:", wx.TextCtrl)
		self.chiave.SetValue(_impostazione("chiave"))
		pulsanti = guiHelper.ButtonHelper(wx.HORIZONTAL)
		crea = pulsanti.addButton(self, label="&Crea una chiave (apre il sito di Google)")
		crea.Bind(wx.EVT_BUTTON, lambda e: os.startfile(INDIRIZZO_CHIAVE))
		prova = pulsanti.addButton(self, label="&Prova la chiave")
		prova.Bind(wx.EVT_BUTTON, self._prova)
		h.addItem(pulsanti)
		self.dettaglio = h.addLabeledControl(
			"Descrizioni:", wx.Choice, choices=["Brevi (2-4 frasi)", "Dettagliate (fino a 12 frasi)"]
		)
		self.dettaglio.SetSelection(0 if _impostazione("dettaglio") == "breve" else 1)
		self.ocr = h.addItem(wx.CheckBox(self, label="Se Gemini non risponde, leggi il testo con l'&OCR di Windows"))
		self.ocr.SetValue(_impostazione("ocr"))
		sostieni = h.addItem(wx.Button(self, label="&Sostieni KILLA SCHERMO con una donazione (apre il sito di Killa Records)"))
		sostieni.Bind(wx.EVT_BUTTON, lambda e: os.startfile(INDIRIZZO_SOSTIENI))
		h.addItem(
			wx.StaticText(
				self,
				label=(
					"Attenzione: le immagini che chiedi di descrivere vengono mandate a Google. "
					"Non usarlo su documenti privati come conti in banca o documenti medici."
				),
			)
		)

	def _prova(self, evt):
		chiave = self.chiave.GetValue().strip()
		if not chiave:
			ui.message("Prima incolla la chiave.")
			return
		ui.message("Provo la chiave…")

		def lavora():
			try:
				modelli = servizi.elenco_modelli(chiave)
				_di(f"La chiave funziona. Modello: {modelli[0].replace('-', ' ')}.")
			except servizi.ErroreChiave:
				_di("Google non accetta questa chiave. Controlla di averla copiata tutta.")
			except servizi.ErroreRete:
				_di("Non riesco a raggiungere Google. Controlla la connessione a Internet.")

		threading.Thread(target=lavora, daemon=True).start()

	def onSave(self):
		config.conf[SEZIONE]["chiave"] = self.chiave.GetValue().strip()
		config.conf[SEZIONE]["dettaglio"] = "breve" if self.dettaglio.GetSelection() == 0 else "dettagliata"
		config.conf[SEZIONE]["ocr"] = self.ocr.GetValue()


# ---------------------------------------------------------------- l'add-on
class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def __init__(self):
		super().__init__()
		if globalVars.appArgs.secure:
			return
		settingsDialogs.NVDASettingsDialog.categoryClasses.append(PannelloSchermo)
		self.archivio = nomi.Archivio(os.path.join(globalVars.appArgs.configPath, "killaSchermo-nomi.json"))
		self.modelli = None
		self.chiave_modelli = None
		self.conversazione = []  # immagine e domande dell'ultima descrizione
		self.ultima = ""
		self.giro = 0  # ogni nuova richiesta annulla le risposte di quelle vecchie
		self.occupato = False

	def terminate(self):
		try:
			settingsDialogs.NVDASettingsDialog.categoryClasses.remove(PannelloSchermo)
		except ValueError:
			pass
		self.giro += 1

	# I pulsanti a cui l'utente ha dato un nome: NVDA li legge con quel nome.
	def event_NVDAObject_init(self, obj):
		try:
			app = obj.appModule.appName
		except Exception:
			return
		if not getattr(self, "archivio", None) or not self.archivio.ha_app(app):
			return
		nome = self.archivio.nome(app, _chiave_di(obj))
		if nome:
			obj.name = nome

	# ------------------------------------------------ dialogo con Gemini
	def _modelli(self, chiave):
		if not self.modelli or self.chiave_modelli != chiave:
			self.modelli = servizi.elenco_modelli(chiave)
			self.chiave_modelli = chiave
		return self.modelli

	def _manca_chiave(self):
		ui.message("Manca la chiave di Google Gemini. Ti apro le impostazioni di KILLA SCHERMO.")
		wx.CallAfter(gui.mainFrame.popupSettingsDialog, settingsDialogs.NVDASettingsDialog, PannelloSchermo)

	def _avvia(self, conversazione, alla_fine, ocr_se_errore=True):
		"""Manda la richiesta in un altro filo, con un bip leggero ogni secondo e mezzo mentre aspetta."""
		self.giro += 1
		giro = self.giro
		chiave = _impostazione("chiave")
		self.occupato = True
		fatto = threading.Event()

		def bip():
			while not fatto.wait(1.5):
				if giro != self.giro:
					return
				wx.CallAfter(tones.beep, 330, 40)

		def lavora():
			errore = None
			testo = ""
			try:
				testo, _ = servizi.chiedi(chiave, self._modelli(chiave), conversazione)
			except servizi.ErroreChiave:
				errore = "Google non accetta la chiave. Controllala nelle impostazioni di NVDA, categoria KILLA SCHERMO."
			except servizi.ErroreRete:
				errore = "Non riesco a raggiungere Google. Controlla la connessione a Internet."
			except Exception:
				log.error("KILLA SCHERMO: richiesta non riuscita", exc_info=True)
				errore = "Gemini in questo momento non risponde."
				self.modelli = None  # la prossima volta si rilegge l'elenco dei modelli
			finally:
				fatto.set()
			if giro != self.giro:
				return
			self.occupato = False
			if errore:
				usa_ocr = ocr_se_errore and _impostazione("ocr") and "chiave" not in errore
				wx.CallAfter(self._errore, errore, usa_ocr)
			else:
				wx.CallAfter(alla_fine, testo)

		threading.Thread(target=bip, daemon=True).start()
		threading.Thread(target=lavora, daemon=True).start()

	def _errore(self, testo, usa_ocr):
		if usa_ocr:
			ui.message(testo + " Leggo il testo con l'OCR di Windows.")
			self._ocr()
		else:
			ui.message(testo)

	def _ocr(self):
		try:
			from contentRecog import recogUi, uwpOcr

			recogUi.recognizeNavigatorObject(uwpOcr.UwpOcr())
		except Exception:
			log.error("KILLA SCHERMO: OCR non riuscito", exc_info=True)
			ui.message("Anche l'OCR di Windows non è disponibile.")

	def _risposta(self, testo):
		self.ultima = testo
		self.conversazione.append({"role": "model", "parts": [{"text": testo}]})
		ui.message(testo)

	def _descrivi(self, rett, richiesta, cosa):
		if not _impostazione("chiave"):
			self._manca_chiave()
			return
		try:
			png = _cattura(rett)
		except Exception:
			log.error("KILLA SCHERMO: cattura non riuscita", exc_info=True)
			ui.message("Non riesco a catturare lo schermo.")
			return
		self.conversazione = [{"role": "user", "parts": [servizi.parte_immagine(png), {"text": richiesta}]}]
		ui.message(f"Descrivo {cosa}…")
		self._avvia(list(self.conversazione), self._risposta)

	# ------------------------------------------------ comandi
	@script(
		description=(
			"Descrive con l'intelligenza artificiale l'oggetto dove si trova NVDA. "
			"Premuto due volte, descrive tutto lo schermo"
		),
		category=CATEGORIA,
		gesture="kb:NVDA+alt+d",
	)
	def script_descrivi(self, gesture):
		if getLastScriptRepeatCount() >= 1:
			rett = _rettangolo(api.getDesktopObject())
			self._descrivi(rett, servizi.RICHIESTE["schermo"], "tutto lo schermo")
			return
		obj = api.getNavigatorObject()
		rett = _rettangolo(obj)
		if not rett:
			rett = _rettangolo(api.getForegroundObject())
			if not rett:
				ui.message("Questo oggetto non è visibile sullo schermo.")
				return
			cosa = "la finestra"
		else:
			cosa = "l'oggetto"
		self._descrivi(rett, servizi.RICHIESTE[_impostazione("dettaglio")], cosa)

	@script(
		description="Descrive con l'intelligenza artificiale la finestra in primo piano",
		category=CATEGORIA,
		gesture="kb:NVDA+alt+f",
	)
	def script_finestra(self, gesture):
		rett = _rettangolo(api.getForegroundObject())
		if not rett:
			ui.message("Non trovo la finestra in primo piano.")
			return
		self._descrivi(rett, servizi.RICHIESTE["schermo"], "la finestra")

	@script(
		description="Fa una domanda sull'ultima cosa descritta",
		category=CATEGORIA,
		gesture="kb:NVDA+alt+q",
	)
	def script_domanda(self, gesture):
		if not self.conversazione:
			ui.message("Prima fai descrivere qualcosa con NVDA più alt più D.")
			return
		dlg = wx.TextEntryDialog(gui.mainFrame, "Che cosa vuoi sapere su quello che ho descritto?", "KILLA SCHERMO - Domanda")

		def fatto(risultato):
			domanda = dlg.GetValue().strip()
			if risultato != wx.ID_OK or not domanda:
				return
			self.conversazione.append({"role": "user", "parts": [{"text": domanda}]})
			ui.message("Ci penso…")
			self._avvia(list(self.conversazione), self._risposta, ocr_se_errore=False)

		gui.runScriptModalDialog(dlg, fatto)

	@script(
		description="Mostra l'ultima descrizione in una finestra, per leggerla con calma o copiarla",
		category=CATEGORIA,
		gesture="kb:NVDA+alt+v",
	)
	def script_vedi(self, gesture):
		if not self.ultima:
			ui.message("Non ho ancora descritto niente.")
			return
		ui.browseableMessage(self.ultima, "KILLA SCHERMO", closeButton=True, copyButton=True)

	@script(
		description=(
			"Dà un nome al pulsante o all'icona dove si trova NVDA. "
			"Da quel momento NVDA lo legge con quel nome. Lasciando il nome vuoto si cancella"
		),
		category=CATEGORIA,
		gesture="kb:NVDA+alt+n",
	)
	def script_nome(self, gesture):
		obj = api.getNavigatorObject()
		chiave = _chiave_di(obj)
		app = obj.appModule.appName
		if not chiave:
			ui.message("Questo elemento non si può riconoscere la volta dopo: non posso dargli un nome.")
			return
		attuale = self.archivio.nome(app, chiave) or ""
		rett = _rettangolo(obj)
		if attuale or not rett or not _impostazione("chiave"):
			self._chiedi_nome(obj, app, chiave, attuale)
			return
		try:
			png = _cattura(rett, minimo=160)
		except Exception:
			self._chiedi_nome(obj, app, chiave, "")
			return
		ruolo = getattr(obj.role, "displayString", "elemento")
		richiesta = servizi.RICHIESTE["nome"].format(ruolo=ruolo)
		ui.message("Guardo l'elemento…")
		self._avvia(
			[{"role": "user", "parts": [servizi.parte_immagine(png), {"text": richiesta}]}],
			lambda testo: self._chiedi_nome(obj, app, chiave, testo.strip(" .\n\"«»")[:60]),
			ocr_se_errore=False,
		)

	def _chiedi_nome(self, obj, app, chiave, proposta):
		testo = "Nome per questo elemento (lascia vuoto per cancellare il nome):"
		if proposta:
			testo = f"Ti propongo «{proposta}». Correggilo se vuoi e premi Invio. " + testo
		dlg = wx.TextEntryDialog(gui.mainFrame, testo, "KILLA SCHERMO - Dai un nome", proposta)

		def fatto(risultato):
			if risultato != wx.ID_OK:
				return
			nome = dlg.GetValue().strip()
			try:
				self.archivio.salva(app, chiave, nome)
			except OSError:
				ui.message("Non riesco a salvare il nome.")
				return
			if nome:
				try:
					obj.name = nome
				except Exception:
					pass
				wx.CallLater(300, ui.message, f"Salvato. Da ora NVDA lo legge «{nome}».")
			else:
				wx.CallLater(300, ui.message, "Nome cancellato.")

		gui.runScriptModalDialog(dlg, fatto)
