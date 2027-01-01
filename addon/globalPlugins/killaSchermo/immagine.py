# KILLA SCHERMO - trasforma i pixel catturati dallo schermo in un'immagine PNG.
# Niente librerie esterne: solo zlib, così funziona su ogni NVDA (32 e 64 bit).
import struct
import zlib

LATO_MASSIMO = 1568  # oltre questo lato i modelli rimpiccioliscono comunque


def misura(larghezza, altezza, minimo=0, massimo=LATO_MASSIMO):
	"""Dimensioni dell'immagine da mandare: rimpicciolisce le grandi e, se serve, ingrandisce le piccole
	(un pulsante di 24 pixel si riconosce meglio a 96)."""
	lato = max(larghezza, altezza)
	fattore = 1.0
	if lato > massimo:
		fattore = massimo / lato
	elif minimo and lato < minimo:
		fattore = min(4.0, minimo / max(lato, 1))
	return max(1, round(larghezza * fattore)), max(1, round(altezza * fattore))


def _blocco(tipo, dati):
	corpo = tipo + dati
	return struct.pack(">I", len(dati)) + corpo + struct.pack(">I", zlib.crc32(corpo) & 0xFFFFFFFF)


def png_da_bgra(dati, larghezza, altezza):
	"""PNG (RGB, 8 bit) dai byte BGRA che Windows restituisce, righe dall'alto in basso."""
	dati = bytes(dati)
	if len(dati) < larghezza * altezza * 4:
		raise ValueError("dati dell'immagine incompleti")
	rgb = bytearray(larghezza * altezza * 3)
	rgb[0::3] = dati[2 : larghezza * altezza * 4 : 4]
	rgb[1::3] = dati[1 : larghezza * altezza * 4 : 4]
	rgb[2::3] = dati[0 : larghezza * altezza * 4 : 4]
	riga = larghezza * 3
	grezzo = bytearray()
	for y in range(altezza):
		grezzo.append(0)  # nessun filtro
		grezzo += rgb[y * riga : (y + 1) * riga]
	return (
		b"\x89PNG\r\n\x1a\n"
		+ _blocco(b"IHDR", struct.pack(">IIBBBBB", larghezza, altezza, 8, 2, 0, 0, 0))
		+ _blocco(b"IDAT", zlib.compress(bytes(grezzo), 6))
		+ _blocco(b"IEND", b"")
	)
