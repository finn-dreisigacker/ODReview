# Plan Stufe 1: Ein Weg

Stand 22.12.2026. Schritte 0 bis 7 gebaut; von 8 fehlt nur noch der Klick-Durchgang mit echten Bildern. Mockup: `docs/mockups/004-stufe1-kette.html`.

## Empfehlung: Stationen über Studienfelder sind der einzige Weg, der alte Editor entfällt

| | A: Stationen + Studienfelder (empfohlen) | B: Runner rechnet alles |
|---|---|---|
| Umbau | Anzeige an die Rechnung angleichen | Rechnung in Knoten nachbauen |
| Fehlt heute | wenig | Modellrangfolge, Runde 2, Maße und Knick, Klassengruppen, Übernahme alter Urteile |
| Alte Zahlen | Rechenweg bleibt | neuer Rechenweg, jede Zahl neu zu beweisen |
| Fingerabdruck | bleibt | ändert sich, alte Reviews gelten als veraltet |

B lohnt nur für einen freien Graphen, und den schließt die Spec aus. Myotuben-Linien setzt ein Mensch,
das passt ohnehin nicht in einen Lauf Bild für Bild.

## Was heute nicht stimmt (am 22.12. nachgeprüft)

1. Der gespeicherte Graph wird doch beim echten Lauf gelesen: `pale_round` (`study.py:394`).
2. Studien ohne Review-Knoten (alle vier Vorlagen) ignorieren „2 rounds“: Die Kette zeigt 2, gerechnet werden 3.
3. „Measure“ ausschalten ändert kein Ergebnis, aber den Fingerabdruck: alle Reviews gelten als veraltet.
4. „Probability“ (`hide_below`, `learn_after`) wird nirgends gerechnet.
5. OD je Objekt wird immer gerechnet, auch ohne den Haken „OD (mean)“ (`analysis.py`).
6. Myotuben-Kette zeigt Modell, 3 Runden, OD-Maße, 3 Tabellen. Nichts davon läuft.

## Grundregeln für alle Schritte

- **Kein neues Feld in `Study`, kein neuer Knoten im Graph, keine neue Knotenversion.** Sonst zählt
  `Study.save` die Version hoch oder der Fingerabdruck ändert sich.
- Bausteine der Linien-Studie folgen aus `object_type == "myotube"`: eine kleine Tabelle in
  `pipeline/stations.py`, keine neue Registry. „Finden“ ist eine Linie (Klick oder Hand), „Messen“ die Breite.
- Review-Fenster (Werkzeugleiste, Tasten, Panels) bleibt unberührt.
- Neue Texte englisch über `tr()`, Deutsch in `i18n.py`, kein Mittelpunkt als Trenner, Farben aus `theme.py`.

## Sonderfälle heute

| Stelle | Was | Künftig |
|---|---|---|
| `presets.py:54,62` | setzt `object_type`, Pixelgröße 0 | bleibt |
| `app.py:1668` `_myotubes`, `new_study.py:191,215`, `export.py:236` | Vergleich mit `MYOTUBE` | fragen `stations.is_line(study)` |
| `app.py:594,611,1672` | Werkzeug „Width“ sichtbar | bleibt |
| `app.py:1380,1691` | Banner, Klick findet Kanten | bleibt, fragt `is_line` |
| `app.py:1677`, `export.py:197` | Pixelgröße, doppelt geschrieben | eine Funktion in `width.py` |
| `app.py:1969` | kein Segmentieren nach „New study“ | bleibt |
| `app.py:735` | File › Segmentation auch bei Myotuben aktiv | bei Linien aus |
| `export.py:242` | keine Zellen, aber leere Tabellen | nur `widths.csv`, `settings.json` |
| `app.py:2582` | eigene Export-Meldung | bleibt |
| `package.py:194` `_own` | Breiten kommen nicht zurück | Schritt 7 |
| `station_window.py:701,1074,1244` | zeigen Modelle, OD, Zelltabellen | Linien-Ansicht |

## Schritte (jeder einzeln lauffähig, Test zuerst)

Tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python tests/<datei>.py`

**0. Stand sichern.** Die uncommitteten Änderungen (Myotuben, „New study“) committet Finn oder gibt das frei.

**1. Vergleichsstand aufnehmen, vor jeder Änderung.**
- Dateien: `tests/test_stage1_same.py`, `tests/fixtures/stage1/`.
- Test: wie unten beschrieben, `--record` schreibt den Stand.
- Fertig: zweimal hintereinander grün, Fixtures committet.

**Reihenfolge: 0, 1, 4, 2a, 3, 5, 6, 7, 2, 8.** Der Editor durfte erst weg, als die Stationen alles konnten,
was nur er konnte: Runden, Randabstand, „Segment“ und „Count by default“ je Objektiv und „Positive above OD“
auch mit Klassenregel (Mockup Abschnitt E). `target` (Zelle oder Kern) wird nur beim Anlegen gewählt.

**2a. Randabstand in die Station Segmentation.**
- Dateien: `qt/station_window.py`, `i18n.py`, `tests/test_station_window.py`.
- `settings.edge_margin` (Standard 5 px) ist heute nur im alten Editor änderbar und bestimmt, welche Kerne
  am Bildrand ausgeschlossen werden. Feld und Rechnung bleiben, neu ist nur die Eingabe.
- Test zuerst: Wert in der Station ändern, speichern, laden: `settings.edge_margin` stimmt.
- Fertig: Jede Einstellung, die der Editor schreibt, ist in einer Station erreichbar (Liste im Test).

**2. Alten Editor entfernen.**
- Dateien: `qt/pipeline_editor.py` (löschen), `app.py` (`edit_steps`, „Workflow Steps…“), `tests/test_workflow_panel.py`, `i18n.py`.
- `graph.py`, `registry.py`, `nodes/` bleiben (Fingerabdruck), `runner.py` vorerst auch.
- Test zuerst: Das Menü File hat keinen Eintrag „Workflow Steps…“.
- Fertig: alle Tests grün, alte Studie mit `two_stage`-Graph öffnet.

**3. Die Kette zeigt nur, was wirkt.**
- Dateien: `pipeline/stations.py`, `qt/station_window.py`, `tests/test_chain.py`, `tests/test_station_window.py`.
- Schalter in den Stationsfenstern weg; „an/aus“ folgt aus den Feldern, nicht aus `enabled` im Graph.
- Probability: „not available yet“, Eingaben gesperrt. Measure: OD steht als „always“ da, FoxP3-OD bei Treg.
- Test zuerst: Studie mit abgeschaltetem `measure`-Knoten zeigt Measure an; kein Speichern ändert den Fingerabdruck.
- Fertig: die zwei alten Schalter-Tests sind ersetzt.

**4. „2 rounds“ wirkt** (Frage 1).
- Dateien: `study.py` (`pale_round` nimmt die Studie: Review-Knoten wie heute, sonst `rounds["n"]`),
  Aufrufer `qt/batch.py:31,204`, `qt/app.py:719,2048`.
- Test zuerst: Vorlage, `rounds n = 2`, speichern, laden: `pale_round` ist falsch.
- Fertig: Studien mit 3 Runden verhalten sich wie vorher.

**5. Kette für Linien.**
- Dateien: `pipeline/stations.py` (`is_line`, Feld `applies`, Zusammenfassungen), `qt/chain.py`, `app.py`,
  `export.py`, `qt/new_study.py`.
- Segmentation „Line“, Probability „not for lines“, Review „by hand, no rounds“, Labels „Image quality“,
  Measure „Width“, Export „Widths table“.
- Test zuerst: `stations()` je Vorlage liefert genau diese Werte; NK, Treg, Ki67 wie nach Schritt 3.
- Fertig: Außer in `presets.py` und `stations.py` vergleicht niemand mehr mit `MYOTUBE`.

**6. Stationsfenster, Menü und Export für Linien.**
- Dateien: `qt/station_window.py`, `app.py`, `export.py`, `width.py`, `i18n.py`, `tests/test_width.py`.
- Segmentation und Measure wie im Mockup; Pixelgröße nach Measure (dasselbe Feld wie heute).
- Labels ohne Klassenregel und „Positive above OD“, Review ohne Runden und Blind.
- `width.um_per_px`: Datei, dann Studie (nur Linien), dann Einstellung dieses Rechners. Wie heute.
- Test zuerst: Reihenfolge der drei Quellen; File › Segmentation gesperrt; Export legt nur `widths.csv`
  und `settings.json` an; Werte in `widths.csv` wie im Vergleichsstand.
- Fertig: Fenster hell und dunkel im echten macOS-Fenster geprüft.

**7. Breiten im Paket.**
- Dateien: `package.py`, `app.py` (`add_width`), `export.py`, `tests/test_package.py`.
- Im Review-Paket bekommt jede neue Linie `by` = Schlüssel des Reviewers. Zurück gehen nur diese.
- Beim Zurücknehmen werden die Linien dieses Reviewers ersetzt, fremde nie. Fehlt der Eintrag
  `widths` im Paket (alter Stand), bleibt alles, wie es ist.
- Blind: Beim Verschicken werden die Linien entfernt (heute gehen sie mit).
- `widths.csv` bekommt die Spalte `reviewer` nur, wenn es Reviewer-Linien gibt.
- Test zuerst: hin, messen, zurück, zweimal importieren: jede Linie genau einmal. Neueres Paket behält eigene Linien.
- Fertig: `test_package.py` grün.

**8. Abschluss.** Alle Tests, Vergleichsstand, CHANGELOG, Hilfetext. Für Stufe 1 ist jede der vier
Vorlagen einmal mit echten Bildern durchgeklickt.

## Nachweis „gleiche Zahlen“

Aufnahme in Schritt 1 auf dem unveränderten Code:

- Synthetische Bilder mit festem Muster (braune Scheiben, eine grüne Röhre). Konturen werden direkt in
  den Cache geschrieben (wie in `test_segment_cache.py`), kein Modell läuft. Modell je Vorlage fest
  eingetragen, damit nichts davon abhängt, ob `ft` installiert ist.
- Studien: NK, Treg, Ki67, Myotuben; dazu drei alte Dateien (Schema 1 ohne Graph, `od_today`,
  `two_stage`). Reviews mit Bestätigungen, Klassen, gezeichnetem Kern, Linien.
- Gespeichert: `cells.csv`, `images.csv`, `summary.csv`, `widths.csv` (ohne Spalten `folder`,
  `app_version`); Studie nach Laden und Speichern; Fingerabdruck, `models_key`, `version`, `pale_round`.
- Vergleich: Text exakt, Zahlen auf 0,0001. Nach jedem Schritt grün.
- Gewollte Abweichung nur: leere Zelltabellen bei Myotuben entfallen (Schritt 6).
- Grenze: Die Erkennung selbst wird nicht verglichen, weil Stufe 1 sie nicht anfasst.

## Risiken

| Risiko | Gegenmittel |
|---|---|
| Alte Reviews gelten als veraltet | Grundregeln oben, Fingerabdruck im Vergleichsstand |
| Schritt 4 ändert das Verhalten von Studien mit ausgeschalteter Runde 2 | so gewollt, Frage 1; Urteile bleiben |
| Rückgängig bei Linien | `by` steht in der Linie selbst, `_edit` und `undo` bleiben |
| Alte App und neues Paket | beide heißen 0.11.0; Versionsnummer beim Release erhöhen, sonst gehen Linien still verloren |
| Reviewer löscht eine Linie des Besitzers | wird nicht zurückgetragen, im CHANGELOG nennen |
| Menüpunkt weg, jemand nutzte den Editor | vorher Schritte 4 und 2a: Runden in Review, Randabstand in Segmentation; I₀ steht schon in Measure |

Nicht Teil von Stufe 1: Spaltenwahl (Stufe 2), Vorlagen, die Maße und Modelle mitnehmen (`Template`
tut das heute nicht), Pixelgröße aus den Programm-Einstellungen holen (Stufe 3).

## Offene Fragen an Finn

1. „Pale nuclei last“ aus: Soll das ab jetzt wirklich wirken? Vorschlag: ja.
2. Breiten von mehreren Reviewern: alle Zeilen mit Spalte `reviewer` (Vorschlag) oder nur deine?
3. `widths.csv` enthält heute auch ausgeschlossene und nicht geprüfte Bilder. Vorschlag: in Stufe 1 so
   lassen, in Stufe 2 wählbar.
4. Der Test-Schalter „Myotube width“ in Zellstudien (Settings › Display) steht nicht in der Kette.
   Vorschlag: in Stufe 1 lassen, mit Stufe 3 entfernen. Alte Linien werden weiter exportiert.
