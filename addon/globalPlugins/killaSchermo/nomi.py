# KILLA SCHERMO - nomi dati dall'utente ai pulsanti e alle icone che NVDA legge senza nome.
import json
import os

TOLLERANZA = 6  # pixel: un elemento spostato di poco resta lo stesso


def descrizione(classe, ruolo, ident, posizione):
	"""Come riconoscere lo stesso elemento la volta dopo: con il suo identificativo se ce l'ha,
	altrimenti con la posizione dentro la finestra. None se non si può riconoscere."""
	if ident:
		return {"c": classe, "r": ruolo, "id": ident}
	if posizione:
		return {"c": classe, "r": ruolo, "p": [int(v) for v in posizione]}
	return None


def uguali(a, b):
	if a["c"] != b["c"] or a["r"] != b["r"]:
		return False
	if a.get("id") or b.get("id"):
		return a.get("id") == b.get("id")
	return all(abs(x - y) <= TOLLERANZA for x, y in zip(a["p"], b["p"]))


class Archivio:
	def __init__(self, percorso):
		self.percorso = percorso
		self.dati = {}
		try:
			with open(percorso, encoding="utf-8") as f:
				d = json.load(f)
			if isinstance(d, dict):
				self.dati = {
					a: [e for e in v if isinstance(e, dict) and e.get("n") and ("id" in e or "p" in e)]
					for a, v in d.items()
					if isinstance(v, list)
				}
		except (OSError, ValueError):
			pass

	def ha_app(self, app):
		return bool(self.dati.get(app))

	def nome(self, app, desc):
		if not desc:
			return None
		for e in self.dati.get(app, []):
			if uguali(e, desc):
				return e["n"]
		return None

	def salva(self, app, desc, nome):
		nome = (nome or "").strip()[:80]
		lista = [e for e in self.dati.get(app, []) if not uguali(e, desc)]
		if nome:
			lista.append(dict(desc, n=nome))
		if lista:
			self.dati[app] = lista
		else:
			self.dati.pop(app, None)
		temp = self.percorso + ".tmp"
		with open(temp, "w", encoding="utf-8") as f:
			json.dump(self.dati, f, ensure_ascii=False, indent=1)
		os.replace(temp, self.percorso)

	def quanti(self):
		return sum(len(v) for v in self.dati.values())
