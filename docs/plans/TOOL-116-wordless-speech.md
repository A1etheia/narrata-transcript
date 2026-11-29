# TOOL-116 — Bewertung: Hinweis „Sprache ohne Wörter“ als eigener Grund

## Ziel

Die Bewertung bekommt einen weiteren Grund: Die Diarisierung hört Sprache, und das Transkript hat dort mindestens 2 s lang kein Wort. Der Grund steht an den Passagen, die die Stelle berühren, sonst an der davor und der danach, mit Stufe `needs_review`. Heute sieht keine Regel zwischen zwei Passagen hin; dort liegen rund vier von fünf dieser Stellen (Spike TOOL-107, Go mit bewusster Abweichung vom 27.11.2026). Transkripttext, bestehende Regeln und ihre Schwellen bleiben unverändert; der Hinweis zeigt fehlende Sprache, er holt keine Wörter zurück.

## Ist-Stand

- **Bewertung:** `assess` baut einen `_Rater` und bewertet jede Passage für sich (`src/transcript/uncertainty.py:91-109`, `:142-163`). Regeln und Signalfamilien sind Literale (`:45-62`); eine Familie ohne Daten liefert `None` und steht unter `missing`. `gap` nennt nur die längste Pause innerhalb einer Passage (`:224-254`). Bewertungsformat 2 (`:38`); `_thresholds_from` verlangt genau die Felder von `UncertaintyThresholds` (`:480-487`).
- **Schwellen:** `UncertaintyThresholds` und `_UNCERTAINTY_SPEC` (`src/transcript/config.py:110-164`), dokumentiert in `config/example.yaml:100-126` und `README.md:414-434`, `:752`.
- **Sprachbereiche fehlen im Referenzformat:** `Diarization` trägt Labels und `overlaps`, nicht die Turns (`src/transcript/reference.py:233-253`); Referenzformat 3, lesbar 1 bis 3 (`:37-39`). `assign_speakers` leitet `overlaps` aus `run.turns` ab (`src/transcript/diarization/__init__.py:321-374`, `:388-408`). Alle Turns stehen nur in der Rohdatei (`:438-467`), und die Referenz nennt nicht, aus welchem Lauf sie stammt.
- **`transcript diarize` verwendet den gespeicherten Lauf wieder**, ohne das Modell zu laden, und schreibt die Referenz nur bei einer Änderung neu (`src/transcript/diarization/__init__.py:272-302`). `processed_at` ändert sich nur, wenn Passagengrenzen wandern (`:353-358`). Danach läuft die Bewertung (`src/transcript/__main__.py:1666`).
- **Abnehmer der Bewertung:** `candidates.json` speichert Gründe über `rating_json`/`rating_from` (`src/transcript/candidates.py:270`, `:329`); die Review-CSV schreibt Regelnamen roh mit Wert und Schwelle (`src/transcript/review_sheet.py:131-139`); `calibration` zählt je Regel (`src/transcript/calibration.py:355`); `status` meldet „rating outdated“, „no speaker labels“, „cut outdated“ (`src/transcript/status.py:261-269`).
- **Contract:** Die Bewertung erreicht den Export nur als `confidence_tier` (`src/transcript/export.py:283`); die Schwellen stehen in `pipeline.thresholds`, einem offenen Objekt (`src/transcript/contracts/transcript-v1.schema.json:117-118`). Das Schema kennt den Marker `gap` (`:297-298`), die Pipeline setzt ihn nie (`src/transcript/markers.py:45-52`); Marker entstehen aus Review-Entscheidungen und Sprecherzuordnung, nicht aus der Bewertung.
- **Vorlage im Spike:** Stellen in `omissions.silence` (`scripts/spike/omissions.py:366-387`), Zuordnung zu Passagen in `Rated.passages` und `place` (`scripts/spike/hint.py:114-125`, `:193-205`), Stichprobe in `draw`/`write_sample`/`print_sampled` (`:430-538`). `hint.rated` bewertet im Speicher über `assign_speakers` und `uncertainty.assess` (`:147-184`): Sobald die Referenz Sprachbereiche trägt, enthielte die Basis des Spikes den neuen Grund.
- **Tests:** Helfer `diarized()`, `transcript()`, `passage()`, `words()` in `tests/test_uncertainty.py:47-86`, auch von `test_working`, `test_report`, `test_export` genutzt. `:298-313` prüft das ganze `missing`-Tupel, `:557-567` die Liste der alten Versionen. Rohläufe nur in `tests/test_diarization.py:61-70`.
- **Messstand** (`docs/spikes/TOOL-107-sprache-ohne-woerter.md`): `norm`, Seeds 1–3, Stellen ab 2 s: 34,3 und 52,3 Stellen je Segment, 8,7 und 11,3 neu markierte Passagen, 0,3 und 0,4 Punkte; an A bis K 69,0 statt 49,0 Auslassungen an einer gezeigten Stelle. Mit gekappter Wortlänge 77,0 bei 0,3 und 0,5 Punkten, ohne eigene Hörstichprobe.

