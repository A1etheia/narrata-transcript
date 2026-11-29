# TOOL-116 — Grund `wordless_speech` gegen die Messung des Spikes

Stand 2026-11-29, Messung der Umsetzung und Hörstichprobe zur gekappten Wortlänge abgeschlossen, Entscheidung: Go für die Kappung. Bericht zu [TOOL-116](../plans/TOOL-116-wordless-speech.md), Werkzeug: [`scripts/spike/hint.py`](../../scripts/spike/hint.py). Es wurde nichts transkribiert und nichts unter `work/` geschrieben, alles lief lokal. Der Bericht enthält nur Kennzahlen: keine Transkriptauszüge, keine Namen, keinen Session-Schlüssel, keine Zeitfenster.

## Ergebnis

**Der Grund `wordless_speech` der Bewertung zeigt genau das, was der Spike [TOOL-107](TOOL-107-sprache-ohne-woerter.md) gemessen hat, ohne Abweichung. Die gekappte Wortlänge ist nach der vorab festgelegten Regel ein Go und seit dem 2026-11-29 Teil der Regel (`wordless_word_cap_ms`, Default 1000).**

- **Kappung, Treffsicherheit:** An 19 von 20 Stellen, die erst mit Kappung entstehen, fehlt wirklich Sprache ([Hörstichprobe](#hörstichprobe-zur-gekappten-wortlänge)).
- **Kappung, Nutzen und Kosten:** 77,0 statt 69,0 Auslassungen an einer gezeigten Stelle, bei 0,3 und 0,5 Punkten markierter Zeit ([Messung mit Kappung](#messung-mit-kappung)).

Ohne Kappung, Stand der ersten Messung:

- **Stellen:** In allen sechs Läufen findet die Regel der Bewertung (ab 2 s, ohne Brücke) dieselben Stellen wie der Spike mit 1 s Brücke: 32 / 33 / 38 und 52 / 44 / 61 je Seed.
- **Kosten:** 8,7 und 11,3 neu markierte Passagen je Segment, 0,3 und 0,4 Punkte markierte Zeit. Die Grenze von 2 Punkten je Sitzung ist eingehalten.
- **Nutzen an den Referenzen:** 69,0 statt 49,0 Auslassungen an einer gezeigten Stelle, wie im Spike.
- **Der Grund ändert nichts anderes:** Alle übrigen Gründe jeder Passage sind mit und ohne Sprachbereiche gleich.

## Material und Methode

| | |
| --- | --- |
| Läufe | `norm`, Seeds 1–3, beide Sitzungen, wie in TOOL-107 |
| Referenzen | A bis K: A, B, D, E, F, G, I in der Pilotsitzung, C, H, J, K in der zweiten Sitzung |
| Diarisierung | die der Sitzung auf dem Roh-WAV, für alle Läufe |
| Schwellen | `review.uncertainty` mit den Defaults, `wordless_speech_ms` 2000 |

- **Spike:** Stellen aus `omissions.silence` ab 2 s mit 1 s Brücke zwischen zwei Wörtern, Zuordnung zu Passagen und neu markierte Passagen aus der Rechnung von `hint.py`.
- **Umsetzung:** Jeder Lauf wird im Speicher am Sprecherwechsel geteilt; die Referenz trägt danach die Sprachbereiche der Diarisierung (`diarization.speech`, Referenzformat 4). Sie wird zweimal mit `uncertainty.assess` bewertet, ohne Wissens-Hinweise:
  - *Basis:* ohne Sprachbereiche, also wie in TOOL-107. Daraus stammen „markierte Zeit heute“, `gap` und `sparse`.
  - *Mit dem Grund:* mit Sprachbereichen. Die Stellen kommen aus `uncertainty.wordless_speech`. „Neu markiert“ ist eine Passage, die in der Basis `confident` ist und mit dem Grund nicht mehr.
- **Kontrolle im Skript:**
  - Stellen als Zeitbereiche verglichen, nicht nur gezählt.
  - Neu markierte Passagen als Zeitbereiche verglichen.
  - Zahl der Passagen mit dem Grund gegen die Zahl der Passagen, die der Spike den Stellen zuordnet.
  - Das Skript bricht ab, wenn die Sprachbereiche einen anderen Grund einer Passage ändern.
- **Kontrolle gegen frühere Berichte:** Passagen je Lauf 2007 / 2028 / 2003 und 1870 / 1763 / 1864; die gespeicherte Fassung von `norm#1` markiert mit ihren Wissens-Hinweisen 87,7 % und 90,3 % der Zeit; Wörter je Referenz wie in TOOL-107.

## Spike gegen Umsetzung

Ohne Kappung, gemessen am 2026-11-28 vor der Entscheidung. Mittel über drei Läufe; Auslassungen als Summe über die Referenzen der Sitzung, je Referenz das Mittel der Läufe.

| | Pilotsitzung: Spike | Pilotsitzung: Umsetzung | zweite Sitzung: Spike | zweite Sitzung: Umsetzung |
| --- | --- | --- | --- | --- |
| Stellen je Segment | 34,3 | 34,3 | 52,3 | 52,3 |
| Zeit in den Stellen (min) | 2,0 | 2,0 | 3,2 | 3,2 |
| davon zwischen zwei Passagen | 28,3 | 28,3 | 39,7 | 39,7 |
| neu markierte Passagen | 8,7 | 8,7 | 11,3 | 11,3 |
| deren Zeit (min) | 0,8 | 0,8 | 1,1 | 1,1 |
| markierte Zeit ohne den Grund | 86,6 % | 86,6 % | 89,6 % | 89,6 % |
| Zuwachs markierte Zeit (Punkte) | 0,3 | 0,3 | 0,4 | 0,4 |
| Auslassungen an den Referenzen | 387,0 | 387,0 | 257,3 | 257,3 |
| davon `gap` oder `sparse` | 20,3 | 20,3 | 28,7 | 28,7 |
| davon in einer Stelle | 1,0 | 1,0 | 22,0 | 22,0 |
| alles zusammen | 21,3 | 21,3 | 47,7 | 47,7 |
| Zuwachs | 1,0 | 1,0 | 19,0 | 19,0 |

Über beide Sitzungen: 69,0 statt 49,0 Auslassungen an einer gezeigten Stelle, 20,0 mehr, in Spike und Umsetzung.

## Je Lauf

Je Zelle Spike / Umsetzung.

| Sitzung | Lauf | Stellen | Zeit in den Stellen (min) | dieselben Stellen | Passagen mit dem Grund | neu markierte Passagen | dieselben Passagen | Zuwachs (Punkte) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Pilotsitzung | norm#1 | 32 / 32 | 1,6 / 1,6 | ja | 55 / 55 | 10 / 10 | ja | 0,5 / 0,5 |
| Pilotsitzung | norm#2 | 33 / 33 | 1,9 / 1,9 | ja | 53 / 53 | 8 / 8 | ja | 0,2 / 0,2 |
| Pilotsitzung | norm#3 | 38 / 38 | 2,5 / 2,5 | ja | 61 / 61 | 8 / 8 | ja | 0,2 / 0,2 |
| zweite Sitzung | norm#1 | 52 / 52 | 3,0 / 3,0 | ja | 67 / 67 | 12 / 12 | ja | 0,4 / 0,4 |
| zweite Sitzung | norm#2 | 44 / 44 | 2,7 / 2,7 | ja | 61 / 61 | 12 / 12 | ja | 0,6 / 0,6 |
| zweite Sitzung | norm#3 | 61 / 61 | 3,9 / 3,9 | ja | 74 / 74 | 10 / 10 | ja | 0,3 / 0,3 |

- **Die Brücke fehlt der Umsetzung nicht.** Die Stellen sind in jedem Lauf dieselben Zeitbereiche. Das bestätigt die Entscheidung im Plan, keine Brücke als Schwelle zu führen.
- **Der Grund steht an 53 bis 74 Passagen je Segment,** im Mittel 56,3 und 67,3 von rund 2010 und 1830. Neu markiert sind davon 8,7 und 11,3; an den anderen ist er ein weiterer Grund an einer schon markierten Passage.
- **Mehr Passagen als Stellen:** Eine Stelle zwischen zwei Passagen steht an beiden, deshalb 55 Passagen bei 32 Stellen.

## Stand gegen die Abnahme

| Punkt | verlangt | gemessen | Stand |
| --- | --- | --- | --- |
| Stellen je Seed | 32 / 33 / 38 und 52 / 44 / 61 | 32 / 33 / 38 und 52 / 44 / 61 | erfüllt |
| Auslassungen an einer gezeigten Stelle | 69,0 statt 49,0 | 69,0 statt 49,0 | erfüllt |
| Zuwachs markierte Zeit | 0,3 und 0,4 Punkte | 0,3 und 0,4 Punkte | erfüllt |
| Zuwachs je Sitzung | höchstens 2 Punkte | 0,3 und 0,4 Punkte | erfüllt |

## Hörstichprobe zur gekappten Wortlänge

Je Sitzung 10 Stellen aus `norm#1`, mit festem Zufallswert gezogen aus den Stellen, die erst mit auf 1 s gekappter Wortlänge entstehen: Sie überschneiden keine Stelle ohne Kappung und berühren kein Fenster A bis K. In `norm#1` gibt es davon 14 und 18, außerhalb der Referenzen 12 und 14. Die Projektverantwortliche hat am 2026-11-29 je Fenster (Stelle mit 3 s Rand je Seite, aus dem Roh-WAV) abgetippt, was gesagt wird. „Sprache fehlt“ heißt wie in TOOL-107: Gegen die Wörter des Laufs im Fenster sind mindestens 2 getippte Wörter ausgelassen.

| Sitzung | Stelle liegt | Stellen | Sprache fehlt | keine Sprache | Sprache vom Lauf erkannt | unbeantwortet | getippte Wörter | davon im Lauf ausgelassen |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Pilotsitzung | in einer `sparse`-Passage | 6 | 6 | 0 | 0 | 0 | 159 | 127 |
| Pilotsitzung | in einer sonst markierten Passage | 4 | 3 | 0 | 1 | 0 | 65 | 13 |
| Pilotsitzung | gesamt | 10 | 9 | 0 | 1 | 0 | 224 | 140 |
| zweite Sitzung | in einer `sparse`-Passage | 3 | 3 | 0 | 0 | 0 | 76 | 65 |
| zweite Sitzung | in einer sonst markierten Passage | 7 | 7 | 0 | 0 | 0 | 106 | 47 |
| zweite Sitzung | gesamt | 10 | 10 | 0 | 0 | 0 | 182 | 112 |

- **An 19 von 20 Stellen fehlt Sprache** (95 %), wie in der Stichprobe ohne Kappung. An keiner hört die Diarisierung nur Lachen, Geräusche oder Musik.
- **Von 406 getippten Wörtern hat der Lauf 252 nicht** (62 %). Die Zahl gilt für das ganze Fenster und enthält gewöhnliche Auslassungen am Rand.
- **Alle 20 Stellen liegen in schon markierten Passagen,** 9 davon in einer `sparse`-Passage. Die Kappung markiert dort nichts neu; sie nennt den Ort der fehlenden Sprache in einer Passage, die sonst nur als Ganzes auffällt. In den `sparse`-Passagen fehlt besonders viel: 192 von 235 getippten Wörtern.
- **Die Stichprobe deckt den größten Teil ab:** 20 von 26 Stellen außerhalb der Referenzen, ein Seed. In beiden Sitzungen liegen Stellen so dicht beieinander, dass sich Fenster überschneiden (einmal in der zweiten Sitzung, zweimal in der Pilotsitzung); die getippten Wörter dort zählen in beiden Fenstern.

## Entscheidung

**2026-11-29: Go für die gekappte Wortlänge, nach der im [Plan](../plans/TOOL-116-wordless-speech.md) am 2026-11-28 vorab festgelegten Regel.**

| Punkt | verlangt | gemessen | Stand |
| --- | --- | --- | --- |
| Treffsicherheit | an mindestens der Hälfte der beantworteten Stellen fehlt Sprache | 19 von 20 Stellen (95 %) | erfüllt |
| Kosten | Zuwachs an markierter Zeit je Sitzung unter 2 Punkten | 0,3 und 0,5 Punkte | erfüllt |

Die Regel bekommt die Schwelle `wordless_word_cap_ms` mit dem Default 1000: Für `wordless_speech` zählt ein Wort höchstens so lang. Alle anderen Regeln rechnen weiter mit den Wortzeiten des Laufs.

## Messung mit Kappung

Wie oben, mit `wordless_word_cap_ms` 1000 gegen die Einstellung „ab 2 s, Brücke 1 s, Wortlänge gekappt“ des Spikes.

| | Pilotsitzung: Spike | Pilotsitzung: Umsetzung | zweite Sitzung: Spike | zweite Sitzung: Umsetzung |
| --- | --- | --- | --- | --- |
| Stellen je Segment | 50,0 | 50,0 | 69,7 | 69,7 |
| Zeit in den Stellen (min) | 2,9 | 2,9 | 4,2 | 4,2 |
| davon in einer `sparse`-Passage | 6,7 | 6,7 | 7,0 | 7,0 |
| davon in einer sonst markierten Passage | 13,7 | 13,7 | 12,3 | 12,3 |
| davon zwischen zwei Passagen | 25,7 | 25,7 | 38,3 | 38,3 |
| neu markierte Passagen | 8,7 | 8,7 | 13,0 | 13,0 |
| deren Zeit (min) | 0,8 | 0,8 | 1,3 | 1,3 |
| Zuwachs markierte Zeit (Punkte) | 0,3 | 0,3 | 0,5 | 0,5 |
| Auslassungen an den Referenzen | 387,0 | 387,0 | 257,3 | 257,3 |
| davon `gap` oder `sparse` | 20,3 | 20,3 | 28,7 | 28,7 |
| davon in einer Stelle | 3,0 | 3,0 | 36,7 | 36,7 |
| alles zusammen | 23,3 | 23,3 | 53,7 | 53,7 |
| Zuwachs | 3,0 | 3,0 | 25,0 | 25,0 |

Über beide Sitzungen: 77,0 statt 49,0 Auslassungen an einer gezeigten Stelle, 28,0 mehr (57,1 %), in Spike und Umsetzung.

Je Lauf, je Zelle Spike / Umsetzung:

| Sitzung | Lauf | Stellen | Zeit in den Stellen (min) | dieselben Stellen | Passagen mit dem Grund | neu markierte Passagen | dieselben Passagen | Zuwachs (Punkte) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Pilotsitzung | norm#1 | 46 / 46 | 2,4 / 2,4 | ja | 60 / 60 | 10 / 10 | ja | 0,5 / 0,5 |
| Pilotsitzung | norm#2 | 46 / 46 | 2,7 / 2,7 | ja | 61 / 61 | 8 / 8 | ja | 0,2 / 0,2 |
| Pilotsitzung | norm#3 | 58 / 58 | 3,7 / 3,7 | ja | 70 / 70 | 8 / 8 | ja | 0,2 / 0,2 |
| zweite Sitzung | norm#1 | 70 / 70 | 4,0 / 4,0 | ja | 79 / 79 | 13 / 13 | ja | 0,5 / 0,5 |
| zweite Sitzung | norm#2 | 64 / 64 | 3,9 / 3,9 | ja | 76 / 76 | 14 / 14 | ja | 0,6 / 0,6 |
| zweite Sitzung | norm#3 | 75 / 75 | 4,7 / 4,7 | ja | 85 / 85 | 12 / 12 | ja | 0,4 / 0,4 |

- **Erwartet waren 77,0 und 0,3 / 0,5 Punkte,** gemessen sind genau diese Werte.
- **Die Kappung bringt rund 16 Stellen je Segment mehr** (50,0 statt 34,3 und 69,7 statt 52,3), fast alle in schon markierten Passagen. Neu markiert werden in der Pilotsitzung gleich viele Passagen, in der zweiten 13,0 statt 11,3.
- **Der Grund steht jetzt an 60 bis 85 Passagen je Segment,** im Mittel 63,7 und 80,0.
- **Der Nutzen an den Referenzen kommt weiter aus der zweiten Sitzung:** 25,0 der 28,0 zusätzlichen Auslassungen.

## Grenzen

- **Dieselben Läufe und Referenzen wie im Spike.** Die Messung zeigt, dass die Umsetzung den Spike trifft, nicht, dass der Hinweis an anderen Sitzungen gleich viel zeigt. Die Grenzen aus [TOOL-107](TOOL-107-sprache-ohne-woerter.md#grenzen) gelten weiter.
- **Bewertung ohne Wissens-Hinweise.** Mit ihnen ist rund ein Punkt mehr Zeit markiert; die Zahl der neu markierten Passagen ist deshalb eher zu hoch als zu niedrig.
- **Die gespeicherten Sitzungen haben noch keine Sprachbereiche.** Die Messung teilt die Läufe im Speicher. An den Sitzungen im Hauptcheckout erscheint der Grund erst nach einem Lauf von `transcript diarize`.
- **Die Kappung auf 1 s ist nicht variiert.** Gemessen und gehört ist nur dieser eine Wert, den TOOL-101 festgelegt hat.
- **Die Stichprobe zur Kappung ist klein** und stammt aus einem Seed je Sitzung; sie sagt nichts über Stellen in bisher `confident`-Passagen, weil keine der 20 dort liegt.
