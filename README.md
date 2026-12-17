# ComfyUI Image Prep

Servizio Windows in Python che prepara automaticamente le immagini per i workflow video di ComfyUI, ampliando la tela con trasparenza senza deformare né ridimensionare l'immagine originale.

## Funzionamento

*   Controlla periodicamente la directory `input_dir`.
*   Riconosce JPG, JPEG, PNG, WebP, BMP, TIFF e GIF.
*   Seleziona l'aspect ratio più vicino tra quelli configurati.
*   Mantiene intatte larghezza e altezza dell'immagine originale.
*   Aggiunge spazio trasparente ai lati oppure sopra/sotto, centrando l'immagine.
*   Salva il risultato in PNG con il prefisso dell'aspect ratio: `3_4_nomefile.png`.
*   Mantiene la struttura delle sottocartelle quando `recursive` è attivo.
*   Non sovrascrive né rigenera un output già esistente. Per forzare una nuova elaborazione, elimina il PNG corrispondente dalla directory di output.

La scelta del rapporto più vicino usa una distanza simmetrica tra rapporti (differenza dei logaritmi). Le dimensioni aggiunte sono arrotondate al pixel intero superiore, per non tagliare la tela necessaria.

**Nota:** le immagini animate GIF vengono elaborate come immagine statica, usando il primo frame. L'output è sempre PNG con alpha.

## File inclusi

*   `comfyui_image_prep.py` — codice del servizio, in un unico file Python.
*   `config.json` — configurazione di esempio, da modificare prima dell'avvio.
*   `README.md` — queste istruzioni.

## 1\. Requisiti

*   Windows 10/11 o Windows Server.
*   Python 3.10 o superiore, installato e disponibile tramite il comando `py`.
*   Pillow e pywin32.

Aprire **Prompt dei comandi** o **PowerShell** ed eseguire:

```
python -m pip install --upgrade pip
python -m pip install Pillow pywin32
```

## 2\. Configurazione

Mettere `comfyui_image_prep.py` e `config.json` nella stessa cartella. Aprire `config.json` con un editor di testo e impostare le directory desiderate.

Esempio:

```
{
  "input_dir": "D:\\ComfyUI\\input_originali",
  "output_dir": "D:\\ComfyUI\\input_preparate",
  "target_aspect_ratios": [
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "9:16",
    "16:9",
    "21:9"
  ],
  "recursive": true,
  "scan_interval_seconds": 5,
  "stable_file_seconds": 2,
  "include_hidden_files": false
}
```

### Parametri

| Parametro | Descrizione |
| --- | --- |
| `input_dir` | Cartella da monitorare. |
| `output_dir` | Cartella in cui salvare le immagini PNG preparate. |
| `target_aspect_ratios` | Rapporti tra cui scegliere il più vicino. |
| `recursive` | `true`: include le sottocartelle; `false`: solo la cartella principale. |
| `scan_interval_seconds` | Intervallo, in secondi, tra le scansioni (minimo 1). |
| `stable_file_seconds` | Tempo durante il quale dimensione e data del file devono restare stabili prima della lettura. |
| `include_hidden_files` | Se `false`, ignora file e cartelle il cui nome inizia con un punto. |

È possibile usare anche oggetti personalizzati per definire il prefisso, ad esempio:

```
{ "width": 3, "height": 4, "prefix": "3_4" }
```

Le directory devono essere accessibili all'account Windows che esegue il servizio.

## 3\. Prova in modalità console

Prima di installare il servizio, è consigliato provarlo da terminale:

```
cd "C:\Percorso\ComfyUIImagePrep"
python .\comfyui_image_prep.py console
```

Lasciare aperta la finestra: il programma esegue una scansione a ogni intervallo configurato. Premere `CTRL+C` per interromperlo.

## 4\. Installazione del servizio Windows

Aprire PowerShell o Prompt dei comandi **come amministratore**, entrare nella cartella contenente i file e installare:

```
python .\comfyui_image_prep.py install
```

Impostare l'avvio automatico con Windows:

```
sc.exe config ComfyUIImagePrep start= auto
```

Avviare il servizio:

```
py .\comfyui_image_prep.py start
```

In alternativa, utilizzare `services.msc` e cercare **ComfyUI Image Preparation Service**.

## 5\. Gestione

Eseguire i comandi dalla cartella del programma, preferibilmente con privilegi amministrativi:

```
python .\comfyui_image_prep.py stop
python .\comfyui_image_prep.py start
python .\comfyui_image_prep.py restart
python .\comfyui_image_prep.py remove
```

`remove` disinstalla il servizio da Windows; non elimina gli script, la configurazione o le immagini.

## 6\. Log e diagnostica

Il file di log è:

`comfyui_image_prep.log`

Si trova nella stessa cartella dello script. Il log registra immagini elaborate, dimensioni, rapporto scelto ed eventuali errori. Vengono mantenute fino a tre copie di backup del log.

Se il servizio non parte:

1.  Verificare che `config.json` sia nella stessa cartella dello script e contenga JSON valido.
2.  Verificare che i percorsi esistano o che l'account del servizio possa crearli e scriverli.
3.  Verificare l'installazione di Pillow e pywin32.
4.  Controllare il log e il Visualizzatore eventi di Windows.

## 7\. Come viene ampliata l'immagine

Esempio: un'immagine originale 1200 × 1600 ha rapporto 3:4. Se il rapporto selezionato è 16:9, il programma non schiaccia né ritaglia l'immagine: amplia la tela in larghezza, mantiene l'immagine centrata e rende trasparente l'area aggiunta.

Il PNG risultante può quindi essere caricato in ComfyUI e usato come base per generare la parte mancante dello sfondo.

**Importante:** il servizio prepara la tela, ma non genera lo sfondo. La generazione della parte trasparente viene eseguita successivamente dal workflow/modello in ComfyUI.