## Entscheidungen

- **Sprachbereiche ins Referenzformat** (Entscheidung der Projektverantwortlichen vom 28.11.2026): `diarization.speech`, die Vereinigung aller Turns als sortierte, getrennte Bereiche ohne Labels. Die Bewertung bleibt eine reine Funktion aus Referenz, Hinweisen und Schwellen. Referenzformat 4; 1 bis 3 bleiben lesbar und haben `speech = None`.
- **Regelname `wordless_speech`, eigene Familie `speech`.** Nicht `speaker`: Eine Referenz im Format 3 hat Sprecherdaten, aber keine Sprachbereiche; unter `speaker` bliebe das unsichtbar. `speech` steht unter `missing`, wenn die Diarisierung fehlt oder keine Sprachbereiche trägt. Reihenfolge der Familien: nach `speaker`, vor `hints`.
- **Eine Schwelle `wordless_speech_ms`, Default 2000, keine Brücke.** Eine Stelle liegt immer in einer einzigen Pause zwischen zwei Wörtern; eine Brücke bis zur Mindestlänge schließt nie eine Pause, die eine Stelle tragen kann (Spike, Abschnitt Segment). Die Brücke von 1 s wäre eine Einstellung ohne Wirkung. Chunk 3 prüft, dass die Stellen dieselben sind wie im Spike mit Brücke.
- **Stelle zwischen zwei Passagen: Grund an beiden.** So ist gemessen (0,3 und 0,4 Punkte), und die fehlende Sprache kann zu beiden gehören. Berührt die Stelle Passagen, steht der Grund an diesen.
- **Inhalt des Grundes:** ein Grund je Passage; `value` ist die längste zugeordnete Stelle in ms, `threshold` die Schwelle. `words` nennt je Stelle das Wort der Passage direkt nach der Stelle, bei einer Stelle hinter dem letzten Wort dieses letzte Wort (wie `gap` das Wort nach der Pause nennt). Passagen ohne Zeiten bekommen den Grund nicht; ihr `word_times` fehlt schon.
- **Die Stellen werden einmal je Segment berechnet,** in `assess`, über alle Wörter der Referenz, und dem `_Rater` je Passage übergeben. Die Bereichsrechnung (vereinigen, abziehen) kommt als kleiner Helfer nach `uncertainty.py`; `_Overlaps` bleibt.
- **Bewertungsformat 3,** einmal für das ganze Ticket: neue Regel, neue Familie, neue Schwelle, bei Go in Chunk 5 eine zweite Schwelle. `candidates.json` behält Version 1: alte Dateien bleiben lesbar, neue entstehen ohnehin aus der Bewertung.
- **`status` meldet fehlende Sprachbereiche** als „speech ranges missing“ neben „cut outdated“, damit der einmalige Lauf von `transcript diarize` an vorhandenen Sitzungen nicht vergessen wird.
- **Contract: nur als Grund, kein Marker in diesem Ticket.** Der Grund erreicht Narrata über `confidence_tier`. Ein `gap`-Marker bräuchte keinen Schemawechsel, aber einen neuen Weg von der Bewertung in den Export und eine Absprache, was `at` für Narrata heißt; das ist ein eigenes Ticket.
- **Der Spike behält seine Basis:** `hint.rated` bewertet die Basis ohne Sprachbereiche (`speech = None`) und daneben mit; so bleibt „bisher `confident`“ vergleichbar, und die Produktionsregel wird gegen die Spike-Rechnung gezählt.
- **Gekappte Wortlänge** (Entscheidung vom 28.11.2026: in diesem Ticket, letzter Chunk). Vorab festgelegt: je Sitzung 10 Stellen aus `norm#1`, gezogen nur aus Stellen, die erst mit Kappung auf 1 s entstehen und kein Fenster A bis K berühren. Go, wenn an mindestens der Hälfte der beantworteten Stellen Sprache fehlt (mindestens 2 getippte Wörter ausgelassen, wie in TOOL-107) und der Zuwachs an markierter Zeit je Sitzung unter 2 Punkten bleibt. Bei Go Schwelle `wordless_word_cap_ms`, Default 1000; bei No-Go kommt kein Feld dazu.

