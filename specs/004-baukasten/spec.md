# 004 Baukasten: ein Programm für NK, Treg, Ki67 und Myotuben

Stand 22.12.2026, **Grundsatzfragen geklärt**, Reihenfolge der Stufen noch Vorschlag. Baut auf `specs/003-universelles-zelltool/spec.md` auf.
„Fest“ = von Finn gesagt. „Vorschlag“ = von Claude, noch nicht bestätigt.
Die geklärten Fragen stehen am Ende.

## 1 Ziel

Ein Programm, in dem man eine Auswertung aus Bausteinen zusammenstellt: Bilder einlesen, Objekte
finden, prüfen, einordnen, messen, exportieren. NK-Zellen, Tregs, Ki67 und Myotuben sind fertige
Zusammenstellungen davon, keine eigenen Programme.

**Fest**
- Die Oberfläche zum Bearbeiten (Review) bleibt, wie sie ist.
- Einstellungen bleiben in **Programm** und **Studie** geteilt; die Inhalte werden neu sortiert.
- „New study“ mit der Frage, was gemessen wird, bleibt; die Auswahl darf allgemeiner werden.
- **Feste Reihenfolge, freie Bausteine** (22.12.2026): Die Stationen bleiben in ihrer Folge, in jeder
  wählt man beliebig viele Bausteine. Kein freier Graph.
- **Ein Objekttyp pro Studie** (22.12.2026), also vorerst kein Fusionsindex. „Gehört zu“ (003) ist im Code
  nicht angelegt und käme später als zusätzliches Feld dazu.
- **Alle dürfen Abläufe bauen** (22.12.2026), Start ist immer eine Vorlage oder „Eigene Auswertung“. Im
  Paket ist der Ablauf für Reviewer fest. Vorschlag dazu: Der Export nennt die Vorlage und was daran
  geändert wurde.
- **Export zuerst: Spaltenauswahl und Prism-Tabelle** (22.12.2026), ein Wert pro Proband, Gruppen als
  Spalten. Der Methodentext kommt danach.
- **Kein fremder Programmcode** (22.12.2026): eigene Modelldateien und Vorlagen ja, Plugins nein.
- **Vorerst kostenlos für Forschungsgruppen** (22.12.2026), mit Lizenzkey; alle Modelle bleiben drin. Vor
  einem Verkauf: Rechte an Cellpose, `ft` und InstanSeg juristisch klären.
- **Austausch über Dateien** (22.12.2026), eine Person führt die Studie. Kein gemeinsamer Ordner, kein Server.
- **Startseite vor der Kette** (22.12.2026): „Studie“ öffnet zuerst das einfache Fenster, „Ablauf anpassen“
  darunter die Kette (Abschnitt 6).
- Mehrere Personen arbeiten über Pakete. Installation und Updates für Windows und Mac.

**Nicht-Ziele (Vorschlag):** Server oder Cloud, eigener Formel-Editor, Erkennungsmodelle in der App
trainieren, Ganzschnitt-Scans (dafür gibt es QuPath), 3D und Zeitreihen.

## 2 Ist ein gemeinsames Programm sinnvoll?

Ja. Drei der vier Fälle sind derselbe Ablauf mit anderen Einstellungen. Myotuben weichen bei
Objekt und Messung ab, teilen aber Import, Bildqualität, Pakete und Export.

| | NK | Treg | Ki67 | Myotuben |
|---|---|---|---|---|
| Objekt | Zelle | Zelle | Kern | Linie quer über die Myotube |
| Finden | Modell | Modell | Modell(e) | Klick oder Linie von Hand |
| Einordnen | keine Klasse | FoxP3 negativ/positiv | 0, 1+, 2+, 3+ | keine Klasse |
| Messen | OD | OD, FoxP3-OD | OD, Form | Breite in µm |
| Pro Bild | Anzahl, OD | Anteil positiv | Anteil je Stufe | mittlere Breite |

