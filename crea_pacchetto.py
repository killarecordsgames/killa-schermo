"""Crea il file .nvda-addon dalla cartella addon. Uso: python crea_pacchetto.py"""
import os
import zipfile

QUI = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(QUI, "addon")


def versione():
	with open(os.path.join(ADDON, "manifest.ini"), encoding="utf-8") as f:
		for riga in f:
			if riga.startswith("version"):
				return riga.split("=", 1)[1].strip()
	raise SystemExit("versione non trovata nel manifest")


def main():
	nome = f"KILLA-SCHERMO-{versione()}.nvda-addon"
	with zipfile.ZipFile(os.path.join(QUI, nome), "w", zipfile.ZIP_DEFLATED) as z:
		for radice, cartelle, file in os.walk(ADDON):
			cartelle[:] = [c for c in cartelle if c != "__pycache__"]
			for f in sorted(file):
				percorso = os.path.join(radice, f)
				z.write(percorso, os.path.relpath(percorso, ADDON))
	print(nome)


if __name__ == "__main__":
	main()