## Daten-Check

- Referenzformat: *handled* — `speech` enthält nur Zeiten in ms, keine Labels, keinen Text; die Datei liegt unter `work/`.
- Bewertungsdatei, Review-CSV, Konsole: *handled* — Regelname, Dauer und Schwelle; `transcript assess` zeigt weiter nur Zahlen je Stufe.
- Fehlermeldungen: *handled* — ein ungültiges `speech` nennt Datei und Feld (`jsonfile`-Helfer), keine Werte.
- Fixtures: *handled* — Tests bauen Zeiten im Speicher (`tests/test_uncertainty.py`-Helfer), nichts aus echten Sitzungen.
- Stichprobe: *handled* — die Datei liegt unter `work/<s>/review/calibration/` im Hauptcheckout und wird nie ersetzt; die Konsole zeigt Nummer und Zeitfenster.
- Messdokument: *handled* — nur Kennzahlen, Sitzungen heißen „Pilotsitzung“ und „zweite Sitzung“; vor dem Commit `grep` auf Sitzungsschlüssel, Gruppenname und Personennamen.

## Contract-Check

- Schema IOA-1214: *N/A*, weil kein Feld dazukommt; `confidence_tier` behält seine drei Werte.
- `pipeline.thresholds`: *handled* — offenes Objekt, die neue Schwelle erscheint dort von selbst; ein Test im Export hält fest, dass das Ergebnis weiter gegen das Schema gilt.
- Marker `gap`: *handled* — in diesem Ticket nicht gesetzt, Folge-Ticket TOOL-117.
- Änderung in Narrata: *N/A*, weil IOA-1326 Passagen nach `confidence_tier` auswählt; Kommentar dort beim Abschluss.

## Resume-Check

- Abbruch: *N/A*, weil `assess` ohne Modell in Sekunden läuft und je Segment atomar schreibt.
- Fertige Arbeit: *handled* — `transcript diarize` an einer vorhandenen Sitzung verwendet den gespeicherten Lauf wieder, lädt kein Modell und ergänzt nur `speech`; Passagen und `processed_at` bleiben, Hinweise und Review-Entscheidungen gelten weiter. Ein Test hält das fest.
- Gleiches Modell und Snapshot: *N/A*, weil kein Modell beteiligt ist; die Bewertung prüft die Hinweise wie bisher gegen `processed_at`.

## Dependency-Check

- Neues Paket oder Modell: *N/A*, weil nur vorhandene Daten gelesen werden.

## Format-Check

- Referenzformat 3 → 4: *handled* — `READABLE_FORMAT_VERSIONS` 1 bis 4; ältere Dateien laden mit `speech = None`, der Grund steht dann unter `missing`; `transcript diarize` hebt sie an. `docs/referenzformat.md` beschreibt Feld und Version.
- Bewertungsformat 2 → 3: *handled* — alte Dateien werden abgewiesen („run transcript assess again“), `status` zeigt „rating outdated“; `transcript assess` schreibt sie neu. README nennt die Version.
- `candidates.json` (Version 1): *handled* — bleibt; alte Dateien enthalten nur bekannte Regeln und bleiben lesbar.
- Rohdatei der Diarisierung (Version 1): *N/A*, weil sie unverändert bleibt.
- Review-Entscheidungen, Arbeitsfassung: *N/A*, weil sie an `processed_at` hängen, das sich nicht ändert.