Noch nicht geeicht: die Grenzen für Ki67 (OD 0,1 / 0,2 / 0,3) und FoxP3 (0,15). Sie sind Startwerte.

## 3 Ist die Pipeline klar? Noch nicht

Die Kette Import → Segmentation → Probability → Review → Labels → Measure → Export gibt es schon,
mit einem Fenster pro Station. Im Code laufen aber **zwei Wege nebeneinander**:

| Weg | Wo | Wofür |
|---|---|---|
| Graph aus Knoten | `pipeline/runner.py`, `pipeline/nodes/` | nur Vorschau im alten Editor (`qt/pipeline_editor.py`) und Fingerabdruck |
| Felder der Studie | `segment.py` → `analysis.py` → `export.py` | alles, was wirklich gerechnet wird |

Folgen:
1. Ein neuer Knoten im Graph ändert am Ergebnis einer Studie nichts.
2. **Export** hat keine Einstellungen: immer dieselben Tabellen, Spalten nicht wählbar.
3. **Myotuben** laufen an der Kette vorbei (eigene Sonderfälle in `app.py` und `export.py`), und ihre
   Breiten sind nicht im Rückweg der Review-Pakete.
4. **Messen** (`measures/`) und **Erkennen** (`detection/models.py`) sind dagegen schon echte
   Bausteinkataloge. Ein neues Maß oder Modell ist dort ein Eintrag.

**Vorschlag:** Ein Weg. Was die Kette zeigt, ist genau das, was läuft. Die Kataloge bleiben, Finden
und Export werden nach demselben Muster gebaut. Der alte Graph-Editor entfällt; der gespeicherte
Graph bleibt lesbar, damit alte Studien weiter aufgehen.

## 4 Bausteine

Jeder Baustein sagt, was er **braucht**, was er **liefert** und welche Einstellungen er hat. Fehlt
etwas, schaltet die Kette es dazu oder nennt den Grund (gibt es bei Messen schon, `stations.needs`).

| Station | Bausteine heute | Es fehlt |
|---|---|---|
| Bilder | Ordner, Rollen aus Dateinamen, Pixelgröße aus der Datei | nichts für die vier Fälle |
| Finden | ft, InstanSeg, Cellpose cyto3, nuclei, SAM, eigene Modelldatei | Myotuben-Linie als Baustein |
| Wahrscheinlichkeit | Prüfmodell | Lernen in der App (003, T060 bis T063) |
| Prüfen | Runden, blind | nichts, Oberfläche bleibt |
| Einordnen | Klassengruppen mit Regel | Grenzen aus eigenen Urteilen eichen |
| Messen | 8 Formmaße, OD mittel/summiert, Helligkeit, Radialprofil | Breite; Mittel pro Bild und Proband |
| Export | alles immer zusammen: 3 Tabellen als CSV und Excel, Bilder mit Konturen, Einstellungen als JSON, dazu Breiten | Auswahl von Tabellen und Spalten, Prism-Tabelle, Methodentext |

**Export als Bausteine (Vorschlag):** Man hakt an, was herauskommt: Tabelle pro Objekt, pro Bild, pro
Proband, Bilder mit Konturen, Methodentext (Modelle, Grenzen, Versionen). Pro Tabelle wählt man
Spalten. Die Wahl gehört zur Studie und wandert in Vorlage und Paket mit.

**Vorlagen:** Eine Zusammenstellung lässt sich speichern und weitergeben. NK, Treg, Ki67 und
Myotuben sind mitgelieferte Vorlagen.

## 5 Was wird gemessen? Allgemeiner gefragt (Vorschlag)

Die vier Karten bleiben als Schnellstart. Dazu kommt „Eigene Auswertung“ mit drei Fragen:

1. **Was ist ein Objekt?** Kern, Zelle, Linie (Breite)
2. **Was willst du wissen?** Anzahl, Klasse, Färbestärke, Größe und Form (mehreres möglich)
3. **Welche Klassen?** keine, negativ/positiv, 0 bis 3+, eigene

