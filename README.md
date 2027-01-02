# KILLA SCHERMO

Add-on per il lettore di schermo [NVDA](https://www.nvaccess.org) di **Killa Records**.

KILLA SCHERMO descrive con l'intelligenza artificiale (Google Gemini) quello che NVDA non riesce a leggere: immagini, grafici, icone, pulsanti senza nome e finestre intere. Puoi fare domande sulla descrizione e dare un nome ai pulsanti senza nome: da quel momento NVDA li legge con quel nome. Se Gemini non risponde, legge il testo con l'OCR di Windows.

## Comandi

| Tasti | Cosa fa |
|---|---|
| NVDA+Alt+D | Descrive l'oggetto dove ti trovi |
| NVDA+Alt+D due volte | Descrive tutto lo schermo |
| NVDA+Alt+F | Descrive la finestra in primo piano |
| NVDA+Alt+virgola | Accende o spegne la descrizione dal vivo dei video |
| NVDA+Alt+Q | Fai una domanda sull'ultima descrizione |
| NVDA+Alt+V | Mostra l'ultima descrizione in una finestra |
| NVDA+Alt+N | Dai un nome al pulsante o all'icona dove ti trovi |

Lingue: italiano, inglese, spagnolo, francese e arabo (si usa la lingua di NVDA; anche Gemini risponde in quella lingua).

Serve una chiave gratuita di Google Gemini: nelle impostazioni di NVDA, categoria KILLA SCHERMO, c'è il pulsante per crearla.

## Privacy

Le immagini che chiedi di descrivere vengono mandate a Google. I nomi dati ai pulsanti restano solo sul computer.

## Sostienici

KILLA SCHERMO è gratis. Puoi sostenere Killa Records su <https://www.killarecordsgames.com/sostienici>.

## English

KILLA SCHERMO is an NVDA add-on (Italian interface) that describes images, charts, unlabeled controls and whole windows with Google Gemini, lets you ask follow-up questions, lets you label unlabeled buttons, and falls back to Windows OCR. Your own free Gemini API key is required.

## Sviluppo

- `python -m unittest discover -s tests` esegue le prove.
- `python crea_pacchetto.py` crea il file `.nvda-addon`.
- Quando cambia la versione in `addon/manifest.ini`, GitHub crea da solo la versione con il file `.nvda-addon`.

Licenza: GNU GPL versione 2. Contatti: info@killarecordsgames.com
