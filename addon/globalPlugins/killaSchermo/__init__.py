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

from . import immagine, live, nomi, servizi

addonHandler.initTranslation()
if "_" not in globals():  # fuori da NVDA (prove)

	def _(testo):
		return testo


CATEGORIA = "KILLA SCHERMO"
SEZIONE = "killaSchermo"
config.conf.spec[SEZIONE] = {
	"chiave": "string(default='')",
	"dettaglio": "option('breve', 'dettagliata', default='breve')",
	"ocr": "boolean(default=True)",
	"live_intervallo": "integer(default=5, min=2, max=30)",
	"live_api": "boolean(default=False)",
}
INDIRIZZO_CHIAVE = "https://aistudio.google.com/apikey"
INDIRIZZO_SOSTIENI = "https://www.killarecordsgames.com/sostienici"


def _impostazione(nome):
	return config.conf[SEZIONE][nome]


def _di(testo):
	wx.CallAfter(ui.message, testo)


def _lingua():
	"""Lingua in cui Gemini deve rispondere: quella di NVDA."""
	try:
		import languageHandler

		return servizi.nome_lingua(languageHandler.getLanguage())
	except Exception:
		return "italiano"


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


def _cattura(rett, minimo=0, massimo=immagine.LATO_MASSIMO):
	"""PNG del rettangolo. Con la tenda dello schermo attiva usa la stessa cattura dell'OCR di NVDA."""
	x, y, w, h = rett
	lw, lh = immagine.misura(w, h, minimo, massimo)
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
		lw, lh = immagine.misura(w, h, minimo, massimo)
	if buf is None:
		import screenBitmap

		buf = screenBitmap.ScreenBitmap(lw, lh).captureImage(x, y, w, h)
	return immagine.png_da_bgra(buf, lw, lh)


LATO_IMPRONTA = 48  # l'immagine piccolissima per capire se lo schermo è cambiato
CONTROLLO_LIVE = 20  # secondi dopo cui si guarda di nuovo anche se la scena cambia poco
LATO_LIVE = 768  # immagini più leggere per la descrizione dal vivo: meno attesa e meno quota


def _impronta(rett):
	"""Impronta in scala di grigi di un rettangolo dello schermo, per confrontarla con la precedente."""
	import screenBitmap

	x, y, w, h = rett
	lw, lh = immagine.misura(w, h, massimo=LATO_IMPRONTA)
	return live.impronta(screenBitmap.ScreenBitmap(lw, lh).captureImage(x, y, w, h), lw, lh)


def _rettangolo_finestra(hwnd, riserva, desktop):
	"""Rettangolo della finestra letto direttamente da Windows (sicuro anche fuori dal filo principale),
	tagliato ai bordi del desktop. None se la finestra è stata chiusa; la riserva se è ridotta a icona."""
	try:
		import ctypes
		import ctypes.wintypes

		user32 = ctypes.windll.user32
	except Exception:
		return riserva  # fuori da Windows (prove)
	if not user32.IsWindow(hwnd):
		return None
	r = ctypes.wintypes.RECT()
	if not user32.GetWindowRect(hwnd, ctypes.byref(r)) or not desktop:
		return riserva
	dx, dy, dw, dh = desktop
	x, y = max(r.left, dx), max(r.top, dy)
	x2, y2 = min(r.right, dx + dw), min(r.bottom, dy + dh)
	if x2 - x < 2 or y2 - y < 2:
		return riserva
	return x, y, x2 - x, y2 - y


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


# ---------------------------------------------------------------- messaggi
def MSG_RETE():
	return _("Non riesco a raggiungere Google. Controlla la connessione a Internet.")


def MSG_CHIAVE():
	return _("Google non accetta la chiave. Controllala nelle impostazioni di NVDA, categoria KILLA SCHERMO.")


def MSG_QUOTA():
	return _(
		"Hai finito le richieste gratuite di Gemini per adesso. Riprova tra qualche minuto, "
		"oppure domani se è finita la quota del giorno."
	)


def _traduci_risposta(testo):
	return _("Google non ha voluto descrivere questa immagine.") if testo == servizi.BLOCCATA else testo