Daraus stellt die App die Kette zusammen. „Ki67“ ist dann: Kern, Klasse und Färbestärke, 0 bis 3+.

## 6 Einstellungen neu sortiert

Regel: Wandert es mit der Studie zu anderen Personen, gehört es zur **Studie**. Gilt es für diesen
Rechner, gehört es zum **Programm**.

Heute im falschen Bereich:

| Einstellung | Heute | Künftig |
|---|---|---|
| Name, Bedingungen, Klassenordner der Studie | Programm › Study | Studie › Allgemein |
| Vorlagen | Programm › Study | Studie › Allgemein |
| Bildordner der Studie | Programm › Images | Studie › Bilder (Pfad bleibt lokal gespeichert) |
| Myotuben-Breite, Pixelgröße dafür | Programm › General | Studie › Finden und Messen |
| Sprache, eigener Name, Konturfarben, Bilderleiste | Programm | bleibt |
| Updates, Lizenz, Speicherort der Modelle | fehlt oder verstreut | Programm |

**Startseite der Studie** (Mockup vom 22.12., freigegeben): Art der Auswertung, Bildordner, Dateinamen,
Kerngröße, Klassengrenzen, Hintergrund. Zeilen je nach Auswertung: Treg mit FoxP3-Grenze, NK ohne
Klassen, Myotuben mit Pixelgröße statt Kerngröße. Sie zeigt die Werte der Stationen und speichert
nichts doppelt. „Ablauf anpassen“ öffnet die Kette.

## 7 Zu mehreren arbeiten

Vorhanden: Paket verschicken und zurücknehmen, Urteile pro Person, blind, Konfliktrunde,
Signatur, Übereinstimmung (Kappa). Reviewer brauchen kein Modell und keine Grafikkarte.

Es fehlt: Breiten im Paket, Prüfung des ganzen Wegs mit zwei echten Rechnern (Mac und Windows).

## 8 Installation und Updates

Vorhanden: Installer für Mac und Windows, Windows-Build über GitHub Actions, Lizenzkeys und
ODReview Management.

Es fehlt: der **Updater in ODReview**. ErysReview hat ihn schon (`updater.py`,
`update_install.py`, `update_apply.py`, zusammen rund 530 Zeilen): prüfen, nach Klick laden, Signatur
prüfen, beim Neustart tauschen, bei Fehlern zurück zur alten Version. **Vorschlag:** übernehmen statt
Velopack, tufup oder Sparkle einzubauen, wie schon in `NKReview-dmh` festgehalten. Das Release-Repo
`ODReview-releases` war am 22.12. nicht auffindbar und muss vorher angelegt werden.

**Lücke auf dem Mac:** `install.bat` richtet Cellpose 3 ein, `install.command` nicht. Ohne ein
installiertes ErysReview fehlen auf einem Mac deshalb `ft`, cyto3, nuclei und eigene Modelldateien.
Gehört in Stufe 4.

## 9 Was machen andere?

Lizenzen am 22.12.2026 auf GitHub nachgesehen.