## Chunks

### Chunk 1 — Sprachbereiche im Referenzformat

- Dateien: `src/transcript/reference.py`, `src/transcript/diarization/__init__.py`, `src/transcript/status.py`, `docs/referenzformat.md`, `tests/test_reference.py`, `tests/test_diarization.py`, `tests/test_status.py`
- Änderung:
  - `Diarization.speech`: Bereiche mit `start_ms`/`end_ms`, sortiert und getrennt, oder `None` (unbekannt); geprüft in `__post_init__`. `to_json`/`_diarization` schreiben und lesen das Feld, `REFERENCE_FORMAT_VERSION = 4`.
  - `diarization.speech(turns)`: Vereinigung aller Turns; `assign_speakers` trägt sie ein.
  - `status`: „speech ranges missing“ für Segmente mit Diarisierung ohne `speech`.
  - Doku: Feld, Version 4, einmaliges `transcript diarize` an vorhandenen Sitzungen.
- Verify: `scripts/check` (im Worktree: `ruff` und `unittest` aus dem `.venv` des Hauptcheckouts mit `PYTHONPATH=src`)
- AC: Eine Referenz im Format 3 lädt mit `speech = None`; nach `assign_speakers` mit demselben Lauf trägt sie `speech`, Passagen und `processed_at` sind gleich; überlappende und aneinanderstoßende Turns ergeben einen Bereich; der Rundlauf über JSON erhält das Feld.

### Chunk 2 — Grund `wordless_speech`

- Dateien: `src/transcript/uncertainty.py`, `src/transcript/config.py`, `config/example.yaml`, `README.md`, `tests/test_uncertainty.py`, `tests/test_config.py`, `tests/test_export.py`; je nach Fixture `tests/test_smoke.py`, `tests/test_candidates.py`, `tests/test_review_sheet.py`
- Änderung:
  - `Rule` um `wordless_speech`, `Family` um `speech`, `UNCERTAINTY_FORMAT_VERSION = 3`.
  - Stellen je Segment: Sprachbereiche minus Wortzeiten, ab `wordless_speech_ms`; Zuordnung zu Passagen wie `hint.Rated.passages`. `_Rater` bekommt die Stellen je Passage und prüft die Familie `speech`.
  - `UncertaintyThresholds.wordless_speech_ms = 2000`, Spec „whole“ 100 bis 60000.
  - Test-Helfer `diarized()` setzt `speech=()`, damit vorhandene Tests ihre Aussage behalten.
  - README: Zeile in der Regeltabelle, `speech` in der Liste unter `missing`, Version 3, Konfigurationszeile; `example.yaml` mit Kommentar.
- Verify: `scripts/check`
- AC: Stelle in einer Pause einer Passage, Stelle zwischen zwei Passagen (Grund an beiden), Stelle unter der Schwelle (kein Grund), Passage ohne Zeiten (kein Grund); ohne Diarisierung und bei `speech = None` steht `speech` unter `missing` und kein Grund entsteht; `gap`, `sparse` und alle anderen Gründe derselben Fixtures bleiben gleich; Wert und Schwelle stehen in Datei und Review-CSV; der Export gilt gegen das Schema; eine Datei im Format 2 wird abgewiesen.

### Chunk 3 — Messung gegen den Spike

- Dateien: `scripts/spike/hint.py`, `scripts/spike/README.md`, `docs/spikes/TOOL-116-hinweis-in-der-bewertung.md` (neu)
- Änderung:
  - `hint.rated`: Basis ohne Sprachbereiche, daneben die Bewertung mit dem Grund. Kontrolle je Lauf: Stellen der Produktionsregel gegen `omissions.silence` mit Brücke (Zahl und Zeit), neu markierte Passagen und Zuwachs an markierter Zeit aus der Produktionsbewertung gegen die Spike-Rechnung.
  - Läufe an beiden Sitzungen, `norm`, Seeds 1–3, A bis K, aus dem Worktree mit Scratch-Konfiguration (`paths.root` absolut auf den Hauptcheckout). Es wird nichts transkribiert und nichts unter `work/` geschrieben.
  - Dokument: Tabelle Spike gegen Umsetzung (Stellen, neu markierte Passagen, Zuwachs in Punkten, Auslassungen an einer gezeigten Stelle), jede Abweichung benannt.
