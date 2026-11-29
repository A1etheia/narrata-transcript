# narrata-transcript

Lokale Pipeline, die Aufnahmen von Rollenspielsitzungen in strukturierte Transkripte für [Narrata](https://github.com/A1etheia/ios-archiv) überführen soll.

**Aktueller Stand: V0.1, im Pilot erprobt.** `transcript process` verarbeitet eine Sitzung von der Aufnahme bis zum JSON-Export für Narrata, mit Review und Sprecherzuordnung als manuellen Schritten dazwischen. Die erste reale Sitzung lief vollständig durch und wurde in Narrata importiert ([Pilotbericht](docs/pilot/TOOL-58-erste-session.md)). Wie eine Sitzung Schritt für Schritt abläuft, steht in [`docs/ablauf.md`](docs/ablauf.md). Dieses README ist die Referenz zu den einzelnen Befehlen.

## Zielarchitektur

Die Pipeline soll vollständig lokal laufen:

1. Audio vorbereiten (MP4, M4A, MP3, WAV)
2. Lokale Transkription mit Sprechertrennung
3. Domänenwissen aus Narrata einbeziehen
4. Unsichere Stellen bewerten, gezielter manueller Review, Sprecherzuordnung
5. Strukturierter JSON-Export für den Import in Narrata

Der JSON-Contract ist die einzige Kopplung zu Narrata. Sein Schema liegt in `ios-archiv`.

## Voraussetzungen

- Python 3.10 oder neuer
- Unter Ubuntu das Paket `python3-venv`
- `ffmpeg` und `ffprobe` im `PATH`; unter Ubuntu/WSL beide über `sudo apt install ffmpeg`. Dasselbe Paket bringt `ffplay` mit, das nur `transcript speakers --assign` zum Abspielen von Hörproben braucht.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp config/example.yaml config/config.yaml
transcript doctor
```

`transcript doctor` prüft die Umgebung, siehe [Preflight](#preflight).

**Ohne aktivierte venv** läuft `.venv/bin/transcript` direkt. Verlinkt, etwa mit `ln -s "$PWD/.venv/bin/transcript" ~/.local/bin/transcript`, läuft es aus jedem Verzeichnis. Die Standard-Konfiguration `config/config.yaml`, `.env` und ein relativer `paths.root` gelten immer ab dem Projektordner, egal, wo der Aufruf startet. Relative Pfadangaben in Argumenten wie `--config` oder `--from-file` gelten wie üblich ab dem aktuellen Verzeichnis.

## Preflight

```bash
transcript doctor                    # Umgebung: Werkzeuge, Konfiguration, Modelle
transcript doctor beispielgruppe/042 # zusätzlich die Session
```

Vor einem langen Lauf prüft `transcript doctor`, ob alles bereitsteht. Ohne Session prüft der Befehl `ffmpeg` und `ffprobe` (Version und Pfad), ob `ffplay` für Hörproben da ist (fehlt es, ist das nur eine Warnung; der Preflight von `process` prüft es nicht), die Konfiguration, das ASR-Modell im lokalen Cache samt Gerät und das Diarisierungsmodell. Läuft die Spracherkennung auf der GPU, prüft er außerdem, ob sich cuBLAS laden lässt (siehe [Spracherkennung](#spracherkennung)); lässt es sich nicht laden, ist das ein Fehler, auch bei `asr.device: auto`, weil die Pipeline dann nicht auf die CPU ausweicht. Die Modelle werden dabei nicht geladen. Mit Session kommen hinzu:

- die Aufnahmen in `input/`, jede per ffprobe geprüft
- ob `work/` und `output/` beschreibbar sind
- Platz für die Arbeits-WAVs, solange sie fehlen; mit `asr.level_filter: loudnorm` (Default) das Doppelte, und ob ffmpeg den Filter `loudnorm` kennt
- der gespeicherte Narrata-Kontext oder, wenn er fehlt, `narrata.url`, `narrata.groups` und ein Token (ohne Netzwerkaufruf)
- ob der Wissens-Snapshot gültig und aktuell ist
- ob `audio.json`, Manifest und gespeicherte Transkripte zueinander und zu den Aufnahmen passen; `audio.json` wird nur über Dateiname und Größe verglichen

Jede Prüfung meldet `ok`, `warning` oder `error`, und alle laufen durch, auch nach einem Fehler. Fehler blockieren den Start, Warnungen nicht. Warnungen gibt es etwa bei einem CPU-Lauf trotz `asr.device: auto`, bei fehlendem oder veraltetem Snapshot, bei fehlender Einwilligungsnotiz und bei Segmenten, die `transcribe` neu transkribieren würde (dieselbe Regel wie beim Wiederverwenden). Die `ok`-Zeilen und `preflight ok: …` gehen auf stdout, Warnungen, Fehler und `preflight failed: …` auf stderr. Exit-Code 0 heißt: nichts hält den Lauf auf, auch mit Warnungen. Exit-Code 2 heißt: mindestens ein Fehler.

Der Preflight schreibt nichts und legt keine Verzeichnisse an. Er braucht weder ein Alttranskript noch, bei gespeichertem Kontext, ein Token. Die Ausgabe nennt Pfade, Zähler und Modelle, nie Teilnehmende, Glossar oder Transkripttext.

## Eine Sitzung in einem Befehl

```bash
transcript process beispielgruppe/042            # erster Lauf: hält zum Ausfüllen an
transcript process beispielgruppe/042            # zweiter Lauf: liest ein, bis zum Bericht
transcript process beispielgruppe/042 --redo transcribe
```

`transcript process` ruft die Einzelbefehle der folgenden Abschnitte der Reihe nach auf: `doctor`, `extract`, `context`, `snapshot`, `manifest`, `transcribe` (mit Diarisierung und Bewertung), Review, `speakers`, `working`, `export`, `txt`, `docx`, `report`. Jeder Schritt gibt aus, was sein Befehl ausgibt. Die Einzelbefehle bleiben unverändert nutzbar, und `process` kennt keine eigene Fachlogik.

- **Wiederverwenden:** `extract`, `context` und `manifest` werden übersprungen, wenn ihr Ergebnis schon da ist. `context` fragt Narrata also nur beim ersten Lauf. `snapshot` und `transcribe` verwenden selbst wieder, was passt. Alles ab `working` läuft jedes Mal neu.
- **Neu ausführen:** `--redo extract|context|snapshot|manifest|transcribe` erzwingt diesen Schritt (`snapshot --refresh`, `transcribe --force`) und lässt alle späteren laufen, auch die übersprungenen.
- **Anhalten:** Fehlt das Review-Sheet und gibt es offene Kandidaten, schreibt `process` es. Fehlt `speakers/assignment.json`, schreibt es die Vorlage samt Hörproben. Danach hält es an und nennt die Dateien; für die Sprecher nennt es `transcript speakers <gruppe>/<ordinal> --assign`. Der nächste Lauf liest beides ein und läuft weiter. Was dann noch offen ist, bleibt offen und steht im Bericht als Lücke (`open_passages`, `open_speakers`). Ein Export ohne Zuordnung ist also möglich, gilt aber als unvollständig.
- **Abbrechen:** Ein Fehler hält den Lauf am betroffenen Schritt an, mit `process: stopped at <schritt> (exit <n>)`. Das gilt auch für ein gescheitertes oder offenes Segment in `transcribe` und für nicht anwendbare Einträge in der Zuordnung.
- **Nicht still neu transkribieren:** `process` ruft den Preflight streng auf. Würde `transcribe` fertige Segmente neu machen, weil Modell, Einstellungen, Snapshot, Keywords oder Sprache abweichen, ist das ein Fehler statt einer Warnung, und der Lauf startet nicht. Die Meldung nennt die Segmente und `--redo transcribe`. Mit `--redo` gilt der Lauf als ausdrücklich gewollte Neuverarbeitung, der Preflight warnt dann nur.
- **Nur ein Lauf je Sitzung:** Nach dem Preflight legt `process` die Datei `work/<gruppe>/<ordinal>/process.lock` mit seiner Prozess-ID an und entfernt sie am Ende. Läuft der Prozess dieser ID noch, bricht ein zweiter Lauf mit Exit-Code 2 ab. Nach einem Abbruch (Ctrl-C, Absturz) bleibt die Datei liegen. `transcript status` meldet die Sitzung dann als `interrupted`, und der nächste Lauf ersetzt die Datei und macht weiter.
- **Protokoll:** Jeder Befehl mit Session hängt seine Log-Zeilen mit Zeitstempel an `work/<gruppe>/<ordinal>/pipeline.log` an, sobald es das Verzeichnis gibt, also auch die fehlgeschlagenen Versuche aus `transcribe`. `process` schreibt dazu jeden Schritt mit Exit-Code, die Abschlusszeile, Halt und Abbruch. Gelesen wird die Datei nur von Menschen; Transkripttext, Keywords und Labels stehen nicht darin.
- **Optionen:** `--consent` und `--num-speakers` gehen an `manifest` und `transcribe`. Ein anderer Audiostream braucht vorher `transcript extract --stream`.
- **Exit-Code:** `0` fertig und ohne Lücken, `1` fertig mit Lücken oder abgebrochen bei unvollständigem Schritt, `2` Fehler, `3` angehalten für die manuellen Schritte. Die Abschlusszeile nennt jeden Schritt mit `ran`, `reused`, `incomplete`, `halted` oder `failed`.

## Status einer Sitzung

```bash
transcript status beispielgruppe/042 # jeder Schritt und wie es weitergeht
transcript status                    # eine Zeile je Sitzung unter input/
```

`transcript status` zeigt, was von einer Sitzung erledigt ist und was fehlt. Abgeleitet wird das nur aus den Dateien unter `input/`, `work/` und `output/`, mit denselben Ladern und Prüfungen wie in den Schritten selbst. Eine Statusdatei gibt es nicht. Der Befehl schreibt nichts, ruft kein Netz und lädt kein Modell. Ob das konfigurierte Modell noch zu den gespeicherten Transkripten passt, prüft `transcript doctor`.

Jeder Schritt mit eigener Datei bekommt einen Status:

- `pending`: noch nicht gelaufen
- `done`: erledigt und aktuell
- `partial`: erledigt, aber mit Lücken, etwa offene Review-Kandidaten, offene Sprecher-Labels oder fehlende Segmente
- `waiting`: wartet auf eine Person, also auf ein unberührtes oder noch nicht eingelesenes Review-Sheet oder auf eine unberührte Zuordnungsvorlage
- `failed`: gescheitert, etwa ein Segment in `transcribe` oder ein nicht anwendbarer Eintrag in der Zuordnung
- `stale`: vorhanden, aber veraltet oder inkonsistent; zählt nie als erledigt

Als veraltet gilt zum Beispiel ein Transkript, das `transcribe` wegen eines anderen Snapshots, anderer Keywords oder einer anderen Sprache neu machen würde. Ab `working` ist jede Datei `stale`, die nicht mehr genau dem entspricht, was die aktuellen Eingaben ergeben, auch nach einer Änderung von Hand.

Die Schlusszeile nennt den Gesamtstatus, den letzten erledigten Schritt und den Befehl zum Fortsetzen, bei veralteten Ergebnissen mit `--redo <schritt>`. Der Gesamtstatus ist, in dieser Rangfolge: `running` (ein `process` läuft gerade), `failed`, `waiting_for_review`, `interrupted` (ein abgebrochener `process` hat seine Lock-Datei hinterlassen), `open` (ein Schritt fehlt oder ist veraltet), `partial` (alles aktuell, aber mit Lücken), `complete`. Sind alle Schritte `pending` und gibt es keine Lock-Datei, lautet er `not_started`.

Die Ausgabe nennt Schritte, Zähler, Segmentnummern, Lückencodes und Pfade, nie Teilnehmende, Labels, Glossar oder Transkripttext. Exit-Code `0`, oder `2` bei einem ungültigen Session-Key oder einer fehlerhaften Konfiguration.

## Audiospur extrahieren

```bash
transcript extract beispielgruppe/042            # erster Audiostream
transcript extract beispielgruppe/042 --stream 1 # zweiter Audiostream
```

Der Befehl liest alle Aufnahmen in `input/<gruppe>/<ordinal>/` (versteckte Dateien und `:Zone.Identifier` zählen nicht). Eine Sitzung darf aus mehreren Aufnahmen bestehen, etwa wenn das Gerät nach fünf Stunden eine neue Datei beginnt. Jede Aufnahme wird ein Segment. Die Reihenfolge der Segmente ist die Sortierung der Dateinamen; der Befehl gibt sie aus, und wer eine andere will, benennt die Dateien um (`… 1.m4a`, `… 2.m4a`). Geht eine Sitzung über Mitternacht, trägt der zweite Teil oft das Datum des Folgetags; das Datumspräfix sortiert trotzdem richtig, und als Sitzungsdatum gilt allein `session_date` aus Narrata. Welches Format vorliegt, entscheidet ffprobe, nicht die Dateiendung. Angenommen werden MP4, M4A, MP3 und WAV; bei MP4 wird nur die Audiospur gelesen, das Bild nie dekodiert. Hat eine Datei mehrere Audiostreams, gilt ohne `--stream` der erste, und zwar für alle Aufnahmen der Sitzung.

Ergebnis ist pro Aufnahme ein `work/<gruppe>/<ordinal>/audio/segment-NN.wav` im Arbeitsformat aus `audio.*` (Default 16 kHz mono, 16 bit PCM) und daneben `audio.json` (`format_version: 2`). Sie enthält das Arbeitsformat, die Versionen von ffmpeg und ffprobe und je Segment Quelle, Größe, SHA-256, Container, alle Audiostreams, den gewählten Stream, die Quelldauer und die exakte Länge in Frames. Ein erneuter Lauf ersetzt alle Dateien erst, wenn jede Aufnahme extrahiert ist; Segmente eines früheren Laufs, die es nicht mehr gibt, werden entfernt. Bricht er ab, bleibt der alte Stand. Die Originalaufnahmen werden nur gelesen.

Abgelehnt werden mit Exit-Code 2 und einer Meldung, die die Datei nennt: Dateien, die ffprobe nicht lesen kann (beschädigt oder kein Medienformat), andere Container, Dateien ohne Audiostream oder ohne Dauer und Extraktionen, deren Dauer um mehr als 0,5 s von der Angabe der Aufnahme abweicht. Das Log auf stderr enthält Werkzeugversionen, Container, Codec und Dauern, keine Dateinamen.

## Narrata-Kontext

```bash
transcript context beispielgruppe/042                          # von Narrata holen
transcript context beispielgruppe/042 --from-file kontext.json # gespeicherte Antwort übernehmen
```

Der Befehl holt den Transkriptionskontext einer Sitzung vom Narrata-Endpoint `GET /api/groups/{gruppe}/play-sessions/{ordinal}/transcription-context` (IOA-1215, Contract in `ios-archiv` unter `docs/transcripts.md`, „Transkriptionskontext“). Der Kontext enthält Sitzungsdaten, Teilnehmende mit Spielfiguren und ein nach Relevanz gestuftes Glossar. Die Antwort wird unverändert unter `work/<gruppe>/<ordinal>/narrata/transcription-context.json` gespeichert, daraus lesen alle späteren Schritte. Die Konsole zeigt nur `play_session_id`, Datum, Contract-Version und Zähler, keine Namen.

**Einrichtung.** In `config/config.yaml` stehen `narrata.url` (Basis-URL des Narrata-Hosts) und unter `narrata.groups` die Gruppen-ID je Gruppen-Slug, denn der Endpoint adressiert Gruppen über die ID. Der Token ist der Pipeline-Token der Runde ([IOA-1251](https://alethe1a.atlassian.net/browse/IOA-1251)). Die aktive Spielleitung erzeugt ihn in Narrata unter Profil → Aktive Sitzungen → *Pipeline-Token erstellen*. Er gilt 90 Tage und öffnet nur den Kontextabruf dieser einen Runde. Ein neu erzeugter Token ersetzt den alten. Jede Runde hat eine eigene Variable, `NARRATA_TOKEN_` plus den Gruppen-Slug in Großbuchstaben, `-` wird `_` (`beispielgruppe` → `NARRATA_TOKEN_BEISPIELGRUPPE`). Sie gehört in `.env` (Vorlage `cp .env.example .env`) oder in die Umgebung, die Vorrang hat. Den früheren `NARRATA_TOKEN` liest die Pipeline nicht mehr. Ist er noch gesetzt, nennt die Fehlermeldung den neuen Namen.

**Datei statt Netz.** `--from-file` übernimmt eine gespeicherte Antwort desselben Formats, ohne `narrata.url` und ohne Token. Beide Wege laufen durch dieselbe Prüfung.

**Prüfung.** Akzeptiert wird jede `contract_version` `1.x`, das Ordinal muss zum Session-Schlüssel passen. Auch die Teilnehmenden werden geprüft: Jeder Eintrag braucht `user_id`, `display_name`, `role` (`gm` oder `player`) und `is_former`, IDs dürfen sich nicht wiederholen. Spielfiguren (`characters`) und ihre Aliase dürfen fehlen, etwa bei einer Spielleitung ohne Figur. Fehlermeldungen nennen nur Position und Feld (`participants[2].role`), nie einen Namen. Was die Prüfung nicht besteht, wird nicht gespeichert, eine vorhandene Datei bleibt dann unverändert. Auch `manifest` und `transcribe` prüfen die Version und brechen vor der Spracherkennung ab. Fehler enden mit Exit-Code 2 und nennen die Ursache: 401 heißt, der Token ist abgelaufen oder widerrufen, also neu erzeugen. 404 heißt falsche Runde (Token einer anderen Gruppe oder falscher Eintrag in `narrata.groups`), unbekannte Sitzung, oder die Spielleitung, die den Token erzeugt hat, ist nicht mehr aktiv. Umleitungen werden nicht verfolgt, damit der Token nicht an ein anderes Ziel geht. Ein erneuter Abruf ersetzt die Datei, ein vorhandener [Wissens-Snapshot](#wissens-snapshot) bleibt dabei unverändert. Weicht der neue Kontext von ihm ab, warnt der Befehl.

**Abrufparameter.** Jeder Abruf sendet `n` (`narrata.recent_sessions`, Default 3) und `archive_limit` (`narrata.archive_limit`, Default 500) ausdrücklich mit, das Ergebnis hängt also nicht an Server-Defaults.

**Teilnehmende.** Der Wissens-Snapshot (TOOL-41) liest die Teilnehmenden über `transcript.narrata.read_participants`, die Sprecherzuordnung (TOOL-68) nimmt sie aus dem Snapshot: Narrata-User-ID, Anzeigename, Rolle, `is_former`, die Anwesenheit und die Spielfiguren mit Archiv-ID, Name und Aliasen, in der Reihenfolge aus Narrata und mit Datei, Contract-Version und `play_session_id` als Herkunft. Ehemalige Mitglieder sind enthalten. Die Anwesenheit (`present`) trägt die Spielleitung in Narrata pro Sitzung ein, geliefert ab Kontext 1.3 (IOA-1271, TOOL-79): `true` anwesend, `false` abwesend, `null` unbekannt. Ein älterer Kontext ohne das Feld gilt als unbekannt. Der Snapshot hält nur `true` und `false`; eine unbekannte Anwesenheit lässt er aus, damit ein Kontext ohne Anwesenheit dieselbe `snapshot_id` behält. Ab Kontext 1.5 (IOA-1342, TOOL-106) kann die Spielleitung pro Sitzung eine Rolle (`session_role`) und eine gespielte Figur (`session_character`) festhalten, etwa wer an dem Abend leitete oder welche von zwei Figuren jemand führte. Ist ein Feld `null` oder fehlt, gelten die gruppenweite `role` bzw. `characters`. Die Figur des Abends darf eine sein, die in `characters` nicht (mehr) steht. Der Snapshot hält beide Felder nur, wenn sie gesetzt sind, aus demselben Grund wie bei `present`. Die Konsole zeigt nur Zähler: Teilnehmende, davon Spielleitung (nach der Rolle des Abends), ehemalig, anwesend und abwesend, und Spielfiguren; trägt jemand eine Rolle oder Figur des Abends, außerdem deren Zahl (`2 session role(s), 1 session character(s)`).

**Glossar.** Eigennamen und Begriffe kommen aus dem Welt-Archiv in Narrata, eine eigene Glossardatei gibt es nicht. `transcript.narrata.read_glossary` liest jeden Eintrag mit Typ (`place`, `person`, `artifact`, `organisation`, `event`, `lore`), Archiv-ID, Name, Aliassen, bekannten ASR-Hörfehlern (`asr_variants`), Kurzbeschreibung und Relevanzstufe (`pc`, `session`, `recent`, `archive`), in der Reihenfolge aus Narrata und mit Datei, Contract-Version und `play_session_id` als Herkunft. Dazu kommen die Archiv-Kappung (`glossary_meta`) und die Hörfehler, die mehrere Einträge teilen (`asr_ambiguities`, ab Contract 1.1). Die Prüfung beim Speichern verlangt Typ, ID, Name und Relevanz, eindeutige Paare aus Typ und ID und Mehrdeutigkeiten, die auf mindestens zwei ausgelieferte Einträge zeigen. Ein unbekannter Typ oder eine unbekannte Stufe bricht mit dem Hinweis ab, narrata-transcript zu aktualisieren. `transcript.glossary.GlossaryIndex` findet Einträge über Name, Alias oder Hörfehler, unabhängig von Groß-/Kleinschreibung, Unicode-Normalform und Leerraum. Teilen sich mehrere Einträge einen Begriff, kommen alle zurück, eine Auswahl trifft erst das Review. `transcript.glossary.keyword_terms` liefert Namen und Aliasse als Kandidaten für ASR-Hinweise, ohne Hörfehler und ohne Dubletten. Welche Einträge ein Lauf als Keywords nutzt, legt der [Wissens-Snapshot](#wissens-snapshot) fest, die Kappung auf das Token-Budget des Backends kommt mit TOOL-44. Die Konsole zeigt Einträge je Stufe, die Archiv-Kappung und die Zahl der Mehrdeutigkeiten, keine Namen.

**Freie Sitzungsbegriffe.** Ab Contract 1.4 liefert Narrata `session_terms`: Namen, die die Pflegenden vor einer Sitzung eintragen, weil das Welt-Archiv sie noch nicht kennt, etwa eine neue NSC (IOA-1279). Jeder Begriff hat nur die Schreibweise und optional bekannte Hörfehler (`asr_variants`), keine Archiv-ID und keine Stufe. Ein 1.3-Server ohne den Schlüssel bleibt gültig, die Liste ist dann leer. Die Prüfung verlangt einen nicht leeren Begriff und Hörfehler als Text; Fehlermeldungen nennen nur die Position (`session_terms[2].term`). In der Pipeline werden die Begriffe zu Einträgen vom Typ `session_term` in der Stufe `session`, direkt hinter Narratas `session`-Einträgen und vor `recent` (`transcript.knowledge.knowledge_entries`), nummeriert nach ihrer Position. Was daraus folgt, steht unter [Keywords](#wissens-snapshot) und [Review-Hinweise](#review-hinweise). Die Konsole zeigt nur ihre Zahl (`2 session term(s)`).

## Wissens-Snapshot

```bash
transcript snapshot beispielgruppe/042            # bauen oder vorhandenen wiederverwenden
transcript snapshot beispielgruppe/042 --refresh  # bewusst neu bauen
```

Der Snapshot friert das Wissen einer Sitzung für alle weiteren Läufe ein: Teilnehmende mit Spielfiguren, das ganze Glossar, die Mehrdeutigkeiten (`asr_ambiguities`) und die Archiv-Kappung (`glossary_meta`). Er liegt unter `work/<gruppe>/<ordinal>/narrata/snapshot.json`, wird aus dem gespeicherten Narrata-Kontext gebaut und ist danach ohne diese Datei und ohne Narrata lesbar. Spätere Schritte lesen ihn über die [Wissensschnittstelle](#wissensschnittstelle), nie die Rohdatei.

**Relevanzregel.** Die Relevanz berechnet Narrata: Jeder Glossar-Eintrag trägt genau eine Stufe, die erste passende von `pc` (Spielfigur eines aktiven Teilnehmenden), `session` (mit der Sitzung oder ihren Abenteuern verknüpft), `recent` (in Tagebüchern der letzten `n` Sitzungen genannt) und `archive` (der Rest, gekappt). Die Regel steht in `ios-archiv` unter `docs/transcripts.md`, „Relevanz“. Der Snapshot übernimmt die Stufe als Relevanzgrund, die Pipeline rechnet sie nicht nach.

**Keywords.** Keyword-Kandidaten für die Spracherkennung sind alle `pc`-Einträge, dann `session`- und `recent`-Einträge in Narratas Reihenfolge, bis `knowledge.keyword_budget` für ihren Typ erreicht ist. `archive`-Einträge werden nie Keyword, bleiben aber für den späteren Abgleich im Snapshot. Jeder Eintrag ist im Snapshot mit `keyword` markiert. [Freie Sitzungsbegriffe](#narrata-kontext) sind wie `pc`-Einträge immer Keyword und zählen nicht gegen das Budget. Sie stehen hinter den `session`-Einträgen, kommen also vor `recent` an Whisper, und die Grenze von 223 Hotword-Tokens schneidet zuerst bei `recent` ab. Ihre Hörfehler werden wie alle Hörfehler nie Hotword. Die freien Begriffe stehen im Snapshot als eigener Block `session_terms`, ohne `keyword`-Flag. Ohne Begriffe fehlt der Block, ein unveränderter Kontext ergibt also denselben Snapshot wie vor Contract 1.4 und löst keine Neutranskription aus. Ein neuer Snapshot mit Begriffen hat eine neue Kennung und transkribiert die Segmente neu.

**Kennung und Aktualisierung.** `snapshot_id` ist ein sha256 über den Inhalt ohne Erstellzeitpunkt: Gleiches Wissen mit gleichem Budget ergibt dieselbe Kennung, jede Änderung eine neue. Ohne `--refresh` wird ein vorhandener Snapshot nur wiederverwendet. Hat sich der gespeicherte Kontext oder das Budget seitdem geändert, warnt der Befehl, ändert aber nichts. `--refresh` baut neu und nennt die vorige Kennung, wenn sich das Wissen geändert hat. Ein beschädigter oder von Hand veränderter Snapshot wird abgelehnt, `--refresh` baut ihn neu.

Die Konsole zeigt die kurze Kennung, Erstellzeitpunkt, Contract-Version und Zähler: Einträge je Stufe, Keywords je Typ gegen das Budget, freie Begriffe, Mehrdeutigkeiten. Namen erscheinen nie. Der Snapshot enthält Klarnamen und bleibt wie alles unter `work/` außerhalb des Repos.

**Diagnose.** Nach jedem Lauf prüft der Befehl das Wissen und schreibt das Ergebnis nach `work/<gruppe>/<ordinal>/narrata/diagnosis.json` (`format_version: 1`). Die Datei wird bei jedem Lauf ersetzt, auch wenn der Lauf abbricht.

- **Fehler.** Technisch unbrauchbare Daten (doppelte IDs, leere Pflichtfelder, unbekannte Typen, Mehrdeutigkeiten ohne gültiges Ziel, fehlende Herkunft im Snapshot) erkennt schon das Lesen. Der Snapshot wird dann weder gebaut noch genutzt. Der Befehl endet mit Exit-Code 2, und der Bericht enthält einen `error` (`unusable_knowledge`) mit der Meldung samt Datei und Feld.
- **Warnungen.** Mehrdeutige, aber nutzbare Einträge bleiben, wie Narrata sie liefert. Sie werden nur gemeldet, über den Exit-Code entscheiden sie nicht:

| Code | Bedeutung |
| --- | --- |
| `empty_term` | Alias oder Hörfehler ist leer |
| `shared_term` | mehrere Einträge teilen Name oder Alias |
| `ambiguous_asr_variant` | mehrere Einträge teilen einen Hörfehler, Narrata weist ihn in `asr_ambiguities` aus |
| `unreported_asr_variant` | wie oben, aber nicht in `asr_ambiguities` (Narrata vergleicht nur ohne Groß-/Kleinschreibung, hier auch Unicode-Form und Leerraum) |
| `stale_ambiguity` | ein Eintrag in `asr_ambiguities` trägt den Hörfehler gar nicht |
| `variant_shadows_term` | ein Hörfehler ist Name oder Alias eines anderen Eintrags |
| `unknown_character` | die Spielfigur einer aktiven teilnehmenden Person fehlt im Glossar |
| `character_not_pc` | ihr Glossar-Eintrag steht nicht in der Stufe `pc` |
| `orphan_pc` | ein `pc`-Eintrag gehört zu keiner aktiven teilnehmenden Person |

Jeder Befund nennt Feldpfade (`glossary[3].aliases[1]`, `participants[0].characters[0]`), Typ und Narrata-ID der Einträge, im Bericht außerdem Snapshot-Datei und Kontextdatei als Quelle. Namen stehen weder im Bericht noch auf der Konsole. Die Konsole zeigt die Zähler je Code und höchstens zehn Befunde, die übrigen stehen in der Datei.

## Wissensschnittstelle

Pipeline-Schritte fragen das Wissen einer Sitzung über `transcript.domain.DomainContext` ab, nicht bei Narrata, in der Rohdatei oder im Snapshot-Format. `DomainContext.load(paths)` liest den [Wissens-Snapshot](#wissens-snapshot). Nur `from_snapshot` kennt dessen Aufbau, eine andere Wissensquelle braucht deshalb nur eine neue Factory.

| Abfrage | Liefert |
| --- | --- |
| `lookup(begriff)` | jeden Eintrag, den der Begriff als Name, Alias oder Hörfehler nennt; bei geteilten Begriffen alle |
| `entry((typ, id))` | einen Glossar-Eintrag per Archiv-ID |
| `participant(user_id)`, `character(person_id)` | Teilnehmende und Spielfigur samt spielender Person |
| `relevant_entries()`, `keyword_entries()` | Einträge der Stufen `pc`, `session`, `recent` bzw. die Keyword-Einträge des Snapshots |
| `transcription_keywords()` | Namen und Aliasse der Keyword-Einträge als ASR-Hinweise, wichtigste zuerst, ohne Hörfehler |
| `match_candidates()` | jeden Begriff jedes Eintrags samt Hörfehlern, als Grundlage für die [Review-Hinweise](#review-hinweise) |
| `is_ambiguous(begriff)` | ob Narrata den Begriff als Hörfehler mehrerer Einträge führt (`asr_ambiguities`) |

Jeder Treffer (`TermHit`) nennt Eintrag mit Typ, Archiv-ID und Stufe, die Art (`name`, `alias`, `asr_variant`), das Feld (`aliases[1]`), die Schreibweise aus Narrata, ob der Eintrag Keyword ist, und die Herkunft (`Origin`: Snapshot-Kennung, Kontextdatei, Contract-Version, `play_session_id`). Abfragen ändern weder Wissen noch Transkripttext und entscheiden nie zwischen Einträgen, die sich einen Begriff teilen. Ob ein Backend die Hinweise nutzt, entscheidet seine Capability `keyword_biasing`. Backends ohne sie brauchen keine Domänenlogik.

## Session-Manifest

```bash
transcript manifest beispielgruppe/042 --consent
```

Das Manifest `work/<gruppe>/<ordinal>/manifest.json` (`format_version: 1`) ist die zentrale Metadatenquelle einer Session. Es enthält Gruppe und Ordinal, `play_session_id`, Sitzungsdatum, den Zustimmungsvermerk, das Arbeitsformat und alle Segmente in Reihenfolge. Zu jedem Segment gehören Datei, Frames, absoluter Start und Ende in Millisekunden, Dauer, Überlappung mit dem Vorgänger und die Originalaufnahme mit Name, Größe, SHA-256, Container und Stream. Spätere Schritte lesen nur das Manifest und analysieren das Audio nicht erneut.

**Voraussetzungen.** `transcript extract` und `transcript context` sind gelaufen (siehe [Narrata-Kontext](#narrata-kontext)). Aus dem Transkriptionskontext liest das Manifest nur den Block `session` (`play_session_id`, `ordinal`, `session_date`). Teilnehmende und Glossar übernimmt das Manifest nicht. Passt das Ordinal nicht zum Schlüssel, bricht der Befehl ab.

**Zeitachse.** Die Session-Zeit ist die Aufnahmezeit aller Segmente hintereinander, keine Uhrzeit, denn Pausen zwischen zwei Aufnahmen kennt niemand. Die Zeiten sind ganze Millisekunden, gerundet aus den kumulierten Frames. Ein Segment endet deshalb exakt dort, wo das nächste beginnt: Lücken und negative Werte gibt es nicht, auch nicht über viele Stunden. Die Überlappung ist ohne eigene Segmentierung 0 und steht trotzdem explizit im Manifest. Die Ausgabe zeigt die Bereiche als `HH:MM:SS.mmm`. Ein Ereignis bei `00:02:13.500` in einem Segment, das bei `01:19:45.000` beginnt, liegt bei `01:21:58.500`.

**Zustimmung.** `--consent` vermerkt, dass alle hörbaren Personen mündlich zugestimmt haben (siehe [`docs/datenschutz.md`](docs/datenschutz.md)), mit Zeitpunkt. Ohne das Flag steht `consent: null` im Manifest, und der Befehl warnt; ein früherer Vermerk derselben Spielsitzung bleibt bei einem Neuaufbau erhalten.

**Identität.** Hat ein vorhandenes Manifest eine andere `play_session_id` als die Narrata-Datei, wurde das Ordinal in Narrata neu vergeben. Der Befehl bricht dann ab, und das Arbeitsverzeichnis muss beiseitegelegt werden. Dieselbe Prüfung läuft beim Lesen des Manifests. Weichen die WAV-Dateien von `audio.json` ab, verlangt der Befehl ein erneutes `transcript extract`.

## ASR-Backends

Die Pipeline spricht lokale Spracherkennung nur über `transcript.asr` an: Backend laden, Fähigkeiten abfragen, ein Segment transkribieren, ein einheitliches Ergebnis und einheitliche Fehler erhalten. Modellbibliotheken bleiben in den Adaptern. Schnittstelle, Fähigkeiten, Fehlerkategorien und die Regeln für Adapter stehen in [`docs/asr-backends.md`](docs/asr-backends.md). Für Tests ohne Modell gibt es `transcript.asr.fake.FakeBackend`.

Das Ergebnis eines Segments wird als Referenztranskript gespeichert: `work/<gruppe>/<ordinal>/asr/segment-NN.json` (`format_version: 1`) in einer Normalform, die kein Backend kennt, daneben `segment-NN.raw.json` mit der unveränderten Backend-Antwort. Zeiten, Confidence und Sprecher-Labels sind optional, Backend und Modell stehen in jeder Datei. Felder und Regeln: [`docs/referenzformat.md`](docs/referenzformat.md).

## Spracherkennung

Das V0.1-Backend ist Whisper large-v3-turbo über faster-whisper (`transcript.asr.whisper.WhisperBackend`, Wahl und Gründe in [TOOL-62](docs/spikes/TOOL-62-asr-vergleich.md)). Es läuft vollständig lokal und lädt das Modell nur aus dem lokalen Cache, nie aus dem Netz.

**Installation.** Die Runtime ist ein optionales Extra; ohne sie laufen alle anderen Befehle und `scripts/check` weiter.

```bash
pip install -e '.[dev,whisper]'
# einmalig, mit Netz: Modell (gut 1,5 GB) in den Hugging-Face-Cache laden
python -c "from faster_whisper import download_model; download_model('large-v3-turbo')"
```

Für die GPU bringt das Extra cuBLAS als pip-Paket mit (`nvidia-cublas-cu12`); cuDNN braucht CTranslate2 4.8 nicht. Vor dem Modell lädt die Pipeline `libcublas.so.12` aus diesem Paket per absolutem Pfad in den Prozess, sodass CTranslate2 es ohne `LD_LIBRARY_PATH` findet. Fehlt das Paket, nimmt sie eine systemweit installierte Bibliothek.

Erprobt sind faster-whisper 1.2.1, ctranslate2 4.8 und cuBLAS 12.9.

**Hardware.** Getestet auf einer NVIDIA-GPU mit 12 GB VRAM (RTX 3080 Ti, unter WSL). Ohne GPU läuft dasselbe auf der CPU (`int8`), aber um ein Vielfaches langsamer. Eine Aufnahme von 5 h braucht bis 10,5 GB RAM. Die [Diarisierung](#diarisierung) braucht auf 5 h bis 13,8 GB und darf nicht gleichzeitig laufen; das Whisper-Modell wird vorher freigegeben. Unter WSL reicht das Standardlimit von 15 GB dafür kaum, in `%UserProfile%\.wslconfig` etwa `memory=26GB` wie auf dem Testrechner setzen.

**Lizenzen.** faster-whisper und CTranslate2 stehen unter MIT. Das Modell `mobiuslabsgmbh/faster-whisper-large-v3-turbo` (auf Hugging Face inzwischen unter `dropbox-dash/faster-whisper-large-v3-turbo`) ist laut Modellkarte eine FP16-Konvertierung von `openai/whisper-large-v3-turbo` und steht wie dieses unter MIT. cuBLAS unterliegt der NVIDIA-Lizenz für Laufzeitbibliotheken; es wird nur lokal installiert, nicht weitergegeben.

**Fehler.** Fehlt die Runtime, das Modell im Cache, eine GPU bei `asr.device: cuda` oder eine CUDA-Bibliothek, meldet das Backend `BackendUnavailableError` mit dem nächsten Schritt; Speichermangel kommt als `ResourceError`. Eine fehlende CUDA-Bibliothek fällt schon beim Laden des Modells auf, nicht erst am ersten Segment, und `transcript doctor` meldet sie vor dem Lauf. Die Meldungen nennen Modell, Gerät und Audiodatei, nie Transkripttext oder Begriffe.

**Lauf.** `transcript transcribe` transkribiert alle Segmente einer Session aus dem Manifest. Whisper lädt dafür einmal, danach diarisiert der Befehl die Session (siehe [Diarisierung](#diarisierung)). Vorher müssen `transcript extract` und `transcript manifest` gelaufen sein.

```bash
transcript transcribe beispielgruppe/042                    # alle Segmente, danach Diarisierung
transcript transcribe beispielgruppe/042 --num-speakers 4   # Personenzahl für die Diarisierung
transcript transcribe beispielgruppe/042 --segment 2        # nur Segment 2 laut Manifest
transcript transcribe beispielgruppe/042 --no-diarize       # nur Spracherkennung
transcript transcribe beispielgruppe/042 --force            # auch passende Ergebnisse neu rechnen
```

Es entstehen `work/<gruppe>/<ordinal>/asr/segment-NN.json` und `segment-NN.raw.json` (siehe [ASR-Backends](#asr-backends)). Die Sprache kommt aus `language` der Konfiguration. Liegt ein [Wissens-Snapshot](#wissens-snapshot) vor, übergibt der Befehl dessen Keywords über die [Wissensschnittstelle](#wissensschnittstelle) als Begriffshinweise (Hotwords) und nennt ihre Zahl und die kurze Snapshot-Kennung, nie die Begriffe. Ohne Snapshot läuft er ohne Hinweise. Nach dem Lauf meldet er, wie viele der angebotenen Keywords das Backend tatsächlich genommen hat (`63 of 120 keyword(s) passed`). Was angekommen ist, steht als `asr.keywords_used` im Referenztranskript.

- **Hotwords nur mit Turbo:** Whisper nimmt Hotwords nur bei einem Turbo-Modell, also wenn der Modellname, bei einem lokalen Verzeichnis dessen letzter Teil, `turbo` enthält. Mit `large-v3` zerfällt die Ausgabe unter Hotwords (TOOL-62). Andere Modelle laufen ohne Hinweise, die Capability `keyword_biasing` ist dann `false`, und der Befehl meldet einmal `keywords not passed: model <name> takes no hotwords`.
- **Token-Budget:** faster-whisper nimmt höchstens 223 Tokens. Es gehen die vorderen Keywords, die vollständig hineinpassen, also die nächsten Stufen zuerst (siehe [Wissens-Snapshot](#wissens-snapshot)). Das erste Keyword, das nicht mehr passt, beendet die Liste.
- **Keine kurzen Listen (TOOL-81):** Bleibt die Liste unter 110 Tokens, gehen gar keine Hotwords an Whisper. Eine kurze Liste lässt Whisper turbo auf langen Aufnahmen systematisch Sprache auslassen. Auf der Pilotsitzung fehlten mit 9 Begriffen (51 Tokens) 14 % der Wörter, verteilt auf 16–19 von 61 Abschnitten à 5 min. Ab 110 Tokens war kein systematischer Verlust mehr messbar, ohne Hotwords auch nicht ([Bericht](docs/spikes/TOOL-81-hotwords.md)). Ohne Hotwords zerfällt die Ausgabe allerdings in viele kurze Passagen, deshalb bleibt die volle Liste der Default. Unter der Schwelle meldet der Befehl einmal auf stderr, nur mit Zahlen: `warning: <session>: hotwords off: 9 of 9 keyword(s) fit, 51 hotword token(s), under the 110 …`. Abhilfe sind mehr Begriffe in Narrata und ein neuer Snapshot, dessen neue Kennung die Neutranskription auslöst. Als grobe Schätzung reichen etwa 350 Zeichen Begriffe.
- **Vorab prüfen:** `transcript keywords <session>` zeigt dieselben Zahlen vor dem Lauf, ohne das Modell zu laden. Exit-Code 0, wenn die Hotwords ankommen oder es keine Keywords gibt, 1, wenn sie zurückgehalten oder gar nicht übergeben werden.
- **Abschalten:** `asr.hotwords: false` übergibt nie Hotwords, wie bei einem Modell ohne Hotwords. Der Befehl meldet dann `keywords not passed: asr.hotwords is false`.

Die Konsole zeigt pro Segment, sobald es fertig ist, den Status mit Laufzeit, Zahl der Passagen und Wörter und der erkannten Sprache, am Ende eine Zusammenfassung mit Modell und Revision. Text erscheint nie.

- **Wiederaufnahme:** Ein fertiges Segment bleibt stehen, wenn Backend, Modell, Revision, Einstellungen und Snapshot-Kennung gleich sind, die erkannte Sprache zu `language` passt und das Backend dieselben Keywords bekommen hat (`reused`). Gekappte Keywords zählen als dieselben, solange die genutzten in derselben Reihenfolge unter den aktuellen stehen, auch wenn keine ankamen, weil die Liste zu kurz war. Neue Begriffe kommen mit einem neuen Snapshot, und dessen Kennung löst die Neutranskription aus. Ein Backend ohne Keyword-Unterstützung ignoriert sie, für die Wiederaufnahme zählen sie dann nicht. `hotwords` und `hotword_min_tokens` stehen in den Einstellungen; Transkripte von vor TOOL-81 haben sie nicht und werden deshalb einmal neu transkribiert, rund 7 min pro Sitzung auf der GPU. Ein abgebrochener Lauf macht beim nächsten Aufruf mit den offenen Segmenten weiter. Sind alle Segmente fertig, lädt Whisper gar nicht. Hat sich das Modell geändert, werden die betroffenen Segmente neu transkribiert.
- **Vor dem Laden geprüft:** Fehlende Runtime, ein Modell, das nicht im Cache liegt, eine fehlende GPU, ein Segment, das nicht im Manifest steht, ein fehlendes WAV oder ein unlesbares Ergebnis brechen ab, bevor das Modell lädt. Ohne `--no-diarize` gilt das auch für pyannote.
- **Pegelausgleich (TOOL-109), Default seit 2026-11-27:** Mit `asr.level_filter: loudnorm` hört die Erkennung eine pegelnormalisierte Kopie des Segments (`loudnorm=I=-16:TP=-1.5:LRA=11`, zwei ffmpeg-Durchgänge: messen, dann mit den Messwerten normalisieren). An elf Handreferenzen senkt er die WER im Mittel von 37,8 % auf 30,2 % ([Messung](docs/spikes/TOOL-109-hauptlauf.md)); `asr.level_filter: none` schaltet ihn ab. Transkripte von vor der Umstellung gelten als veraltet und entstehen einmal neu.
  - **Ablage:** `audio/level/segment-NN.wav`, gleich lang wie das Roh-WAV, daneben `segment-NN.json` mit Kette, ffmpeg-Version, SHA-256 des Roh-WAV, Messwerten und Filterzeit. Das Roh-WAV wird nur gelesen.
  - **Wer was liest:** nur die Erkennung die Kopie. Diarisierung und Hörproben lesen weiter das Roh-WAV.
  - **Wann der Filter läuft:** vor dem Laden des Modells, nur für Segmente, die neu erkannt werden, knapp 5 min je 5-Stunden-Segment auf der CPU. Die Konsole meldet je Segment `level filter loudnorm: filtered in 290 s` oder `reused`.
  - **Wiederaufnahme:** Eine Kopie mit passendem Protokoll wird wiederverwendet. Kette und ffmpeg-Version stehen als `level_filter` in `asr.settings`; ein Wechsel des Schalters oder der ffmpeg-Version lässt die Transkripte neu entstehen, `process` verlangt dafür `--redo transcribe`.
  - **Fehler:** Scheitert der Filter oder ist das Segment still, bricht der Befehl vor dem Laden ab. Er fällt nie stillschweigend auf das Roh-WAV zurück.
- **`--force`:** Rechnet auch passende Ergebnisse neu. Die Sprecher-Labels fallen dabei weg; die Diarisierung im selben Lauf setzt sie aus der gespeicherten Rohform ohne Modell wieder.
- **Vorübergehender Fehler** (`ResourceError` bei Speichermangel, `BackendRuntimeError`): Das Segment wird mit dem schon geladenen Modell nach 5 s erneut versucht, höchstens `asr.retries`-mal (Default 2, höchstens 5). Gelingt ein Versuch, zählt das Segment als `transcribed`.
- **Dauerhafter Fehler** (`AudioInputError`, `BackendUnavailableError`, `UnsupportedCapabilityError`): wird nicht wiederholt, ein zweiter Versuch käme zum selben Ergebnis.
- **Protokoll:** Jeder fehlgeschlagene Versuch steht als `WARNING` auf stderr, mit Session, Segment, Backend, Versuch, Fehlerklasse und Meldung, etwa `beispielgruppe/042 segment 2: faster-whisper: attempt 1/3 failed: ResourceError: …; retrying in 5 s`. Die Meldungen nennen Backend, Aktion und Datei, nie Transkripttext; die Originalmeldung der Runtime erscheint nie. Dieselben Zeilen stehen mit Zeitstempel in `work/<gruppe>/<ordinal>/pipeline.log` (siehe [Eine Sitzung in einem Befehl](#eine-sitzung-in-einem-befehl)).
- **Fehlschlag bei einem Segment:** Sind die Versuche aufgebraucht oder ist der Fehler dauerhaft, steht das Segment als `status: failed` mit Fehlerklasse in der Datei. Die Konsole zeigt `failed after N attempt(s): <Klasse> (retryable|not retryable): <Meldung>`, und der Lauf geht mit dem nächsten Segment weiter. Der nächste Aufruf versucht es ohne `--force` erneut. Ein erfolgreiches Ergebnis ersetzt ein Fehlschlag nie.
- **Fehlschlag beim Laden** (Modell, Runtime, GPU): schreibt nichts, alle offenen Segmente bleiben `open`.
- **Exit-Code:** 0, wenn alle Segmente `transcribed` oder `reused` und diarisiert sind; 1, wenn eines `failed` oder `open` ist, auch in der Diarisierung; 2, wenn der Lauf gar nicht starten konnte.
- **Seit TOOL-17:** `--segment` ist optional. Ein zweiter Aufruf für ein fertiges Segment verwendet es wieder, statt mit „already transcribed“ abzubrechen.

**Smoke-Test** mit dem echten Modell. ffmpeg spricht dafür mit `flite` einen erfundenen englischen Satz, der Test transkribiert ihn und speichert das Ergebnis im Referenzformat:

```bash
TRANSCRIPT_WHISPER_SMOKE=1 python -m unittest discover -s tests -p test_whisper_smoke.py -v
TRANSCRIPT_WHISPER_SMOKE=1 TRANSCRIPT_WHISPER_DEVICE=cpu python -m unittest discover -s tests -p test_whisper_smoke.py
```

## Diarisierung

Wer wann spricht, bestimmt pyannote `speaker-diarization-community-1` (`transcript.diarization.pyannote.PyannoteDiarizer`, Wahl und Messwerte in [TOOL-20](docs/spikes/TOOL-20-diarisierung.md)). Die Diarisierung läuft nach der Transkription, automatisch am Ende von `transcript transcribe` oder als eigener Befehl, vollständig lokal und nur aus dem lokalen Modell-Cache.

**Installation.** Ebenfalls ein optionales Extra; es bringt torch mit und macht die venv um einige GB größer. Es verträgt sich mit dem Whisper-Extra in derselben venv: torch nutzt CUDA 13 und cuDNN 9, faster-whisper cuBLAS aus CUDA 12, in getrennten Paketen.

```bash
pip install -e '.[dev,whisper,diarization]'
```

**Einmaliger Download.** Das Modell ist auf Hugging Face *gated*: Einmal auf der [Modellseite](https://huggingface.co/pyannote/speaker-diarization-community-1) mit einem Hugging-Face-Konto die Bedingungen annehmen, dann mit Netz:

```bash
hf auth login          # Token mit Leserechten; liegt danach im HF-Cache, nie im Repo oder in .env
hf download pyannote/speaker-diarization-community-1
```

Danach braucht die Pipeline weder Token noch Netz.

**Offline und ohne Telemetrie.** pyannote.audio 4 schickt per Default Laufmetadaten (Audiodauer, Sprecherzahl, Version, eine Session-ID) an `otel.pyannote.ai`. Das Paket `transcript` setzt deshalb beim Import `PYANNOTE_METRICS_ENABLED=false` und `HF_HUB_OFFLINE=1`, auch wenn die Umgebung etwas anderes vorgibt (`src/transcript/__init__.py`). Ein Lauf lädt also nichts nach und meldet nichts nach außen.

**Lauf.** Voraussetzung sind Manifest und Referenztranskripte unter `work/<gruppe>/<ordinal>/asr/`, erzeugt mit [`transcript transcribe`](#spracherkennung).

```bash
transcript diarize beispielgruppe/042                  # die Zahl der Personen findet das Modell selbst
transcript diarize beispielgruppe/042 --num-speakers 4 # Vorgabe, falls bekannt
transcript diarize beispielgruppe/042 --force          # neu rechnen statt wiederverwenden
```

**Sprecherzahl aus der Anwesenheit** (TOOL-79). Ohne `--num-speakers` nimmt die Diarisierung die Anwesenheit aus dem Wissens-Snapshot (siehe **Teilnehmende** unter [Narrata-Kontext](#narrata-kontext)) als Obergrenze (`max_speakers`), nicht als exakte Zahl: Das Modell findet höchstens so viele Personen, wie anwesend waren, aber auch weniger, wenn jemand nie spricht. Die Obergrenze greift nur, wenn jedes aktive Mitglied als anwesend oder abwesend markiert ist und mindestens eines anwesend ist. Sie zählt alle Anwesenden, Ehemalige eingeschlossen; ein Ehemaliger ohne Angabe zählt als nicht anwesend. Fehlt eine Angabe bei einem aktiven Mitglied oder gibt es keinen Snapshot, entscheidet das Modell allein. `--num-speakers` übersteuert die Obergrenze. Greift sie, meldet die Konsole `speaker limit N from attendance`, nur als Zahl. Gäste ohne Mitgliedschaft fehlen in der Anwesenheit; sind welche dabei, `--num-speakers` angeben.

Pro Segment entsteht `work/<gruppe>/<ordinal>/diarization/segment-NN.json` mit den Turns des Modells. Danach trägt jedes Wort im Referenztranskript das Label des Turns, in dem seine Mitte liegt; Wörter ohne Turn bleiben ohne Label. Text, Zeiten und Confidence der Wörter bleiben unverändert. Ein zweiter Lauf verwendet die gespeicherten Turns wieder, solange WAV, Modell-Revision, Einstellungen, `--num-speakers` und die Obergrenze gleich sind, und lädt dann kein Modell. Greift erstmals eine Obergrenze, wird jedes Segment einmal neu diarisiert. Die Konsole zeigt nur Zähler und Laufzeiten, nie Labels oder Text.

**Passagen am Sprecherwechsel** (TOOL-96, Messung in [`docs/spikes/TOOL-96-sprecherwechsel.md`](docs/spikes/TOOL-96-sprecherwechsel.md)). Whisper fasst oft mehrere Personen in einem Segment zusammen. Die Diarisierung teilt eine solche Passage dort, wo das Wort-Label wechselt, sodass jede Passage nur noch eine Person enthält und das Label dieser Person trägt. Am Pilot sank der Anteil falsch zugeordneter Wörter damit von 17,4 % auf 6,2 % (Referenz A) und von 14,0 % auf 3,6 % (B).

- **Schwelle.** Ein Abschnitt eines Labels, der kürzer als `diarization.min_turn_ms` dauert (Default 500 ms, 0 bis 10000), geht an die Nachbarpassage. So zerlegt ein einzelnes falsches Label keine Passage.
- **Kein Text wird erfunden.** Geteilt wird nur, wenn die Wörter mit Leerzeichen verbunden genau den erkannten Text der Passage ergeben. Sonst bleibt sie ganz, und die Konsole nennt die Zahl (`… with several speakers left whole`). Die ASR-Rohdatei bleibt unberührt, Details in [`docs/referenzformat.md`](docs/referenzformat.md#sprecher).
- **Schwelle ändern.** `transcript status` meldet Passagen, die mit einer anderen Schwelle geteilt wurden, als `cut outdated`. `transcript diarize` oder `transcript process` schneidet sie ohne Modell neu, aus den ursprünglichen Whisper-Passagen.
- **Was danach neu ist.** Ein Lauf, der Passagengrenzen verschiebt, macht alles veraltet, was auf Passagen zeigt: Hinweise und Bewertung rechnet er selbst neu, Review-Entscheidungen zu alten Passagen werden als veraltet gemeldet statt angewendet, und die Sprecherzuordnung muss neu bestätigt werden (`transcript speakers <gruppe>/<ordinal> --assign`). Siehe [`docs/ablauf.md`](docs/ablauf.md#nach-dem-teilen-am-sprecherwechsel).

**Labels gelten pro Segment.** `SPEAKER_00` der ersten Aufnahme ist nicht automatisch dieselbe Person wie `SPEAKER_00` der zweiten. Die Zuordnung zu Personen geschieht von Hand, siehe [Sprecherzuordnung](#sprecherzuordnung).

**Hardware.** Auf 5 h unter 4 GB VRAM, bis 13,8 GB RAM und etwa 4 Minuten auf der GPU des Testrechners. Nicht gleichzeitig mit Whisper laufen lassen; `transcript transcribe` gibt Whisper vorher frei. Ohne GPU läuft es auf der CPU, deutlich langsamer.

**Lizenzen.** pyannote.audio steht unter MIT. Das Modell [`pyannote/speaker-diarization-community-1`](https://huggingface.co/pyannote/speaker-diarization-community-1) von pyannoteAI steht unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); es wird nur lokal genutzt, nicht weitergegeben.

**Fehler.** Fehlt die Runtime, das Modell im Cache oder eine GPU bei `diarization.device: cuda`, meldet der Befehl `BackendUnavailableError` mit dem nächsten Schritt und endet mit Exit-Code 2; Speichermangel kommt als `ResourceError`. Ein Fehler an einem Segment wird wie bei der [Spracherkennung](#spracherkennung) wiederholt (`diarization.retries`) und protokolliert. Schlägt es endgültig fehl, zeigt die Konsole `failed`, gespeicherte Turns und Labels des Segments bleiben unverändert, die übrigen Segmente laufen weiter, und der Befehl endet mit Exit-Code 1. Der nächste Aufruf versucht das Segment erneut. Die Meldungen nennen Modell, Gerät und Segmentdatei, nie Labels oder Text.

**Smoke-Test** mit beiden echten Modellen: ffmpeg spricht mit zwei `flite`-Stimmen zwei erfundene Sätze, Whisper transkribiert, pyannote vergibt die Labels, ein zweiter Lauf verwendet sie wieder.

```bash
TRANSCRIPT_DIARIZATION_SMOKE=1 python -m unittest discover -s tests -p test_diarization_smoke.py -v
```

## Sprecherzuordnung

Wer hinter einem Label steckt, legt ein Mensch fest, nie das Werkzeug (`transcript.speakers`, TOOL-68). Pro Abend dauert das wenige Minuten: je Label ein paar Sekunden anhören. Voraussetzung sind Manifest, [Wissens-Snapshot](#wissens-snapshot) und mindestens ein diarisiertes Segment. Der Alltagsweg ist die [interaktive Zuordnung](#interaktiv-zuordnen); die Datei lässt sich aber auch von Hand bearbeiten.

```bash
transcript speakers beispielgruppe/042            # Hörliste, Vorlage, Prüfung
transcript speakers beispielgruppe/042 --assign   # offene Labels im Terminal zuordnen
```

Der Befehl schreibt zwei Dateien unter `work/<gruppe>/<ordinal>/speakers/`:

- **`samples.md`**, die Hörliste. Sie wird bei jedem Lauf neu geschrieben und nie zurückgelesen. Oben stehen die Teilnehmenden aus dem Snapshot mit User-ID, Anzeigename, Rolle und Mitgliedschaft (Anwesende zuerst, dann die ohne Angabe, zuletzt die in Narrata als abwesend markierten mit dem Zusatz `absent`; innerhalb davon aktive vor ehemaligen Mitgliedern. Alle bleiben wählbar, weil die Anwesenheit in Narrata falsch sein kann). Hat die Spielleitung für jemanden eine Rolle oder Figur des Abends eingetragen, kommen die Spalten `role tonight` und `plays tonight` dazu. Danach folgt pro Segment und Label die Redezeit mit ihrem Anteil am Segment und der aktuellen Zuordnung. Darunter stehen die fünf Passagen, in denen das Label am längsten spricht, jeweils mit Session-Zeit, Zeit im Segment-WAV und Text. Redezeit ist die Summe der Wortdauern des Labels; ohne Wortzeiten zählt die Passage ganz für ihr Mehrheitslabel. Ein Label unter 3 % der Redezeit seines Segments ist als **Kandidat für Zusammenlegung** markiert, wahrscheinlich ein abgespaltenes Stück einer anderen Person.
- **`assignment.json`**, die Zuordnung (`format_version: 1`). Fehlt die Datei, entsteht sie als Vorlage mit einem `open`-Eintrag pro Segment und Label. Danach ersetzt das Werkzeug sie nie; nur `--assign` ändert sie, und zwar je bestätigter Wahl genau einen Eintrag.

| `assigned` | Bedeutung |
| --- | --- |
| `person` | eine Teilnehmer\*in aus dem Snapshot, `user_id` ist Pflicht |
| `unknown` | nicht zu erkennen |
| `multiple` | mehrere Personen, etwa bei Übersprechen |
| `open` | noch nicht zugeordnet; das gilt auch für ein Label ohne Eintrag |

- **Pro Eintrag:** `segment`, `label`, `labels_version`, `assigned` und bei `person` die `user_id`. Labels gelten pro Segment, deshalb ist der Schlüssel Segment plus Label. Mehrere Aufnahmen einer Session werden zusammengeführt, indem ihre Labels derselben Person zugeordnet werden.
- **`effort_minutes`** hält fest, wie viele Minuten die Zuordnung gedauert hat; `--assign` schlägt die gemessene Zeit vor, sonst trägt man sie von Hand ein. Der [Abschlussbericht](#abschlussbericht) weist es aus.
- **Zusammenführen:** Zwei Labels eines Segments dürfen derselben Person gehören, wenn die Diarisierung eine Person geteilt hat. Der Befehl warnt dann und führt sie zusammen.
- **Nicht angewendet** werden Einträge zu einem unbekannten Segment, einem unbekannten Label oder einer Person, die nicht im Snapshot steht. Dasselbe gilt für veraltete Einträge: `labels_version` ist ein Fingerabdruck der Labels des Segments und ändert sich, wenn das Segment neu transkribiert oder mit anderem Ergebnis neu diarisiert wird. Solche Einträge bleiben in der Datei, werden mit Eintragsnummer gemeldet, und der Befehl endet mit Exit-Code 1.
- **Nie geraten:** Was nicht gültig einer Person zugeordnet ist, bleibt ein Label, ebenso Wörter ohne Label. Das Referenztranskript bleibt unverändert. Die [Arbeitsfassung](#arbeitsfassung) trägt pro Passage Label und Person.

Die Konsole zeigt nur Zähler, Segment- und Eintragsnummern, nie Labels, Namen, User-IDs oder Text; die Ausnahme ist der Dialog von `--assign`. Beide Dateien enthalten User-IDs, die Hörliste auch Namen und Text; sie bleiben unter `work/`.

### Interaktiv zuordnen

`transcript speakers <gruppe>/<ordinal> --assign` geht die offenen Labels nacheinander durch (`transcript.speaker_assign`, TOOL-86), Segment für Segment und darin das Label mit der meisten Redezeit zuerst. Offen ist ein Label ohne angewendeten Eintrag: ohne Eintrag, `open`, veraltet oder mit einer Person, die nicht im Snapshot steht. Mit `--all` kommen auch die schon zugeordneten Labels dran.

Bei jeder Frage nennt der Dialog die wählbaren Personen mit Nummer und Rolle, z. B. `[1] … (gm tonight)`, `[2] … (player, plays …)`, `[3] … (former, absent)`. „tonight“ und „plays“ stehen nur da, wenn die Spielleitung für diese Sitzung eine Rolle oder Figur eingetragen hat (Kontext 1.5). Pro Label zeigt der Dialog Redezeit, Anteil, den Vermerk „Kandidat für Zusammenlegung“, die aktuelle Zuordnung und die Passagen der Hörliste. Ein veralteter Eintrag erscheint als „open (not applied, earlier: …)“ und wird erst durch eine neue Wahl ersetzt.

| Eingabe | Wirkung |
| --- | --- |
| Buchstabe `a`–`e` | diese Hörprobe abspielen |
| `p` oder Enter | nächste Hörprobe abspielen, beim ersten Mal Probe `a` |
| `r` | dieselbe Probe noch einmal |
| Strg+C während einer Probe | nur die Probe anhalten, der Dialog läuft weiter |
| Zahl | die Person mit dieser Nummer; die Liste steht in jeder Eingabezeile |
| `u` / `m` | `unknown` / `multiple` |
| `s` | überspringen, das Label bleibt, wie es ist |
| `q` | beenden; der Aufwand wird trotzdem angeboten |

- **Hörproben:** Proben tragen Buchstaben, Personen Zahlen, damit sich beides nicht verwechseln lässt. Vor jeder Wiedergabe kündigt `▶ playing audio: sample b, 12 s` an, was gleich zu hören ist. `ffplay` spielt die Passage aus dem Segment-WAV ab, ab ihrer Zeit im WAV und höchstens 12 Sekunden lang. Standardmäßig hört man das Rohsignal, das im Pilot am besten klang. Bei einer verrauschten Aufnahme kann `playback.filter` eine ffmpeg-Filterkette setzen, z. B. `highpass=f=80,afftdn=nf=-25` (Hochpass gegen Trittschall und Brummen, dann Entrauschen). Der Filter wirkt nur beim Hören, Segment-WAVs, Erkennung und Export bleiben unberührt. Vor der ersten Probe prüft der Dialog die Kette einmal mit `ffmpeg`. Kann ffmpeg sie nicht bauen, meldet er `note: playback filter not usable; samples play unfiltered` und spielt ungefiltert, denn ffplay selbst würde dann stumm bleiben. Tasten, die während der Wiedergabe getippt werden, verfallen, damit sie nicht als nächste Antwort gelten. Fehlt `ffplay` oder gibt es keine Audioausgabe (etwa WSL ohne Ton), nennt der Dialog Datei und Zeit, und man hört in einem anderen Player nach.
- **Speichern:** Jede Wahl wird sofort und atomar in `assignment.json` geschrieben. Alle anderen Einträge bleiben inhaltlich, wie sie gelesen wurden, auch mit zusätzlichen Feldern; die Datei bekommt dabei die Standardformatierung. Wer nichts wählt, lässt die Datei unberührt.
- **Zusammenlegen:** Spricht die gewählte Person im selben Segment schon als anderes Label, fragt der Dialog nach, weil die Labels dann zusammengeführt werden.
- **Abwesend:** Ist die gewählte Person in Narrata als abwesend markiert (TOOL-79), fragt der Dialog nach. Eine gespeicherte Zuordnung zu ihr gilt weiter.
- **Aufwand:** Am Ende schlägt der Dialog die gemessene Dauer als `effort_minutes` vor, zum bisherigen Wert addiert, und speichert sie nur nach `y`.
- **Abbruch:** Strg+C beendet mit Exit-Code 130. Alles bis dahin Bestätigte ist gespeichert, die Datei bleibt gültig.
- **Danach** folgen dieselbe Prüfung und Ausgabe wie ohne `--assign`, die Hörliste wird neu geschrieben.
- **Nur im Terminal:** Der Dialog zeigt Anzeigenamen und Passagentext. Deshalb läuft er nur, wenn Ein- und Ausgabe ein interaktives Terminal sind; sonst endet der Befehl mit Exit-Code 2, bevor er etwas zeigt. Ins Log und in die Zähler gelangt nichts davon.

## Review-Hinweise

Nach der Spracherkennung vergleicht `transcript transcribe` den erkannten Text jedes fertigen Segments mit dem [Wissens-Snapshot](#wissens-snapshot) (`transcript.hints`). Wo das Transkript vermutlich einen Glossar-Eintrag meint, entsteht ein Hinweis für die Durchsicht. Der Text bleibt unverändert: Ein Hinweis ist nur ein Verweis, die Entscheidung trifft das Review mit dem Audio.

| Signal | Wann | Stärke |
| --- | --- | --- |
| `known_variant` | Die Wortfolge ist ein in Narrata gepflegter Hörfehler (`asr_variants`) | stark |
| `similar` | Die Wortfolge ähnelt Name oder Alias eines Eintrags: Schreibung (`method: spelling`, Ähnlichkeit ab 0,85, Leerzeichen zählen nicht, „Grau Wasser“ trifft „Grauwasser“) oder Klang (`method: sound`, gleicher Code der Kölner Phonetik mit mindestens 3 Stellen) | schwach |

- **Kein Hinweis** entsteht für einen richtig erkannten Namen oder Alias und für Wörter unter 4 Buchstaben. `similar` braucht einen großen Anfangsbuchstaben, wie Whisper ihn bei Namen setzt, und eine Länge, die höchstens 30 % vom Begriff abweicht. Ähnlichkeit, Mindestlänge und Längenabweichung stehen unter `review.similar` in der Konfiguration (Defaults 0,85, 4 und 0,3), kalibriert wird in TOOL-35.
- **Wortfolgen** bis zur Wortzahl des längsten Begriffs, höchstens 4. Überlappen sich Treffer, gewinnt ein richtig erkannter Begriff, dann das starke Signal, dann die längere Folge.
- **Mehrdeutig** (`ambiguous: true`) ist ein Hinweis, wenn mehrere Einträge passen oder Narrata den Hörfehler in `asr_ambiguities` führt. Dann stehen alle Kandidaten in Glossar-Reihenfolge darin, ausgewählt wird keiner.
- **Hörfehler aus Narrata:** Hörfehler pflegt die Spielleitung in Narrata („Bekannte Hörfehler“), narrata-transcript führt keine eigene Fehlerliste. Ein Hörfehler gilt genau für seinen Eintrag und dessen Relevanzstufe, einen eigenen Kontext pro Hörfehler liefert Contract 1.1 nicht. Mehrere Hörfehler können auf denselben Eintrag zeigen, das Feld (`asr_variants[0]`, `asr_variants[1]`, …) sagt, welcher getroffen hat. Führt Narrata keine Hörfehler, entstehen nur `similar`-Hinweise. Neue Hörfehler schlägt der Review-Import aus den Korrekturen vor (siehe [Hörfehler-Vorschläge](#hörfehler-vorschläge)).
- **Freie Sitzungsbegriffe:** Ihre Hörfehler und Schreibweisen ergeben Hinweise wie die von Glossar-Einträgen, mit dem Kandidaten-Typ `session_term`, der Position als ID und der Stufe `session`. Teilt ein freier Begriff einen Hörfehler mit einem Archiv-Eintrag, ist der Hinweis mehrdeutig, auch wenn Narrata ihn nicht in `asr_ambiguities` führt. [Hörfehler-Vorschläge](#hörfehler-vorschläge) gibt es für freie Begriffe nicht: Ein Vorschlag braucht einen Archiv-Eintrag als Ziel, und ein freier Begriff wird erst über die Extraktion zu einem.
- **Einfluss des Wissens:** Jeder Kandidat nennt Typ, Archiv-ID, Begriff, Art (`name`, `alias`, `asr_variant`), Feld und Stufe, dazu `biased`, also ob der Begriff als Hotword an die Spracherkennung ging. Der Dateikopf nennt Snapshot-Kennung, Zahl der Hotwords und das gelesene Referenztranskript.

Die Datei `work/<gruppe>/<ordinal>/review/segment-NN.hints.json` (`format_version: 1`) entsteht bei jedem Lauf neu, auch für wiederverwendete Segmente. Der Abgleich braucht kein Modell und dauert Sekunden. Ohne Snapshot entsteht keine Datei, und eine vorhandene wird entfernt. Die Konsole zeigt nur Zahlen, etwa `review hints: 3 known variant(s), 11 similar, 2 ambiguous`, nie Text oder Namen. Die Datei selbst enthält erkannten Text und Archivnamen und bleibt deshalb unter `work/`.

**Neues Wissen ohne neue ASR:** `transcript assess <gruppe>/<ordinal> --hints` gleicht die gespeicherten Transkripte mit dem aktuellen Snapshot neu ab und bewertet danach die Passagen. So kommt ein neuer Snapshot, etwa nach `transcript snapshot --refresh`, in die Review, ohne die Aufnahme neu zu transkribieren. Hinweise und Bewertung tragen dann die neue Snapshot-Kennung, das ASR-Ergebnis behält die alte. Ein späteres `transcript transcribe` derselben Session transkribiert deshalb neu (siehe Wiederaufnahme).

## Unsicherheitsbewertung

Jede Passage eines transkribierten Segments bekommt eine Stufe (`transcript.uncertainty`): `confident` (sicher), `needs_review` (prüfenswert) oder `uncertain` (unsicher). Die Namen sind die von `confidence_tier` im Narrata-Contract. Die Bewertung läuft am Ende von `transcript transcribe` (nach der Diarisierung, bei `--no-diarize` nach der ASR) und von `transcript diarize`. Allein, etwa nach geänderten Schwellen, läuft sie mit `transcript assess <gruppe>/<ordinal> [--segment N] [--hints]`. `--hints` erzeugt vorher die Hinweise aus dem aktuellen Snapshot neu. Sie braucht kein Modell und dauert Sekunden.

Die Stufe einer Passage ist die höchste ihrer Gründe. Die Schwellen stehen unter `review.uncertainty` (siehe [Konfiguration](#konfiguration)); die Defaults sind Startwerte, kalibriert wird in TOOL-35.

| Regel | Wann | Stufe |
| --- | --- | --- |
| `low_confidence` | Anteil der Wörter unter `word_low` ab `low_share_review` bzw. `low_share_uncertain` | `needs_review` / `uncertain` |
| `very_low_confidence` | mindestens ein Wort unter `word_very_low` | `needs_review` |
| `no_speech` / `low_logprob` | Whisper-Signal der Passage ab `no_speech_prob` bzw. bis `avg_logprob` | `needs_review` |
| `repetition` | `compression_ratio` ab der Schwelle, das Zeichen einer Whisper-Schleife | `uncertain` |
| `gap` | längste Pause zwischen zwei Wörtern ab `gap_ms`, dort fehlen womöglich Wörter | `needs_review` |
| `sparse` | weniger als `min_words_per_second` Wörter pro Sekunde in einer Passage ab 1 s | `needs_review` |
| `missing_times` | das Backend kann Zeiten liefern, Passage oder Wörter haben aber keine | `needs_review` |
| `speaker_unclear` | Diarisierung vorhanden, aber kein Mehrheitslabel der Wörter | `needs_review` |
| `crosstalk` | die Passage überschneidet Bereiche mit Übersprechen für insgesamt mindestens `crosstalk_ms` | `needs_review` |
| `wordless_speech` | die Diarisierung hört mindestens `wordless_speech_ms` lang Sprache, und das Transkript hat dort kein Wort, wobei ein Wort höchstens `wordless_word_cap_ms` lang zählt; der Grund steht an jeder Passage, die die Stelle berührt, bei einer Stelle zwischen zwei Passagen an beiden | `needs_review` |
| `known_variant` | Review-Hinweis auf einen bekannten Hörfehler | `needs_review` |
| `similar` | Review-Hinweis auf eine ähnliche Schreibung oder einen ähnlichen Klang | `similar_level` (Schreibung), `similar_sound_level` (nur Klang, Default `confident`: Hinweis sichtbar, Passage nicht angehoben), `similar_archive_level` (Schreibung, nächster Kandidat nur im Archiv, Default `confident`); `confident` heißt ohne Wirkung |
| `ambiguous` | mehrdeutiger Review-Hinweis | `uncertain` |
| `no_signals` | weder Word-Confidence noch Whisper-Signale vorhanden | `needs_review` |

- **Fehlende Daten werden nie ersetzt.** Fehlt einer Passage eine Signalart, greifen ihre Regeln nicht, und die Art steht unter `missing`: `word_confidence`, `segment_signals`, `word_times`, `speaker` (keine Diarisierung), `speech` (keine Diarisierung, oder das Referenztranskript hält ihre Sprachbereiche noch nicht fest) oder `hints` (keine Hinweisdatei, oder sie passt nicht zum Referenztranskript). Sicher wird eine Passage nur durch Confidence oder Whisper-Signale. Zeiten, Sprecher, Sprachbereiche und Hinweise können eine Stufe nur anheben.
- **Sprache ohne Wörter** (`wordless_speech`, TOOL-116) zeigt, wo womöglich Sprache fehlt; Wörter holt der Grund nicht zurück. `value` ist die Dauer der längsten Stelle in ms, `words` nennt je Stelle das Wort direkt danach, bei einer Stelle hinter dem letzten Wort der Passage dieses letzte Wort. Anders als `gap` sieht die Regel auch zwischen zwei Passagen hin, schlägt aber nur an, wo die Diarisierung jemanden hört. Für die Regel zählt ein Wort höchstens `wordless_word_cap_ms` lang: Whisper dehnt das Wort vor übersprungener Sprache oft über die Lücke, und ohne die Kappung bliebe die Stelle verdeckt; eine Stelle kann deshalb mitten in einem langen Wort beginnen. Eine Session von vor TOOL-116 meldet `transcript status` mit `speech ranges missing`; `transcript diarize` oder `transcript process` ergänzt die Sprachbereiche aus der gespeicherten Diarisierung, ohne Modell, und bewertet neu. Messung: [`docs/spikes/TOOL-107-sprache-ohne-woerter.md`](docs/spikes/TOOL-107-sprache-ohne-woerter.md), Umsetzung und Kappung: [`docs/spikes/TOOL-116-hinweis-in-der-bewertung.md`](docs/spikes/TOOL-116-hinweis-in-der-bewertung.md).
- **Gleiche Eingabe, gleiche Stufen:** Die Regeln sind deterministisch und lesen nur Referenztranskript, Hinweisdatei und Konfiguration. Beide Dateien bleiben unverändert.
- **Sprecher und Mundart:** Labels gelten pro Segment. Die Bewertung kennt keine Personen, auch wenn eine [Sprecherzuordnung](#sprecherzuordnung) besteht. Schwellen pro Person gibt es deshalb nicht.

Die Datei `work/<gruppe>/<ordinal>/review/segment-NN.uncertainty.json` (`format_version: 3`, seit TOOL-116 mit `wordless_speech`; ältere Dateien schreibt `transcript assess` neu) enthält pro Passage Index, Stufe, Gründe (`rule`, `level`, gesehener `value`, `threshold`, Wortpositionen `words`) und `missing`. Dazu kommen im Kopf die verwendeten Schwellen, das gelesene Referenztranskript und die Snapshot-Kennung der Hinweise. Text enthält sie nicht. Ein fehlgeschlagenes Segment verliert seine Datei. Die Konsole zeigt nur Zahlen, etwa `passages: 412 confident, 96 needs_review, 31 uncertain`.

### Kalibrierung

`transcript calibrate` misst die Bewertung an einer Handreferenz: einer Textdatei, die beim Anhören eines Abschnitts eines Segments entsteht. Jede Zeile darf mit einer Sprecherkennung beginnen (`Name:`, auch mit Zusätzen in runden Klammern wie `Name (Rolle):`; die Person bestimmt allein der Name), Notizen in eckigen Klammern sind keine Sprache, `???` markiert Unverständliches. Was die Spracherkennung dort erkennt, zählt weder als richtig noch als Einfügung (Konvention aus [TOOL-62](docs/spikes/TOOL-62-asr-vergleich.md)).

```bash
transcript calibrate beispielgruppe/042 --segment 1 --reference work/beispielgruppe/042/review/calibration/reference.txt \
  --start 01:20:00.000 --end 01:23:00.000
```

`--start` und `--end` sind Zeiten im Segment-WAV. Gezählt werden die Wörter, die in diesem Bereich beginnen. Die Ausrichtung beruht auf `difflib` und liegt nahe an der minimalen Wortfehlerrate. Jede Ersetzung und Einfügung zeigt auf ein erkanntes Wort, jede Auslassung auf die Stelle daneben und damit auf eine Passage. Die Bewertung entsteht mit den Schwellen der aktuellen Konfiguration neu, gespeichert wird nichts. Wer Schwellen ändert, ruft `calibrate` einfach noch einmal auf.

Der Bericht enthält nur Zahlen:
- Fehler gesamt und nach Art
- Fehlerquote je Sprecher der Handreferenz, als `S1`, `S2`, … in der Reihenfolge ihres Auftretens
- pro Stufe und für alle markierten Passagen: Anteil an Passagen und Zeit, enthaltene Fehler und Auslassungen
- übersehene Fehler in `confident`-Passagen und Fehlalarme, also markierte Passagen ohne Fehler
- pro Regel die Passagen, in denen sie angeschlagen hat
- die AUC der Word-Confidence und der Anteil falscher Wörter unter den unsichersten 10, 20 und 30 %

Für `similar` gibt es einen Bogen zum Anhören. `transcript calibrate <session> --similar-sheet` schreibt höchstens 50 `similar`-Hinweise nach `work/<gruppe>/<ordinal>/review/calibration/similar-sheet.csv`, gleichmäßig über die Session verteilt und bei gleichen Hinweisdateien immer dieselben. In die Spalte `correct` kommt `ja` oder `nein`, leer heißt nicht beurteilt. Die Spalte `relevance` nennt die Relevanz-Stufe des Hinweises. Bei mehreren Kandidaten ist es die nächste (`pc` vor `session`, `recent`, `archive`). `--similar-judged <datei>` liest den ausgefüllten Bogen und gibt die Präzision je Methode und Score-Band aus, außerdem je Methode und Relevanz-Stufe, etwa `similar sound / archive`. Ein älterer Bogen ohne `relevance` liefert nur Methode und Score-Band. Eine Trefferquote ergibt sich daraus nicht. Handreferenz und Bogen enthalten echte Namen und bleiben unter `work/`. Ein mit Semikolon gespeicherter Bogen, etwa aus einer deutschen Tabellenkalkulation, und zusätzliche Spalten werden ebenfalls gelesen.

Die Defaults der Schwellen stammen aus der ersten Kalibrierung, siehe [TOOL-35-Bericht](docs/spikes/TOOL-35-kalibrierung.md).

## Review-Kandidaten

Nach jeder [Unsicherheitsbewertung](#unsicherheitsbewertung) entsteht die Prüfliste der Session neu (`transcript.candidates`): jede Passage mit der Stufe `needs_review` oder `uncertain` aus allen bewerteten Segmenten. Sichere Passagen erscheinen nicht. Eine eigene Regel hat die Liste nicht, sie übernimmt die Bewertung. Läuft `transcript assess --segment N`, entsteht die Liste trotzdem für die ganze Session.

- **Reihenfolge:** erst `uncertain`, dann `needs_review`. Innerhalb einer Stufe kommen Passagen mit einem bekannten Hörfehler (`known_variant`) oder einem mehrdeutigen Hinweis zuerst, danach gilt die Aufnahmereihenfolge.
- **Domänenwissen** löst einen Kandidaten aus, wenn ein Hinweis die Stufe hebt, und verstärkt ihn, weil seine Hinweise mit Kandidaten aus Narrata am Kandidaten hängen. Korrigiert wird nichts. Ein `similar`-Hinweis nur über den Klang hebt nach Default nicht an und macht deshalb keinen Kandidaten, er bleibt in der Hinweisdatei sichtbar.
- **Pro Kandidat:** Kennung (`s01-p0042` für Segment 1, Passage 42), Stufe, Gründe mit Werten und Schwellen, `missing`, der erkannte Text unverändert, das Sprecher-Label (ohne Person; die kommt erst in der [Arbeitsfassung](#arbeitsfassung)), die Session-Zeit (siehe [Referenzformat](docs/referenzformat.md), `null`, wenn das Backend keine Zeit lieferte) und die Hinweise, mit denen die Passage bewertet wurde.
- **Kennzahl:** Kandidaten pro Stunde Audio, gerechnet nur über die bewerteten Segmente. Segmente ohne Transkript oder mit Fehlschlag stehen unter `not_rated`.
- **Aktualität:** Passt eine Bewertung nicht mehr zu ihrem Referenztranskript, bricht der Schritt mit `run transcript assess` ab, statt auf veralteten Text zu zeigen.

Die Datei `work/<gruppe>/<ordinal>/review/candidates.json` (`format_version: 1`) enthält erkannten Text und Archivnamen und bleibt deshalb unter `work/`. Die Konsole zeigt nur Zahlen, etwa `review candidates: 57 (12.3 per hour of audio)`. Die [Review-Entscheidungen](#review-entscheidungen) und die [Review-CSV](#review-csv) lesen diese Datei. Überlappende Segmenttranskriptionen sind kein Signal: Ohne eigene Segmentierung ([TOOL-62](docs/spikes/TOOL-62-asr-vergleich.md)) gibt es sie nicht.

## Review-Entscheidungen

Was beim Anhören eines Kandidaten entschieden wird, steht in einer eigenen Datei (`transcript.decisions`): `work/<gruppe>/<ordinal>/review/decisions.json` (`format_version: 1`). Die Kandidatendatei bleibt rein automatisch und entsteht bei jeder Bewertung neu. Die Entscheidungsdatei entsteht nur von Hand. So überschreibt keine Seite die andere, und Text, Stufe, Gründe und Hinweise des Kandidaten bleiben, wie die Pipeline sie erzeugt hat.

| Status | Bedeutung |
| --- | --- |
| `open` | noch nicht entschieden; das gilt auch für jeden Kandidaten ohne Eintrag |
| `confirmed` | der erkannte Wortlaut stimmt |
| `corrected` | der Wortlaut ist falsch; der richtige steht in `target_text` |
| `unintelligible` | nicht zu verstehen |
| `kept` | bewusst unverändert gelassen, auch wenn er falsch sein kann |
| `deferred` | später prüfen |

- **Pro Eintrag:** Kandidaten-ID, Segment, Passage, die Fassung des Transkripts, auf die sich die Entscheidung bezieht (`reference_processed_at`), Status, Zeitpunkt, optional `target_text` und `note`. Einen `target_text` gibt es nur bei `corrected`, dort ist er Pflicht. Ein Eintrag pro Kandidat, ein späterer ersetzt den früheren.
- **Veraltet:** Ist das Segment seitdem neu transkribiert, gilt die Entscheidung nicht mehr, und der Kandidat ist wieder offen. Eine neue Bewertung bei gleichem Transkript ändert nichts, denn die Entscheidung betrifft den Text.
- **Verwaist:** Ist der Kandidat verschwunden, etwa weil die Passage nach neuer Kalibrierung sicher ist, bleibt die Entscheidung ebenfalls in der Datei stehen.
- **Nach einem Schnitt am Sprecherwechsel** (TOOL-96) bekommen die Passagen neue Nummern, ohne neu erkannt zu sein. Die Normalform hält dann in `processing.renumbered` fest, wo jede Passage der vorigen Fassung jetzt liegt. Eine Entscheidung auf der vorigen Fassung folgt ihrer Passage:
  - Ist die Passage unverändert (gleicher Text, gleiche Zeiten), gilt die Entscheidung unter der neuen Nummer weiter.
  - Wurde sie geteilt, ist die Entscheidung veraltet. Die Review-CSV zeigt sie als `earlier_decision` beim Teil, an dem die Passage begann. Ein Zieltext wird nicht auf die Teile verteilt, das hieße Text erfinden.
  - Eine Entscheidung auf der neuen Fassung geht vor. Verfolgt wird nur eine Fassung zurück; eine Entscheidung von vor zwei Schnitten bleibt veraltet. Die Datei selbst bleibt, wie sie geschrieben wurde.
- Veraltete und verwaiste Entscheidungen werden gemeldet, nie gelöscht und nie angewendet. Angewendet wird eine Entscheidung erst in der [Arbeitsfassung](#arbeitsfassung).

Die Datei enthält Zieltexte und Notizen und bleibt deshalb unter `work/`. Die [Review-CSV](#review-csv) liest sie, der [Review-Import](#review-import) schreibt sie.

## Review-CSV

> **Eingefroren seit TOOL-60.** Die CSV bleibt lauffähig, bekommt aber keine Erweiterungen mehr. Das Review mit Anhören wandert in die Narrata-UI ([IOA-1326](https://alethe1a.atlassian.net/browse/IOA-1326)). Ein Review in der Pipeline ist keine Pflicht: Nach der Sprecherzuordnung lässt sich exportieren, unsichere Stellen bleiben markiert. Begründung: [TOOL-60-Bericht](docs/pilot/TOOL-60-bewertung.md).

`transcript review-export <gruppe>/<ordinal> [--all] [--force]` schreibt die Kandidaten, die noch zu entscheiden sind, als Tabelle nach `work/<gruppe>/<ordinal>/review/review.csv` (`transcript.review_sheet`). Gelesen werden `candidates.json` und `decisions.json`, beide bleiben unverändert. Fehlt die Kandidatendatei, verweist der Befehl auf `transcript assess`.

- **Umfang:** standardmäßig die Status `open` und `deferred`. Ein Kandidat mit veralteter Entscheidung zählt als `open`. Mit `--all` kommen alle Kandidaten dazu, entschiedene mit Status, Zieltext und Notiz. Sichere Passagen erscheinen nie, sie sind keine Kandidaten.
- **Reihenfolge:** chronologisch nach Segment und Passage. Gleiche Daten ergeben byteweise dieselbe Datei, sie enthält keinen Exportzeitpunkt. Die Spalte `order` nennt die Position in der Review-Reihenfolge der Kandidaten (`uncertain` und starke Hinweise zuerst). Wer nach ihr sortiert, hört die wichtigsten Stellen zuerst.
- **Format für deutsches Excel:** Trennzeichen `;`, UTF-8 mit BOM, Zeilenende CRLF. Die Datei öffnet per Doppelklick mit richtigen Spalten und Umlauten. Mehrzeilige Zellen stehen in Anführungszeichen. LibreOffice liest das ebenso.
- **Formelschutz:** Eine Freitextzelle (`text`, `hints`, `target_text`, `note`), die mit `=`, `+`, `-` oder `@` beginnt, bekommt ein führendes `'`, damit Excel sie nicht als Formel liest. Der [Review-Import](#review-import) entfernt das Zeichen wieder. Das Transkript selbst bleibt unverändert, `text` ist nur eine Anzeigekopie.
- **Kein stilles Überschreiben:** Eine vorhandene `review.csv` kann ausgefüllte, noch nicht importierte Entscheidungen enthalten. Der Befehl bricht dann ab, `--force` ersetzt sie.

| Spalte | Inhalt |
| --- | --- |
| `id` | Kandidaten-ID, z. B. `s01-p0042` |
| `start`, `end` | Session-Zeit `HH:MM:SS.mmm`, leer ohne Zeit |
| `segment`, `segment_start` | Segment und Zeit im Segment-WAV, zum Suchen im Audio |
| `speaker` | Sprecher-Label, ohne Person |
| `level` | `needs_review` oder `uncertain` |
| `order` | Position in der Review-Reihenfolge |
| `reasons` | Gründe mit gesehenem Wert und Schwelle, z. B. `low_confidence 0.333/0.2` |
| `missing` | fehlende Signalarten |
| `hints` | je Hinweis Signal, gehörte Wörter und Archiv-Einträge mit Typ, ID, Begriff, Art und Stufe, `ambiguous` bei mehreren |
| `text` | erkannter Text, unverändert |
| `status` | Review-Status (siehe [Review-Entscheidungen](#review-entscheidungen)) |
| `target_text` | richtiger Wortlaut, nur bei `corrected` |
| `note` | Notiz |
| `earlier_decision` | eine veraltete Entscheidung zu älterem Transkript, etwa `corrected 2027-02-01T…, older transcript`; ihr Zieltext wird nicht übernommen |
| `version` | Fassung des Transkripts, die die Zeile zeigt |

Der [Review-Import](#review-import) liest nur `id`, `status`, `target_text`, `note` und `version`. Alle anderen Spalten dienen der Anzeige. Verwaiste Entscheidungen haben keinen Kandidaten mehr und stehen deshalb nicht in der Tabelle. Die Konsole nennt ihre IDs, sonst zeigt sie nur Zahlen, etwa `review sheet: 61 row(s): 7 deferred, 54 open`. Die Datei enthält erkannten Text, Archivnamen und Notizen und bleibt unter `work/`.

## Review-Import

`transcript review-import <gruppe>/<ordinal>` liest die ausgefüllte `review/review.csv` zurück und speichert die Entscheidungen in `review/decisions.json` (`transcript.review_import`). `candidates.json` und das Transkript werden nur gelesen. Fehlt die Kandidatendatei, verweist der Befehl auf `transcript assess`, fehlt die Tabelle, auf `transcript review-export`. Danach lassen sich die Entscheidungen ohne die CSV laden.

- **Gelesen:** nur `id`, `status`, `target_text`, `note` und `version`. Reihenfolge und weitere Spalten sind egal, das Trennzeichen (`;` oder `,`) wird an der Kopfzeile erkannt. Zellen werden getrimmt, ein leerer Status gilt als `open`, Groß- und Kleinschreibung des Status zählt nicht. Leere Zeilen, auch `;;;`-Zeilen, werden übersprungen.
- **Unverändert ist keine Entscheidung:** Stimmen Status, Zieltext und Notiz einer Zeile mit der geltenden Entscheidung überein (ohne Entscheidung: `open` und leer), bleibt alles, wie es ist, samt Zeitpunkt. Eine unverändert zurückgelesene Tabelle ändert nichts. Wer dieselbe Datei zweimal importiert, ändert beim zweiten Mal ebenfalls nichts.
- **Fehlerhafte Zeilen:** Sie werden gemeldet und ausgelassen. Die übrigen Zeilen werden trotzdem gespeichert, der Befehl endet mit Exit-Code 2. Fehler sind: fehlende oder unbekannte ID, ungültiger Status, `corrected` ohne Zieltext, ein Zieltext bei anderem Status und eine geänderte Zeile, deren `version` nicht mehr die aktuelle Fassung des Transkripts ist. In diesem letzten Fall neu exportieren. Unberührte Zeilen eines älteren Exports sind kein Fehler, auch wenn ihre ID nach einem Schnitt am Sprecherwechsel (TOOL-96) keine oder eine andere Passage bezeichnet. Ob eine solche Zeile unberührt ist, entscheidet die Entscheidung, die auf ihrer eigenen Fassung galt, nicht der heutige Kandidat gleicher ID.
- **Ganze Tabelle abgelehnt:** wenn sie unlesbar ist, eine der fünf Spalten fehlt oder eine ID zweimal vorkommt. Dann ist unklar, welche Zeile gilt. `decisions.json` bleibt unverändert.
- **Formelschutz:** Ein führendes `'` vor `=`, `+`, `-` oder `@` in `target_text` und `note` wird entfernt. Ein anderes führendes `'` bleibt stehen.
- **Konsole:** Fehlermeldungen nennen Datei, Tabellenzeile (Kopfzeile = 1), ID und Feld, nie einen Zellinhalt, etwa `row 7 (s01-p0042): field 'target_text' required for corrected`. Eine Zelle, die nicht wie eine ID aussieht, erscheint als `invalid id`. Die Zusammenfassung zeigt nur Zahlen, etwa `review import: 3 decision(s): 1 confirmed, 2 corrected, 58 unchanged, 1 left out`. `decisions.json` wird nur bei einer Änderung geschrieben, atomar.
- `review.csv` bleibt nach dem Import liegen. Ein neuer Export braucht deshalb `--force`.
- Am Ende schreibt der Import die [Hörfehler-Vorschläge](#hörfehler-vorschläge) neu.

## Hörfehler-Vorschläge

Nach jedem erfolgreichen [Review-Import](#review-import) sammelt `transcript review-import` aus den Korrekturen neue Hörfehler als Vorschlag für Narrata (`transcript.variant_suggestions`). Die Spielleitung kann sie dort unter „Bekannte Hörfehler“ (`asr_variants`) pflegen. Übernommen wird nichts automatisch, Entscheidungen und Transkript bleiben unverändert. Die Datei `work/<gruppe>/<ordinal>/review/asr-variant-suggestions.json` (`format_version: 1`) entsteht bei jedem Import neu, auch wenn sich keine Entscheidung geändert hat.

- **Quelle:** nur geltende `corrected`-Entscheidungen. Veraltete und verwaiste zählen nicht (siehe [Review-Entscheidungen](#review-entscheidungen)).
- **Ableitung:** Erkannter Text und `target_text` werden wortweise verglichen. Groß- und Kleinschreibung und Satzzeichen am Wortrand zählen dabei nicht. Ein Vorschlag entsteht, wenn eine Ersetzung bis zu 4 erkannte Wörter genau durch Namen oder Alias eines Glossar-Eintrags ersetzt. Die Variante ist die erkannte Wortfolge mit ihrer Schreibung, ohne Satzzeichen am Rand. Reine Einfügungen und Auslassungen sind keine Hörfehler. Zieht der Vergleich ein Nachbarwort in die Ersetzung, steht es mit in der Variante, etwa „der Kwendolin“ statt „Kwendolin“. Deshalb ist es nur ein Vorschlag.
- **Nicht vorgeschlagen:** eine Variante, die der Eintrag schon als Name, Alias oder Hörfehler führt (gezählt als `known`), außerdem Ereignisse, weil Narrata dort keine Hörfehler führt. Eine Korrektur, die kein Glossar-Begriff ist, zählt als `no_term`.
- **Mehrdeutig:** Tragen mehrere Einträge den korrigierten Begriff, nennt der Vorschlag alle mit `ambiguous: true` und wählt keinen aus. Benennt die Variante schon einen anderen Eintrag, steht der unter `also_names`, mit Typ, ID und Art.
- **Pro Vorschlag:** `variant`, `entries` (Typ, Archiv-ID, Begriff in Narratas Schreibung, Feld wie `name` oder `aliases[0]`), `ambiguous`, `also_names` und `decisions` (Kandidaten-ID und Zeitpunkt jeder Entscheidung, aus der er stammt). Gleiche Variante mit gleichen Einträgen ergibt einen Vorschlag.
- **Dateikopf:** Session, Snapshot-Kennung, Zielfeld `asr_variants` und `counts` (`corrected`, `suggested`, `known`, `no_term`). Gezählt wird `corrected` pro Entscheidung, `known` und `no_term` pro Ersetzung. Ein Zeitstempel fehlt absichtlich: gleiche Entscheidungen und gleicher Snapshot ergeben byteweise dieselbe Datei.
- **Ohne Korrekturen** entsteht die Datei mit leerer Liste `suggestions: []`.
- **Ohne Snapshot** entsteht keine Datei, eine vorhandene wird entfernt, und die Konsole verweist auf `transcript snapshot`. Der Import endet trotzdem normal. Ist der Snapshot ungültig, bleiben die importierten Entscheidungen gespeichert, der Befehl meldet den Fehler und endet mit Exit-Code 2.

Die Datei enthält erkannten Text und Archivnamen und bleibt unter `work/`. Die Konsole zeigt nur Zahlen, etwa `asr variant suggestions: 2 new, 1 known, 3 without glossary term`. In Narrata übernimmt `scripts/artisan transcript:import-asr-variants <datei>` die Vorschläge einzeln nach Rückfrage (IOA-1285).

## Arbeitsfassung

`transcript working <gruppe>/<ordinal>` leitet aus Referenztranskript, [Review-Entscheidungen](#review-entscheidungen) und [Sprecherzuordnung](#sprecherzuordnung) die Arbeitsfassung der Session ab (`transcript.working`). Sie ist die Grundlage des Exports (TOOL-69). Gelesen werden die Referenztranskripte, die Bewertungen, `decisions.json`, `speakers/assignment.json` und der [Wissens-Snapshot](#wissens-snapshot). Keine dieser Dateien wird verändert. Passt eine Bewertung nicht zum Transkript, verweist der Befehl auf `transcript assess`. Fehlt der Snapshot, verweist er auf `transcript snapshot`.

```bash
transcript working beispielgruppe/042
```

Jede Passage des Referenztranskripts wird ein Block, in Aufnahmereihenfolge:

| `origin` | Wann | `text` |
| --- | --- | --- |
| `automatic` | die Passage ist kein Review-Kandidat | erkannter Text |
| `decided` | eine geltende Entscheidung `confirmed` oder `kept` | erkannter Text |
| `decided` | eine geltende Entscheidung `corrected` | `target_text` |
| `decided` | eine geltende Entscheidung `unintelligible` | `null` |
| `open` | Kandidat ohne geltende Entscheidung, oder `open`/`deferred` | erkannter Text |

- **Pro Block:**
  - `segment`, `passage`
  - `start_ms`, `end_ms` (segmentlokal wie im Referenztranskript; die Session-Zeit bildet der Export)
  - `level` (die Stufe der [Unsicherheitsbewertung](#unsicherheitsbewertung))
  - `origin`, `status` (`null` bei `automatic`)
  - `asr_text` (immer der erkannte Text, unverändert), `text`
  - `speaker` mit `label`, `assigned` und `user_id`
  - `asr_passage` (Nummer der Backend-Passage, aus der der Block am Sprecherwechsel geschnitten wurde, TOOL-96) und `asr_speaker` (Mehrheitslabel dieser ganzen Backend-Passage). Der Export prägt daraus die Passagen-ID.
- **Sprecher:** Das Label bleibt immer stehen. Eine gültig zugeordnete Person kommt mit `assigned: person` und `user_id` dazu. Alles andere bleibt `open`, `unknown` oder `multiple` ohne `user_id`. Ohne `assignment.json` sind alle Labels `open`, und die Konsole verweist auf `transcript speakers`. Segmente ohne Diarisierung tragen `label: null`.
- **Nie angewendet:** veraltete und verwaiste Entscheidungen, nicht anwendbare Einträge der Sprecherzuordnung und Segmente ohne Transkript. Sie stehen unter `findings` mit `kind`:
  - `stale_decision` und `orphaned_decision`, mit Segment und Passage;
  - `speaker_entry`, mit Eintragsnummer und `speaker_kind`;
  - `missing_segment`.
- **Gleiche Eingaben, gleiche Datei:** Es gibt keinen Zeitstempel. Unter `inputs` stehen Snapshot-Kennung, pro Segment `reference_processed_at` und `labels_version` sowie die SHA-256 von `decisions.json` und `assignment.json` (`null` ohne Datei). Ein erneuter Lauf mit unveränderten Eingaben ergibt byteweise dieselbe Datei.
- **Exit-Code:** `0` heißt geschrieben ohne Funde, `1` geschrieben mit Funden, `2` Fehler. Offene Blöcke sind kein Fund. Sie werden nur gezählt.

Die Datei `work/<gruppe>/<ordinal>/working/transcript.json` (`format_version: 2`, seit TOOL-96 mit `asr_passage` und `asr_speaker`; eine Datei der Version 1 lehnen Bericht und Export ab, `transcript working` schreibt sie neu) enthält Text und User-IDs und bleibt unter `work/`. Die Konsole zeigt nur Zahlen sowie Segment-, Passagen- und Eintragsnummern, etwa `working version: 539 block(s): 482 automatic, 41 decided, 16 open`.

## Markierungen

Was die [Arbeitsfassung](#arbeitsfassung) offen lässt, wird an einer Stelle markiert (`transcript.markers`): TXT, DOCX (TOOL-51, TOOL-52) und der JSON-Export (TOOL-69) übernehmen dieselben Regeln, kein Exporter hat eigene. Die Markierungen werden beim Lesen aus jedem Block abgeleitet und nicht gespeichert. Kein Schritt setzt Ersatztext für eine ungeklärte Stelle ein.

| Art | Wann | So erscheint der Block |
| --- | --- | --- |
| `unintelligible` | geltende Entscheidung `unintelligible` | `[unverständlich 01:42:17]`, ohne Text |
| `unresolved` | `origin: open` (noch nicht entschieden, `open`, `deferred` oder veraltete Entscheidung) | erkannter Text, dahinter `[unklar 01:42:17]` |
| `speaker_unclear` | Sprecher `unknown` | Text, dahinter `[Sprecher unklar 01:42:17]` |
| `crosstalk` | Sprecher `multiple` | Text, dahinter `[durcheinander 01:42:17]` |
| `gap` | nur aus dem Contract, die Pipeline schreibt ihn nie | `[Lücke 01:42:17]` |

- **Unverständlich und offen:** Eine als unverständlich entschiedene Stelle ist endgültig und zeigt keinen Text. Eine offene Stelle zeigt den erkannten Text, die Markierung sagt, dass er ungeprüft ist.
- **Zeit:** Session-Zeit des Blockanfangs (siehe [Referenzformat](docs/referenzformat.md#session-zeit)), auf die Sekunde abgerundet, damit man an oder vor der Stelle landet. Ohne Startzeit fehlt sie: `[unverständlich]`.
- **Mehrere Markierungen:** erst die zum Text, dann die zum Sprecher, etwa `[unverständlich 01:42:17] [durcheinander 01:42:17]`.
- **Nicht markiert:** ein Sprecher, der noch nicht zugeordnet ist (`open`; die Konsole von `transcript working` zählt ihn), und eine Passage ohne Sprecher-Label. Sonst trüge ohne `assignment.json` jeder Block eine Markierung.
- **Maschinenlesbar:** Jede Markierung hat `kind` und `at_ms` (Session-Zeit in ms oder `null`). `unintelligible`, `speaker_unclear` und `crosstalk` heißen wie die Marker im Narrata-Contract (IOA-1214). `unresolved` ist dort kein Marker, sondern `review_status: open`. Die Renderer des Exports beschriften die Contract-Marker über `markers.contract_marker_label`, auch `gap`, den der Contract kennt, die Pipeline aber nie schreibt.

## Abschlussbericht

`transcript report <gruppe>/<ordinal>` beschreibt die gespeicherte [Arbeitsfassung](#arbeitsfassung) einer Session (`transcript.report`). Er zeigt, wie vollständig sie ist, wie viel Review und Sprecherzuordnung gebraucht haben und womit sie entstanden ist. Der Bericht zählt und misst. Eine Genauigkeit wird nicht gemessen, also gibt er auch keine Prozentzahl dafür aus.

```bash
transcript working beispielgruppe/042
transcript report beispielgruppe/042
```

Die Arbeitsfassung muss aktuell sein: Der Befehl baut sie aus den Dateien unter `work/` neu und vergleicht. Weicht sie ab oder fehlt sie, verweist er auf `transcript working`. So beschreibt der Bericht genau den Stand, den der Export (TOOL-69) übernimmt.

| Abschnitt | Inhalt |
| --- | --- |
| `recording` | Gesamtdauer; pro Segment Dauer und Zustand `transcribed`, `failed` (mit Fehlerklasse und `retryable`) oder `missing` |
| `passages` | Blöcke gesamt und je `origin`, Dauer der automatisch übernommenen Blöcke, Blöcke ohne Zeit |
| `review` | Kandidaten gesamt und je Stufe, bewertete Audiodauer, Kandidaten pro Stunde, entschiedene je Status (`confirmed`, `corrected`, `unintelligible`, `kept`), offene je `open`/`deferred` |
| `markers` | Anzahl je [Markierung](#markierungen) |
| `speakers` | diarisierte Segmente; Labels pro Segment mit Zuordnung und Redezeit; Zahl verschiedener Personen; `effort_minutes` aus `assignment.json` (`null` = nicht erfasst) |
| `findings` | Funde der Arbeitsfassung je `kind` |
| `runtime` | pro transkribiertem Segment `asr_ms` und `diarization_ms` (`null` = nicht erfasst oder ohne Diarisierung), dazu die Summen der erfassten Zeiten (TOOL-59). Gemessen ist der Modellaufruf, mit dem die gespeicherte Datei entstand, ohne das Laden des Modells. Eine wiederverwendete Datei behält ihre Zeit. Was ein Lauf wiederverwendet hat, steht in `work/<gruppe>/<ordinal>/pipeline.log` |
| `pipeline` | Werkzeugversion; ASR, Diarisierung und Schwellenwerte, gleiche Konfigurationen mit ihren Segmenten zusammengefasst; Snapshot-Kennung und Contract-Version des Transkriptionskontexts |
| `gaps` | was das Transkript unvollständig lässt: `failed_segment`, `missing_segment`, `open_passages`, `working_findings`, `open_speakers` (Sprecher-Labels ohne Zuordnung, auch wenn die Zuordnung ganz fehlt) |
| `notes` | fehlende Angaben, die das Transkript nicht unvollständig machen: `no_diarization`, `no_assignment`, `effort_not_recorded`, `untimed_passages`, `segment_without_hints`, `snapshot_differs`, `runtime_not_recorded` (ASR- oder Diarisierungsdatei ohne Rechenzeit, etwa von vor TOOL-59) |

- **Personen:** Redezeit gibt es nur pro Label, nie pro Person (siehe [Datenschutz](docs/datenschutz.md)). Personen erscheinen nur als Anzahl, ohne Namen und User-ID. Die Redezeit ist die Summe der Passagendauern nach dem Mehrheitslabel der Passage, nicht die Sprechzeit aus der Diarisierung.
- **Ablage:** `output/<gruppe>/<ordinal>/report.json` (`format_version: 2`, seit TOOL-59 mit `runtime`; ein Bericht der Version 1 gilt als veraltet und wird von `transcript report` oder `process` neu geschrieben) und `report.md`, ein kurzer deutscher Bericht mit Tabellen und ausgeschriebenen Lücken und Hinweisen. Beide enthalten keinen Transkripttext, keine Namen und keine User-IDs, nur Sprecher-Labels wie `SPEAKER_00`. Sie liegen dort, wo TXT, DOCX und der JSON-Export hinkommen, und lassen sich mit ihnen archivieren.
- **Export:** Ohne `format_version` und `session` ist `report.json` das `stats`-Objekt des JSON-Exports. Narrata wertet es nicht aus.
- **Gleiche Eingaben, gleiche Dateien:** Es gibt keinen Zeitstempel.
- **Exit-Code:** `0` ohne Lücken, `1` mit Lücken, `2` Fehler. Die Konsole zeigt nur Zahlen, Codes und Segmentnummern, etwa `report: 539 passage(s), 57 candidate(s), 41 decided, 16 open` und `gap: open_passages (segment 1, 2)`.

## JSON-Export

`transcript export <gruppe>/<ordinal>` schreibt die gespeicherte [Arbeitsfassung](#arbeitsfassung) als strukturiertes Transkript nach Narrata-Contract v1 (IOA-1214) nach `output/<gruppe>/<ordinal>/transcript.json` (`transcript.export`). Narrata importiert diese Datei (IOA-1218), die [TXT-Ausgabe](#txt-ausgabe) und die [DOCX-Ausgabe](#docx-ausgabe) rendern aus ihr.

```bash
transcript working beispielgruppe/042
transcript export beispielgruppe/042
```

- **Contract:** Das Schema gehört Narrata. `src/transcript/contracts/transcript-v1.schema.json` ist eine Kopie (Stand Contract 1.3, ios-archiv `b1fa375ef`), deren Herkunft und SHA-256 in `transcript.contract` stehen; ein Test prüft beides. Vor dem Schreiben prüft `contract.validate` die Datei gegen das Schema und die Regeln jenseits davon (bekannte Major, eindeutige IDs, chronologisch, `end` nicht vor `start`, Label in `speakers`; bei `source.recordings` außerdem Version ab 1.1, erste Aufnahme gleich `source` mit `starts_at` 0, `starts_at` nie fallend, jede Passage beginnt in einer Aufnahme; `layers.it_ot`/`stats.it_ot` erst ab 1.2, `source.kind`/`source.format` erst ab 1.3; außerhalb eines Uploads kein `null` in Zeiten, Konfidenz, Markern, Audio-Feldern oder `pipeline` und keine Positions-IDs `u-…`). Die übrigen Regeln zur IT/OT-Schicht und zu Uploads prüft Narrata beim Import, die Pipeline schreibt beides nicht. Bei einem Verstoß wird nichts geschrieben.
- **Grundlage:** wie beim [Abschlussbericht](#abschlussbericht) die aktuelle Arbeitsfassung. `stats` ist der Bericht.
- **Aufnahmen und Version:** Eine Aufnahme sind die aufeinanderfolgenden Segmente aus derselben Datei in `input/`. Bei einer Aufnahme ist `contract_version` `"1.0"`, und `source` nennt Dateiname, Länge und SHA-256 der Aufnahme. Bei mehreren Aufnahmen ist sie `"1.1"` (IOA-1287): `source` nennt die erste, `source.recordings[]` alle in Sitzungsreihenfolge, jede mit `starts_at`, ihrem Beginn auf der Session-Zeitachse. Pausen zwischen den Aufnahmen sind unbekannt, deshalb liegen sie lückenlos hintereinander.
- **Sitzung:** `session.group` kommt aus `narrata.groups` der Konfiguration, Ordinal, `play_session_id` und Datum aus dem Manifest. Fehlt der Eintrag für die Gruppe, bricht der Export ab.
- **Sprecher:** Labels gelten pro Segment, im Contract für die Sitzung, daher `s01-SPEAKER_00`. Passagen ohne Label heißen `unlabelled`. In `speakers` steht nur bei einer zugeordneten Person `participant_id` (User-ID) und `display_name` aus dem Wissens-Snapshot; `open`, `unknown`, `multiple` und `unlabelled` sind `null`.
- **Passagen-ID:** `p-<Sitzungsstart in ms, 8-stellig>-<Slug des Labels>`, etwa `p-00734120-s01-speaker-00`. Ist die ID schon vergeben, kommt `-2`, `-3` dazu. Jeder Export ergibt dieselben IDs, wie der Contract es verlangt, denn Start und Label stammen aus dem Referenztranskript, das kein Review ändert. Der Export liest dafür keine frühere Datei unter `output/`.
  - **Geteilte Passagen (TOOL-96):** Der erste Teil einer am Sprecherwechsel geteilten Backend-Passage bekommt seine ID aus Start und Mehrheitslabel der ganzen Backend-Passage (`asr_speaker`). Das ist genau die ID, die die Passage vor dem Schnitt hatte, auch wenn der Teil selbst ein anderes Label trägt. Die übrigen Teile bekommen eine neue ID aus eigenem Start und Label. Erste Teile werden zuerst geprägt, damit kein späterer Teil ihre ID belegt.
  - **Neue IDs:** Nur neu transkribieren oder neu diarisieren mit dem Modell kann Start oder Mehrheitslabel einer Backend-Passage ändern und damit ihre ID. Narrata lehnt den Import dann ohne `--replace` ab und nennt die fehlenden Keys.
- **Zeit:** `start`, `end` und `markers[].at` in Sekunden Session-Zeit, höchstens drei Nachkommastellen.

| Arbeitsfassung | Contract |
| --- | --- |
| `level` | `confidence_tier`, unverändert |
| `origin: automatic` | `review_status: unreviewed` |
| entschieden `confirmed`, `kept` | `confirmed` |
| entschieden `corrected`, `unintelligible` | `corrected` |
| `origin: open` | `open`, ohne Marker |
| [Markierung](#markierungen) `unintelligible`, `speaker_unclear`, `crosstalk` | `markers[]` mit gleichem `type` |
| `text` (`null` bei `unintelligible`) | `text` (`""` bei `unintelligible`) |
| `asr_text` | `asr_text`, nur wenn es vom Text abweicht, sonst `null` |

- **Leer in v1:** `review_note` (`null`), `knowledge_hints` und `layers` (`[]`, `{}`). `segment_ref` ist `segment-NN`, wenn die Sitzung mehr als ein Segment hat, sonst `null`.
- **Verweigert:** eine Passage ohne Start oder Ende (der Contract verlangt beide, nichts wird ergänzt), eine `play_session_id` oder User-ID, die keine ganze Zahl ist, und eine leere Arbeitsfassung.
- **Gleiche Eingaben, gleiche Datei:** sortierte Keys, kein Zeitstempel.
- **Daten:** Die Datei enthält Text, Anzeigenamen und User-IDs. Sie bleibt unter `output/` und geht nur über den Import nach Narrata. Die Konsole zeigt nur Zahlen, Codes und den Pfad, etwa `export: 539 passage(s), 16 open, 5 speaker label(s)`. Fehlermeldungen nennen Segment, Passage, JSON-Pfad und Regel, nie einen Wert.
- **Exit-Code:** `0` geschrieben, auch mit offenen Passagen (die Lücken aus dem Bericht stehen auf stderr), `2` Fehler oder Verweigerung.

## TXT-Ausgabe

`transcript txt <gruppe>/<ordinal>` rendert den [JSON-Export](#json-export) als Text zum Lesen und Archivieren nach `output/<gruppe>/<ordinal>/transcript.txt` (`transcript.rendering`).

```bash
transcript export beispielgruppe/042
transcript txt beispielgruppe/042
```

```
[00:00:30] Spielleitung
Ihr erreicht Rabenfurt kurz nach Sonnenuntergang. Der Fluss steht hoch.

[00:00:35] Mira
Ich schaue mich nach einer Herberge um. [unklar 00:00:35]

[00:01:02] s01-SPEAKER_04 (nicht zugeordnet)
[unverständlich 00:01:02]
```

- **Quelle:** nur `transcript.json`. Der Befehl prüft die Datei vorher wie der Export gegen den Contract und rendert eine ungültige Datei nicht, ebenso wenig einen Upload (`source.kind = upload`, Contract 1.3), der nicht aus der Pipeline stammt. Arbeitsdateien unter `work/` liest er nicht, so zeigen TXT und Narrata denselben Stand. Nach weiterem Review also erst `transcript working` und `transcript export`, dann `transcript txt`.
- **Absätze:** ein Absatz je Sprecherwechsel, dazwischen eine Leerzeile. Zwei Labels derselben Person hintereinander bilden einen Absatz.
- **Sprecher:** eine zugeordnete Person mit ihrem Anzeigenamen, sonst das Label mit `(nicht zugeordnet)`. Kennt der Snapshot den Namen einer zugeordneten Person nicht, steht dort `(zugeordnet, ohne Namen)`.
- **Zeitstempel:** nach `render.timestamps` (siehe [Konfiguration](#konfiguration)). `turn` setzt die Zeit des Absatzanfangs in die Kopfzeile, `passage` schreibt jede Passage in eine eigene Zeile mit ihrer Zeit. Die Zeit ist die Session-Zeit, auf die Sekunde abgerundet.
- **Markierungen:** wie unter [Markierungen](#markierungen). Eine offene Passage (`review_status: open`) erhält `[unklar …]` an ihrem Anfang, danach folgen die Marker der Datei in ihrer Reihenfolge. Eine Passage ohne Text zeigt nur ihre Markierungen.
- **Wortlaut:** Der Text steht wie im Export. Nur Zeilenumbrüche und mehrfache Leerzeichen innerhalb einer Passage werden zu einem Leerzeichen.
- **Keine Metadaten:** Sitzung, Pipeline und Statistik stehen in `transcript.json` und `report.md`, nicht im Text.
- **Datei:** UTF-8 ohne BOM, Zeilenende `\n`. Sie wird bei jedem Lauf ersetzt, weil sie abgeleitet ist. Gleicher Export und gleiche Regel ergeben eine byte-gleiche Datei.
- **Daten:** Die Datei enthält Text und Anzeigenamen und bleibt unter `output/`. Die Konsole zeigt nur Zahlen und den Pfad, etwa `txt: 539 passage(s), 212 paragraph(s), 16 open`.
- **Exit-Code:** `0` geschrieben, auch mit offenen Passagen, `2` Fehler oder Verweigerung, etwa ohne `transcript.json`.

## DOCX-Ausgabe

`transcript docx <gruppe>/<ordinal>` rendert den [JSON-Export](#json-export) als Word-Dokument für Archiv und redaktionelle Arbeit nach `output/<gruppe>/<ordinal>/transcript.docx` (`transcript.docx_render`).

```bash
transcript export beispielgruppe/042
transcript docx beispielgruppe/042
```

- **Gleicher Inhalt wie TXT:** Quelle, Absätze, Sprecher, Zeitstempel (`render.timestamps`), Markierungen und Wortlaut folgen denselben Regeln wie bei der [TXT-Ausgabe](#txt-ausgabe), und beide nutzen dasselbe Layout aus `transcript.rendering`. Jeder Absatz im Dokument liest sich wie eine Zeile der TXT-Datei.
- **Kopf:** Überschrift `Transkript <gruppe>/<ordinal>`, darunter `Sitzung <ordinal> · <Datum>` und klein Backend und Modell, Wissens-Snapshot, Contract-Version sowie Narrata-Gruppe und -Spielsitzung. Contract v1 kennt keinen Sitzungstitel.
- **Formatvorlagen:** Sprecherzeilen fett im Absatzstil `Speaker`. Ein Label (nicht zugeordnet oder ohne Namen) ist zusätzlich kursiv und grau (`SpeakerLabel`), ein Personenname nicht. Markierungen stehen kursiv, dunkelrot und grau hinterlegt (`Marker`) und fallen auch im Schwarzweißdruck auf. Zeitstempel sind grau (`Time`). Die Stile lassen sich in Word anpassen.
- **Datei:** ein schlankes DOCX-Paket aus der Standardbibliothek, ohne zusätzliche Abhängigkeit. Die Dokumenteigenschaften sind fest (Titel `Transkript`, Autor `narrata-transcript`) und tragen weder Zeit noch Benutzer noch Rechnernamen. Gleicher Export und gleiche Regel ergeben eine byte-gleiche Datei. Zeichen, die XML nicht erlaubt (Steuerzeichen), fallen weg; sonst bleibt der Text wie im Export.
- **Daten:** Die Datei enthält Text und Anzeigenamen und bleibt unter `output/`. Die Konsole zeigt nur Zahlen und den Pfad, etwa `docx: 539 passage(s), 212 paragraph(s), 16 open`.
- **Exit-Code:** `0` geschrieben, auch mit offenen Passagen, `2` Fehler oder Verweigerung, etwa ohne `transcript.json`.

## Konfiguration

Die Einstellungen stehen in `config/config.yaml`. Die Datei ist lokal und nicht im Repo, ebenso alles andere unter `config/` außer `config/example.yaml`. `transcript config` zeigt die wirksamen Werte, `transcript config --config <pfad>` liest eine andere Datei. Fehlende Pflichtwerte, ungültige Werte und unbekannte Schlüssel enden mit einer Meldung, die Datei und Schlüssel nennt.

| Schlüssel | Pflicht | Default | Bedeutung |
| --- | --- | --- | --- |
| `language` | ja | | Sprache der Aufnahmen als zweistelliger Code, z. B. `de` |
| `paths.root` | ja | | Wurzel für `input/`, `work/`, `output/`; ein relativer Pfad gilt ab dem Projektordner, auch in einer Datei aus `--config` |
| `segmentation.length_seconds` | nein | `null` | bleibt `null`: Das V0.1-Backend braucht keine eigene Segmentierung ([TOOL-62](docs/spikes/TOOL-62-asr-vergleich.md)); nur für ein Backend, das in Blöcken arbeiten muss |
| `segmentation.overlap_seconds` | nein | `null` | wie oben; muss kleiner als die Segmentlänge sein |
| `audio.sample_rate` | nein | `16000` | Abtastrate der extrahierten Audiospur in Hz; die Spur ist immer WAV mit 16 bit PCM |
| `audio.channels` | nein | `1` | Kanäle der extrahierten Audiospur: `1` mono, `2` stereo |
| `asr.model` | nein | `large-v3-turbo` | Modellname von faster-whisper oder ein lokales Modellverzeichnis mit `model.bin` und `tokenizer.json` |
| `asr.device` | nein | `auto` | `auto` nimmt die GPU, wenn eine erreichbar ist, sonst die CPU; `cpu` oder `cuda` erzwingen das Gerät |
| `asr.compute_type` | nein | `null` | `null`: `float16` auf der GPU, `int8` auf der CPU; sonst ein CTranslate2-Typ wie `int8_float16` |
| `asr.beam_size` | nein | `5` | Strahlbreite der Suche; VAD, Wortzeiten und `condition_on_previous_text: false` sind fest |
| `asr.retries` | nein | `2` | weitere Versuche pro Segment nach `ResourceError` oder `BackendRuntimeError`, `0` bis `5`; `0` schaltet die Wiederholung ab |
| `asr.hotwords` | nein | `true` | Keywords aus dem Snapshot als Hotwords an Whisper, nur bei Turbo-Modellen; eine Liste unter 110 Tokens geht auch bei `true` nicht an Whisper ([TOOL-81](docs/spikes/TOOL-81-hotwords.md)); `false` schaltet die Hotwords ganz ab |
| `asr.level_filter` | nein | `loudnorm` | Pegelausgleich vor der Erkennung: `loudnorm` oder `none` (zweistufig, Kopie unter `audio/level/`); die Diarisierung liest immer das Roh-WAV; ein Wechsel lässt gespeicherte Transkripte neu entstehen ([Spracherkennung](#spracherkennung)) |
| `diarization.model` | nein | `pyannote/speaker-diarization-community-1` | Modellname auf Hugging Face oder ein lokales Verzeichnis mit `config.yaml`; nur aus dem lokalen Cache |
| `diarization.device` | nein | `auto` | wie `asr.device` |
| `diarization.retries` | nein | `2` | wie `asr.retries` |
| `narrata.url` | nein | `null` | Basis-URL des Narrata-Hosts für `transcript context`; `https`, `http` nur für `localhost`, ohne Zugangsdaten und Query |
| `narrata.groups` | nein | `{}` | Gruppen-ID in Narrata je Gruppen-Slug, z. B. `beispielgruppe: 12`; für Kontextabruf und JSON-Export nötig |
| `narrata.recent_sessions` | nein | `3` | Fenster der Stufe `recent`: die letzten `n` Sitzungen, diese eingeschlossen, `1` bis `20` |
| `narrata.archive_limit` | nein | `500` | Höchstzahl der Glossar-Einträge der Stufe `archive`, `0` bis `2000` |
| `knowledge.keyword_budget` | nein | person 15, place 10, organisation 5, artifact 5, event 3, lore 3 | Höchstzahl der Keyword-Einträge je Typ aus den Stufen `session` und `recent`; Spielfiguren zählen nicht mit, ein fehlender Typ behält seinen Default, `0` heißt keiner |
| `review.similar.min_ratio` | nein | `0.85` | Mindestähnlichkeit der Schreibung für einen Hinweis `similar`, `0` bis `1` |
| `review.similar.min_length` | nein | `4` | Mindestlänge von Begriff und Wortfolge in Buchstaben, `1` bis `50` |
| `review.similar.max_length_deviation` | nein | `0.3` | höchste Längenabweichung als Anteil der Begriffslänge, `0` bis `0.9` |
| `review.uncertainty.*` | nein | siehe `config/example.yaml` | Schwellen der [Unsicherheitsbewertung](#unsicherheitsbewertung): `word_low` (0,8), `word_very_low` (0,2), `low_share_review` (0,2), `low_share_uncertain` (0,5), `no_speech_prob` (0,6), `avg_logprob` (−0,5), `compression_ratio` (2,4), `gap_ms` (2500), `min_words_per_second` (1,0), `crosstalk_ms` (1000), `wordless_speech_ms` (2000), `wordless_word_cap_ms` (1000), `similar_level` (`needs_review`), `similar_sound_level` (`confident`), `similar_archive_level` (`confident`); `word_very_low` darf `word_low` nicht übersteigen, `low_share_review` nicht `low_share_uncertain` |
| `render.timestamps` | nein | `turn` | Zeitstempel im gerenderten Transkript (TXT): `turn` an jedem Sprecherwechsel, `passage` an jeder Passage |
| `playback.filter` | nein | `false` | ffmpeg-Filterkette, mit der `speakers --assign` die [Hörproben](#sprecherzuordnung) abspielt, z. B. `highpass=f=80,afftdn=nf=-25` bei verrauschten Aufnahmen; `false` spielt das Rohsignal. Wirkt nur auf die Wiedergabe |
| `debug` | nein | `false` | schreibt Transkripttext nach `work/<gruppe>/<ordinal>/debug.log`, nie auf die Konsole |

Einen eigenen Ausgabepfad gibt es nicht: `output/` liegt immer unter `paths.root`, damit echte Daten im Layout unter [Sessions](#sessions) bleiben. Secrets gehören nicht in diese Datei, sondern in `.env` (Vorlage `.env.example`, heute nur die Pipeline-Tokens `NARRATA_TOKEN_<SLUG>`).

## Smoke-Test

```bash
transcript --help
python -m transcript --help
```

## Prüfen

`scripts/check` führt Lint, Formatprüfung und Tests aus; `scripts/check --fix` wendet vorher die automatischen Korrekturen an.

## Verzeichnisstruktur

```
config/          Beispielkonfiguration, lokale Konfiguration (nicht im Repo)
docs/            Roadmap, Ticket-Pläne, Spike-Berichte
scripts/         check (Prüfen), transcript (Start ohne aktivierte venv)
src/transcript/  Python-Paket
tests/           Tests
tests/fixtures/  kleine synthetische oder anonymisierte Beispieldaten
input/           Originalaufnahmen pro Session (lokal, nicht im Repo)
work/            Zwischenstände pro Session (lokal, nicht im Repo)
output/          Ergebnisse pro Session (lokal, nicht im Repo)
```

### Sessions

Eine Session ist eine Narrata-Spielsitzung. Ihr Schlüssel lautet `<gruppe>/<ordinal>`: `<gruppe>` ist der `slug` der Narrata-Gruppe, `<ordinal>` das Ordinal der Spielsitzung, mindestens dreistellig. `42` und `042` bezeichnen dieselbe Session. Alle Pfade entstehen aus diesem geprüften Schlüssel (`src/transcript/session.py`), sodass jede Session eigene Verzeichnisse hat und sich Arbeits- und Ausgabedaten nicht vermischen.

Der Schlüssel ist die lesbare Adresse, die Identität ist die `play_session_id` im Manifest: Narrata kann ein Ordinal neu vergeben, wenn die letzte Sitzung gelöscht wird, und auch der Slug kann sich ändern. Weichen Schlüssel und `play_session_id` voneinander ab, zählt die `play_session_id`.

Beispiel-Session `beispielgruppe/042`:

```
input/beispielgruppe/042/      Originalaufnahme, unveränderlich
work/beispielgruppe/042/
  manifest.json                Gruppe, Ordinal, play_session_id, Sitzungsdatum, Zustimmung, Segmente mit absoluten Zeiten
  narrata/                     transcription-context.json (Rohantwort von Narrata), snapshot.json (Wissens-Snapshot), diagnosis.json (Diagnose)
  audio/                       segment-NN.wav (Arbeitsformat, eine pro Aufnahme), audio.json (Audio-Metadaten)
    level/                     segment-NN.wav und .json: pegelnormalisierte Kopie mit Protokoll, nicht mit asr.level_filter: none
  asr/                         segment-NN.json (Referenztranskript), segment-NN.raw.json (Backend-Rohantwort)
  diarization/                 segment-NN.json (Sprecher-Turns von pyannote)
  review/                      segment-NN.hints.json (Review-Hinweise aus dem Wissen), segment-NN.uncertainty.json (Unsicherheitsbewertung), candidates.json (Review-Kandidaten der Session), decisions.json (Review-Entscheidungen), review.csv (Review-CSV), asr-variant-suggestions.json (Hörfehler-Vorschläge)
  review/calibration/          similar-sheet.csv (nur mit transcript calibrate --similar-sheet)
  speakers/                    assignment.json (Sprecherzuordnung, von Hand oder mit --assign), samples.md (Hörliste pro Label)
  working/                     transcript.json (Arbeitsfassung: Entscheidungen und Sprecher angewendet)
  pipeline.log                 Protokoll aller Befehle mit Session
  process.lock                 nur während eines transcript process oder nach dessen Abbruch
  debug.log                    nur im Debug-Modus
output/beispielgruppe/042/     report.json, report.md (Abschlussbericht), transcript.json (JSON-Export), transcript.txt (TXT-Ausgabe), transcript.docx (DOCX-Ausgabe)
```

Die Verzeichnisse von `input/` werden von Hand befüllt: Vor dem ersten Lauf kommen die Aufnahmen einer Sitzung nach `input/<gruppe>/<ordinal>/`, mit dem Ordinal aus Narrata. Liegt eine Aufnahme auch bearbeitet vor (etwa ohne Stille), gehört nur eine Fassung dorthin, sonst zählt sie doppelt. Die Pipeline liest dort nur und schreibt ausschließlich nach `work/` und `output/`. ASR-Ergebnisse werden nie überschrieben.

## Dateiregeln

Einwilligung, Aufbewahrung und Sichtbarkeit regelt [`docs/datenschutz.md`](docs/datenschutz.md). Rohaudio bleibt bis zum Kampagnenende lokal, der Wissens-Snapshot dauerhaft.

**Nie committen:** Audio und Segmente, Transkripte, Klarnamen, Wissens-Snapshots, Secrets. Die `.gitignore` schließt `input/`, `work/`, `output/` in jeder Tiefe aus, dazu `.env`, gängige Audio- und Videoformate sowie `*.srt`, `*.vtt` und `*.docx`. `tests/test_gitignore.py` prüft diese Regeln. `*.json`, `*.txt` und `*.csv` sind nicht global ausgeschlossen; echte Dateien dieser Art gehören deshalb nur in die drei Verzeichnisse.

**Nie hochladen:** Rohaudio, Segmente, Arbeitsdateien aus `work/` und den Wissens-Snapshot. Nach Narrata geht ausschließlich der strukturierte Transkript-Export aus `output/`.

**Echte Sessions** liegen nur lokal: Die Originalaufnahme kommt von Hand nach `input/<gruppe>/<ordinal>/`, alles Weitere erzeugt die Pipeline (siehe [Sessions](#sessions)).

**Secrets** liegen in `.env` (Vorlage `.env.example`), heute nur die Pipeline-Tokens `NARRATA_TOKEN_<SLUG>`. Die Datei ist ausgeschlossen und wird nie committet. Der Hugging-Face-Token für den Modell-Download liegt im HF-Cache, nicht im Projekt.

**Test-Fixtures** liegen in `tests/fixtures/`. Sie sind klein und synthetisch oder vollständig anonymisiert und enthalten kein Audio; die Regeln stehen in [`tests/fixtures/README.md`](tests/fixtures/README.md).

## Nächste Schritte

Reihenfolge und Meilensteine stehen in [`docs/transcript-roadmap.md`](docs/transcript-roadmap.md); die Tickets laufen im Jira-Projekt `TOOL`.