| Programm | Was es gut macht | Lizenz | Für uns |
|---|---|---|---|
| [CellProfiler](https://github.com/CellProfiler/CellProfiler) | Ablauf als Liste von Modulen mit Einstellungen, über 90 Module | BSD-3 | Vorbild für die Kette; Teile dürften übernommen werden |
| [QuPath](https://github.com/qupath/qupath) | Ki67-Index, große Schnitte, Skripte | GPL-3.0 | nur abschauen |
| [JIPipe](https://github.com/applied-systems-biology/jipipe) | freier Graph zum Zusammenklicken (auf ImageJ) | MIT, Java | zeigt, wie ein freier Graph aussieht |
| [ilastik](https://github.com/ilastik/ilastik) | lernt aus wenigen Klicks, geführte Schritte | GPL | nur abschauen |
| [Piximi](https://github.com/piximi/piximi) | läuft im Browser, einfache Bedienung | BSD-artig | Vorbild für den Einstieg |
| [napari](https://github.com/napari/napari) | Bildanzeige mit Plugins | BSD-3 | nicht nötig, eigene Anzeige ist da |
| [Cellpose](https://github.com/MouseLand/cellpose) | Zellen und Kerne finden | BSD-3 | eingebaut, siehe Hinweis |
| [InstanSeg](https://github.com/instanseg/instanseg) | Kerne im Hellfeld | Apache-2.0 | eingebaut |
| [StarDist](https://github.com/stardist/stardist) | runde Kerne | BSD-3 | möglicher weiterer Finde-Baustein |
| [Myotube Analyzer](https://github.com/SimonNoe/myotube-analyzer-app) | Fusionsindex, Fläche, Verzweigungen | keine Lizenz gefunden, MATLAB | Ideen für Maße, kein Code |

**Lizenzen:** ODReview ist proprietär. Code unter GPL (QuPath, ilastik) darf deshalb nicht hinein,
ebenso wenig Code ohne Lizenz. MIT, BSD und Apache gehen mit Nennung der Urheber.

**Hinweis Cellpose:** Der Code ist BSD-3, aber alle Modelle sind laut README mit Daten unter
**CC-BY-NC** (nicht kommerziell) trainiert. Das betrifft vermutlich auch `ft`, das auf Cellpose 3
aufbaut. Bevor ODReview verkauft wird, muss das rechtlich geklärt sein.

**Was ODReview von ihnen unterscheidet:** die geführte Prüfung Kern für Kern, blind, mit mehreren
Personen, Konfliktrunde und Nachweis, wer was entschieden hat. Darauf liegt der Schwerpunkt, nicht
auf möglichst vielen Modulen.

## 10 Reihenfolge (Vorschlag)

| Stufe | Inhalt | Fertig, wenn |
|---|---|---|
| 1 Ein Weg | Die Kette bestimmt den echten Lauf; Myotuben als Bausteine; Breiten im Paket | alle vier Fälle laufen durch die Kette, alte Studien liefern dieselben Zahlen |
| 2 Export-Bausteine | Tabellen, Spalten, Bilder, Methodentext wählbar | jeder der vier Fälle exportiert genau das Gewählte |
| 3 Einstellungen und Einstieg | Tabelle aus Abschnitt 6, „Eigene Auswertung“ | jede Einstellung hat genau einen Ort |
| 4 Installation und Updates | Cellpose 3 im Mac-Installer, Updater aus ErysReview, Release-Repo | Update auf einem Mac und einem Windows-Rechner geprobt |
| 5 Eichen und Lernen | Grenzen aus eigenen Urteilen, Prüfmodell lernt | Vorschläge gegen zurückgelegte Bilder geprüft |

Stufe 4 hängt an keiner anderen und kann vorgezogen werden.

## 11 Geklärte Fragen

Reihenfolge = Abhängigkeit.

1. ~~Wie frei ist der Baukasten?~~ Entschieden: feste Reihenfolge, freie Bausteine (Abschnitt 1).
2. ~~Mehrere Objekttypen pro Studie?~~ Entschieden: einer (Abschnitt 1).
3. ~~Wer baut Abläufe?~~ Entschieden: alle, im Paket fest (Abschnitt 1).
4. ~~Welche Exporte zuerst?~~ Entschieden: Spaltenauswahl und Prism-Tabelle (Abschnitt 1).
5. ~~Eigene Bausteine von Dritten?~~ Entschieden: nein, nur Modelle und Vorlagen (Abschnitt 1).
6. ~~Verkauf oder Weitergabe?~~ Entschieden: vorerst kostenlos (Abschnitt 1).
7. ~~Austausch über Dateien?~~ Entschieden: ja, eine Person führt (Abschnitt 1).
8. ~~Einfaches Einstellungsfenster?~~ Entschieden: ja, als Startseite vor der Kette (Abschnitt 6).