- Verify: `scripts/check`; Zahl der Stellen je Seed 32 / 33 / 38 und 52 / 44 / 61 wie im Spike; `grep` im Dokument auf Sitzungsschlüssel, Gruppenname und Personennamen ohne Treffer.
- AC: Auslassungen an einer gezeigten Stelle (69,0 statt 49,0) und Zuwachs (0,3 und 0,4 Punkte) entsprechen dem Spike oder die Abweichung ist erklärt; Zuwachs je Sitzung höchstens 2 Punkte.

### Chunk 4 — Stichprobe für die gekappte Wortlänge

- Dateien: `scripts/spike/hint.py`, `scripts/spike/README.md`
- Änderung: `--sample N --capped` zieht Stellen, die nur mit Kappung entstehen (kein Überschnitt mit einer Stelle ohne Kappung, kein Fenster A bis K), mit festem Zufallswert, und schreibt `hint-sample-capped.txt`; `--sampled --capped` zählt sie. Ziehen von je 10 Stellen an beiden Sitzungen.
- Verify: `scripts/check`; die vorhandene `hint-sample.txt` beider Sitzungen ist unverändert.
- AC: Je Sitzung eine Datei mit 10 Fenstern unter `review/calibration/`; die Projektverantwortliche hat die Fensterliste. **Hier hält die Umsetzung an, bis abgetippt ist.**

### Chunk 5 — Entscheidung zur Kappung

- Voraussetzung: beide Stichproben abgetippt.
- Dateien: `docs/spikes/TOOL-116-hinweis-in-der-bewertung.md`; bei Go zusätzlich `src/transcript/uncertainty.py`, `src/transcript/config.py`, `config/example.yaml`, `README.md`, `tests/test_uncertainty.py`, `tests/test_config.py`, `scripts/spike/hint.py`
- Änderung: Auszählung mit `--sampled --capped`, Entscheidung nach der Regel oben mit Datum im Dokument. Bei Go `wordless_word_cap_ms = 1000` (ein Wort zählt für die Stellen höchstens so lang), Messung aus Chunk 3 mit Kappung wiederholt (erwartet 77,0 und 0,3 / 0,5 Punkte). Bei No-Go bleibt die Regel ohne Kappung.
- Verify: `scripts/check`; `grep` wie in Chunk 3.
- AC: Entscheidung dokumentiert; bei Go stimmen Default, README und Messung überein, und der Zuwachs bleibt je Sitzung unter 2 Punkten.

## Folge-Tickets

- Stelle „Sprache ohne Wörter“ als `gap`-Marker im Export (Weg von der Bewertung in den Export, Bedeutung von `at` mit IOA-1214 klären) — TOOL-117.
- Neuer Grund für das Review in Narrata sichtbar nur als `confidence_tier` — IOA-1326, Kommentar beim Abschluss.
- Ergebnis für den Reflexionspunkt M9 — TOOL-100, Kommentar beim Abschluss.
- Vorhandene Sitzungen im Hauptcheckout einmal mit `transcript diarize` anheben — [kein Ticket: ein Befehl je Sitzung nach dem Merge, `status` weist darauf hin].
- `status` erkennt geänderte Schwellen nicht als veraltete Bewertung (schon in TOOL-99 notiert) — [kein Ticket: unverändert, betrifft alle Schwellen und nicht dieses Ticket].
- Zeile für TOOL-116 in `docs/transcript-roadmap.py` — [kein Ticket: kommt mit `/close-ticket`].

## Chunk-Tabelle

| Chunk | Scope | Clear context after? |
| --- | --- | --- |
| 1 | `diarization.speech`, Referenzformat 4, `status`, Doku | no |
| 2 | Grund `wordless_speech`, Familie `speech`, Schwelle, Bewertungsformat 3 | yes |
| 3 | Kontrolle in `hint.py`, Messung an A bis K, Dokument | no |
| 4 | Stichprobe der zusätzlichen Stellen mit Kappung, dann Halt | yes |
| 5 | Auszählung, Entscheidung, bei Go zweite Schwelle | no |