# ---------------------------------------------------------------- impostazioni
class PannelloSchermo(settingsDialogs.SettingsPanel):
	title = CATEGORIA

	def makeSettings(self, sizer):
		h = guiHelper.BoxSizerHelper(self, sizer=sizer)
		h.addItem(
			wx.StaticText(
				self,
				label=_(
					"KILLA SCHERMO usa Google Gemini per descrivere lo schermo. Serve una chiave gratuita: "
					"premi «Crea una chiave», accedi con il tuo account Google, crea la chiave, copiala e incollala qui."
				),
			)
		)
		self.chiave = h.addLabeledControl(_("Chiave di Google Gemini:"), wx.TextCtrl)
		self.chiave.SetValue(_impostazione("chiave"))
		pulsanti = guiHelper.ButtonHelper(wx.HORIZONTAL)
		crea = pulsanti.addButton(self, label=_("&Crea una chiave (apre il sito di Google)"))
		crea.Bind(wx.EVT_BUTTON, lambda e: os.startfile(INDIRIZZO_CHIAVE))
		prova = pulsanti.addButton(self, label=_("&Prova la chiave"))
		prova.Bind(wx.EVT_BUTTON, self._prova)
		h.addItem(pulsanti)
		self.dettaglio = h.addLabeledControl(
			_("Descrizioni:"), wx.Choice, choices=[_("Brevi (2-4 frasi)"), _("Dettagliate (fino a 12 frasi)")]
		)
		self.dettaglio.SetSelection(0 if _impostazione("dettaglio") == "breve" else 1)
		self.ocr = h.addItem(wx.CheckBox(self, label=_("Se Gemini non risponde, leggi il testo con l'&OCR di Windows")))
		self.ocr.SetValue(_impostazione("ocr"))
		self.scelte_live = [2, 3, 5, 10, 15]
		self.intervallo = h.addLabeledControl(
			_("Descrizione dal vivo: descrivi al massimo ogni"),
			wx.Choice,
			choices=[_("{n} secondi").format(n=n) for n in self.scelte_live],
		)
		attuale = _impostazione("live_intervallo")
		self.intervallo.SetSelection(min(range(len(self.scelte_live)), key=lambda i: abs(self.scelte_live[i] - attuale)))
		self.live_api = h.addItem(
			wx.CheckBox(self, label=_("Descrizione dal vivo: prova il collegamento &veloce di Gemini (Live API, sperimentale)"))
		)
		self.live_api.SetValue(_impostazione("live_api"))
		sostieni = h.addItem(wx.Button(self, label=_("&Sostieni KILLA SCHERMO con una donazione (apre il sito di Killa Records)")))
		sostieni.Bind(wx.EVT_BUTTON, lambda e: os.startfile(INDIRIZZO_SOSTIENI))
		h.addItem(
			wx.StaticText(
				self,
				label=_(
					"Attenzione: le immagini che chiedi di descrivere vengono mandate a Google. "
					"Non usarlo su documenti privati come conti in banca o documenti medici."
				),
			)
		)

	def _prova(self, evt):
		chiave = self.chiave.GetValue().strip()
		if not chiave:
			ui.message(_("Prima incolla la chiave."))
			return
		ui.message(_("Provo la chiave…"))

		def lavora():
			try:
				modelli = servizi.elenco_modelli(chiave)
				_di(_("La chiave funziona. Modello: {modello}.").format(modello=modelli[0].replace("-", " ")))
			except servizi.ErroreChiave:
				_di(_("Google non accetta questa chiave. Controlla di averla copiata tutta."))
			except servizi.ErroreRete:
				_di(MSG_RETE())

		threading.Thread(target=lavora, daemon=True).start()

	def onSave(self):
		config.conf[SEZIONE]["chiave"] = self.chiave.GetValue().strip()
		config.conf[SEZIONE]["dettaglio"] = "breve" if self.dettaglio.GetSelection() == 0 else "dettagliata"
		config.conf[SEZIONE]["ocr"] = self.ocr.GetValue()
		config.conf[SEZIONE]["live_intervallo"] = self.scelte_live[self.intervallo.GetSelection()]
		config.conf[SEZIONE]["live_api"] = self.live_api.GetValue()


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
		self.live = None  # descrizione dal vivo in corso

	def terminate(self):
		self._ferma_live(annuncia=False)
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

	def _modelli_veloci(self, chiave):
		"""Per la descrizione dal vivo: prima il modello Lite, che risponde più in fretta, poi gli altri."""
		modelli = self._modelli(chiave)
		return sorted(modelli, key=lambda m: "lite" not in m)

	def _manca_chiave(self):
		ui.message(_("Manca la chiave di Google Gemini. Ti apro le impostazioni di KILLA SCHERMO."))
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
			chiave_sbagliata = False
			testo = ""
			try:
				testo, _modello = servizi.chiedi(chiave, self._modelli(chiave), conversazione, _lingua())
				testo = _traduci_risposta(testo)
			except servizi.ErroreChiave:
				errore = MSG_CHIAVE()
				chiave_sbagliata = True
			except servizi.ErroreRete:
				errore = MSG_RETE()
			except Exception:
				log.error("KILLA SCHERMO: richiesta non riuscita", exc_info=True)
				errore = _("Gemini in questo momento non risponde.")
				self.modelli = None  # la prossima volta si rilegge l'elenco dei modelli
			finally:
				fatto.set()
			if giro != self.giro:
				return
			self.occupato = False
			if errore:
				usa_ocr = ocr_se_errore and _impostazione("ocr") and not chiave_sbagliata
				wx.CallAfter(self._errore, errore, usa_ocr)
			else:
				wx.CallAfter(alla_fine, testo)

		threading.Thread(target=bip, daemon=True).start()
		threading.Thread(target=lavora, daemon=True).start()

	def _errore(self, testo, usa_ocr):
		if usa_ocr:
			ui.message(testo + " " + _("Leggo il testo con l'OCR di Windows."))
			self._ocr()
		else:
			ui.message(testo)

	def _ocr(self):
		try:
			from contentRecog import recogUi, uwpOcr

			recogUi.recognizeNavigatorObject(uwpOcr.UwpOcr())
		except Exception:
			log.error("KILLA SCHERMO: OCR non riuscito", exc_info=True)
			ui.message(_("Anche l'OCR di Windows non è disponibile."))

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
			ui.message(_("Non riesco a catturare lo schermo."))
			return
		self.conversazione = [{"role": "user", "parts": [servizi.parte_immagine(png), {"text": richiesta}]}]
		ui.message(cosa)
		self._avvia(list(self.conversazione), self._risposta)

	# ------------------------------------------------ descrizione dal vivo
	@script(
		description=_(
			"Accende o spegne la descrizione dal vivo: mentre guardi un video, "
			"descrive da sola quello che cambia sullo schermo"
		),
		category=CATEGORIA,
		gesture="kb:NVDA+alt+,",
	)
	def script_dal_vivo(self, gesture):
		if self.live:
			self._ferma_live()
			return
		if not _impostazione("chiave"):
			self._manca_chiave()
			return
		if not _rettangolo(api.getForegroundObject()):
			ui.message(_("Non trovo la finestra in primo piano."))
			return
		self.giro += 1  # le descrizioni normali in attesa non parlano sopra
		import winUser

		fg = api.getForegroundObject()
		stato = {
			"desktop": _rettangolo(api.getDesktopObject()),
			"ferma": threading.Event(),
			"hwnd": winUser.getAncestor(fg.windowHandle, winUser.GA_ROOT) or fg.windowHandle,
			"rett": _rettangolo(fg),
		}
		self.live = stato
		ui.message(_("Descrizione dal vivo accesa. Premi di nuovo NVDA più alt più L per spegnerla."))
		threading.Thread(target=self._giro_live, args=(stato,), daemon=True).start()

	def _ferma_live(self, annuncia=True, motivo=None):
		stato, self.live = self.live, None
		if not stato:
			return
		stato["ferma"].set()
		sessione = stato.get("sessione")
		if sessione:
			try:
				sessione.chiudi()
			except Exception:
				pass
		if annuncia:
			testo = _("Descrizione dal vivo spenta.")
			if motivo:
				testo = motivo + " " + testo
			_di(testo)

	def _parla_live(self, stato, testo):
		if self.live is stato and not stato["ferma"].is_set():
			_di(testo)

	def _giro_live(self, stato):
		"""Fa girare la descrizione dal vivo: un errore imprevisto non la ferma in silenzio."""
		errori = 0
		while not stato["ferma"].is_set():
			try:
				self._giro_live_vero(stato)
				return
			except Exception:
				log.error("KILLA SCHERMO: errore nella descrizione dal vivo", exc_info=True)
				errori += 1
				if errori >= 3:
					self._ferma_live(motivo=_("La descrizione dal vivo ha avuto un problema."))
					return
				stato["ferma"].wait(2)

	def _giro_live_vero(self, stato):
		"""Guarda lo schermo una volta al secondo; descrive solo quando la scena è cambiata
		e sono passati almeno i secondi scelti nelle impostazioni."""
		import time

		chiave = _impostazione("chiave")
		lingua = _lingua()
		ferma = stato["ferma"]
		ultima_impronta = None
		ultima_volta = 0.0
		detto = ""
		errori = 0
		usa_live = _impostazione("live_api")
		if usa_live:
			try:
				modelli = servizi.modelli_live(chiave)
				if not modelli:
					raise live.ErroreLive("nessun modello Live")
				sessione = live.SessioneLive(chiave, modelli[0], servizi.ISTRUZIONI_LIVE.format(lingua=lingua)).apri()
				if ferma.is_set():
					sessione.chiudi()
					return
				stato["sessione"] = sessione
			except Exception:
				log.debugWarning("KILLA SCHERMO: Live API non disponibile, uso le richieste normali", exc_info=True)
				usa_live = False
		while not ferma.wait(1.0):
			rett = _rettangolo_finestra(stato["hwnd"], stato["rett"], stato["desktop"])
			if not rett:
				self._ferma_live(motivo=_("La finestra del video è stata chiusa."))
				return
			try:
				adesso = _impronta(rett)
			except Exception:
				log.debugWarning("KILLA SCHERMO: impronta non riuscita", exc_info=True)
				continue
			passati = time.time() - ultima_volta
			if passati < _impostazione("live_intervallo"):
				continue  # aspettiamo: la prossima volta si confronta ancora con l'immagine descritta
			if ultima_impronta is not None and not live.cambiata(ultima_impronta, adesso):
				# scena quasi uguale: se però qualcosa si muove, ogni tanto si guarda lo stesso
				if passati < CONTROLLO_LIVE or not live.mossa(ultima_impronta, adesso):
					continue
			log.debug(f"KILLA SCHERMO dal vivo: riquadri cambiati {live.riquadri_cambiati(ultima_impronta, adesso)}")
			try:
				png = _cattura(rett, massimo=LATO_LIVE)
			except Exception:
				log.debugWarning("KILLA SCHERMO: cattura dal vivo non riuscita", exc_info=True)
				continue
			ultima_impronta, ultima_volta = adesso, time.time()
			wx.CallAfter(tones.beep, 520, 20)  # un tic leggero: sta guardando lo schermo
			lunghezza = servizi.LUNGHEZZA_LIVE[_impostazione("dettaglio")]
			richiesta = (
				servizi.RICHIESTA_LIVE.format(prima=detto[-400:], lunghezza=lunghezza)
				if detto
				else servizi.RICHIESTA_LIVE_PRIMA.format(lunghezza=lunghezza)
			)
			testo = None
			if usa_live:
				for tentativo in (1, 2):
					try:
						testo = stato["sessione"].chiedi(png, richiesta)
						break
					except Exception:
						if ferma.is_set():
							return
						log.debugWarning("KILLA SCHERMO: Live API interrotta", exc_info=True)
						if tentativo == 2:
							usa_live = False  # da ora solo richieste normali
							break
						try:  # le sessioni Live durano pochi minuti: se ne apre un'altra
							stato["sessione"] = stato["sessione"].__class__(
								chiave, stato["sessione"].modello, stato["sessione"].istruzioni
							).apri()
						except Exception:
							usa_live = False
							break
			if testo is None:
				try:
					testo, _m = servizi.chiedi(
						chiave,
						self._modelli_veloci(chiave),
						[{"role": "user", "parts": [servizi.parte_immagine(png), {"text": richiesta}]}],
						lingua,
						veloce=True,
					)
					testo = _traduci_risposta(testo)
					errori = 0
				except servizi.ErroreChiave:
					self._ferma_live(motivo=MSG_CHIAVE())
					return
				except servizi.ErroreRete:
					self._ferma_live(motivo=MSG_RETE())
					return
				except servizi.ErroreServizio as e:
					if " 429 " in str(e) + " ":
						self._ferma_live(motivo=MSG_QUOTA())
						return
					errori += 1
					self.modelli = None
					if errori >= 3:
						self._ferma_live(motivo=_("Gemini in questo momento non risponde."))
						return
					continue
			if ferma.is_set():
				return
			if live.niente(testo, servizi.NIENTE):
				continue
			testo = servizi.pulisci(testo)
			detto = (detto + " " + testo).strip()[-600:]
			self.ultima = testo
			self._parla_live(stato, testo)

	# ------------------------------------------------ comandi
	@script(
		description=_(
			"Descrive con l'intelligenza artificiale l'oggetto dove si trova NVDA. "
			"Premuto due volte, descrive tutto lo schermo"
		),
		category=CATEGORIA,
		gesture="kb:NVDA+alt+d",
	)
	def script_descrivi(self, gesture):
		if getLastScriptRepeatCount() >= 1:
			rett = _rettangolo(api.getDesktopObject())
			self._descrivi(rett, servizi.RICHIESTE["schermo"], _("Descrivo tutto lo schermo…"))
			return
		obj = api.getNavigatorObject()
		rett = _rettangolo(obj)
		if not rett:
			rett = _rettangolo(api.getForegroundObject())
			if not rett:
				ui.message(_("Questo oggetto non è visibile sullo schermo."))
				return
			cosa = _("Descrivo la finestra…")
		else:
			cosa = _("Descrivo l'oggetto…")
		self._descrivi(rett, servizi.RICHIESTE[_impostazione("dettaglio")], cosa)

	@script(
		description=_("Descrive con l'intelligenza artificiale la finestra in primo piano"),
		category=CATEGORIA,
		gesture="kb:NVDA+alt+f",
	)
	def script_finestra(self, gesture):
		rett = _rettangolo(api.getForegroundObject())
		if not rett:
			ui.message(_("Non trovo la finestra in primo piano."))
			return
		self._descrivi(rett, servizi.RICHIESTE["schermo"], _("Descrivo la finestra…"))

	@script(
		description=_("Fa una domanda sull'ultima cosa descritta"),
		category=CATEGORIA,
		gesture="kb:NVDA+alt+q",
	)
	def script_domanda(self, gesture):
		if not self.conversazione:
			ui.message(_("Prima fai descrivere qualcosa con NVDA più alt più D."))
			return
		dlg = wx.TextEntryDialog(gui.mainFrame, _("Che cosa vuoi sapere su quello che ho descritto?"), _("KILLA SCHERMO - Domanda"))

		def fatto(risultato):
			domanda = dlg.GetValue().strip()
			if risultato != wx.ID_OK or not domanda:
				return
			self.conversazione.append({"role": "user", "parts": [{"text": domanda}]})
			ui.message(_("Ci penso…"))
			self._avvia(list(self.conversazione), self._risposta, ocr_se_errore=False)

		gui.runScriptModalDialog(dlg, fatto)

	@script(
		description=_("Mostra l'ultima descrizione in una finestra, per leggerla con calma o copiarla"),
		category=CATEGORIA,
		gesture="kb:NVDA+alt+v",
	)
	def script_vedi(self, gesture):
		if not self.ultima:
			ui.message(_("Non ho ancora descritto niente."))
			return
		ui.browseableMessage(self.ultima, "KILLA SCHERMO", closeButton=True, copyButton=True)

	@script(
		description=_(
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
			ui.message(_("Questo elemento non si può riconoscere la volta dopo: non posso dargli un nome."))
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
		richiesta = servizi.RICHIESTE["nome"].format(ruolo=ruolo, lingua=_lingua())
		ui.message(_("Guardo l'elemento…"))
		self._avvia(
			[{"role": "user", "parts": [servizi.parte_immagine(png), {"text": richiesta}]}],
			lambda testo: self._chiedi_nome(obj, app, chiave, testo.strip(" .\n\"«»")[:60]),
			ocr_se_errore=False,
		)

	def _chiedi_nome(self, obj, app, chiave, proposta):
		testo = _("Nome per questo elemento (lascia vuoto per cancellare il nome):")
		if proposta:
			testo = _("Ti propongo «{nome}». Correggilo se vuoi e premi Invio.").format(nome=proposta) + " " + testo
		dlg = wx.TextEntryDialog(gui.mainFrame, testo, _("KILLA SCHERMO - Dai un nome"), proposta)

		def fatto(risultato):
			if risultato != wx.ID_OK:
				return
			nome = dlg.GetValue().strip()
			try:
				self.archivio.salva(app, chiave, nome)
			except OSError:
				ui.message(_("Non riesco a salvare il nome."))
				return
			if nome:
				try:
					obj.name = nome
				except Exception:
					pass
				wx.CallLater(300, ui.message, _("Salvato. Da ora NVDA lo legge «{nome}».").format(nome=nome))
			else:
				wx.CallLater(300, ui.message, _("Nome cancellato."))

		gui.runScriptModalDialog(dlg, fatto)
