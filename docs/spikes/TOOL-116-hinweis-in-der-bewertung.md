# TOOL-116 — Grund `wordless_speech` gegen die Messung des Spikes

Stand 2026-11-28, Messung der Umsetzung abgeschlossen; die Entscheidung zur gekappten Wortlänge steht noch aus. Bericht zu [TOOL-116](../plans/TOOL-116-wordless-speech.md), Werkzeug: [`scripts/spike/hint.py`](../../scripts/spike/hint.py). Es wurde nichts transkribiert und nichts unter `work/` geschrieben, alles lief lokal. Der Bericht enthält nur Kennzahlen: keine Transkriptauszüge, keine Namen, keinen Session-Schlüssel, keine Zeitfenster.

## Ergebnis

**Der Grund `wordless_speech` der Bewertung zeigt genau das, was der Spike [TOOL-107](TOOL-107-sprache-ohne-woerter.md) gemessen hat. Es gibt keine Abweichung.**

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

Mittel über drei Läufe; Auslassungen als Summe über die Referenzen der Sitzung, je Referenz das Mittel der Läufe.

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

- **Die Brücke fehlt der Umsetzung nicht.** Die Stellen sind in jedem Lauf dieselben Zeitbereiche. Das bestätigt die Entscheidung im Plan, `wordless_speech_ms` als einzige Schwelle zu führen.
- **Der Grund steht an 53 bis 74 Passagen je Segment,** im Mittel 56,3 und 67,3 von rund 2010 und 1830. Neu markiert sind davon 8,7 und 11,3; an den anderen ist er ein weiterer Grund an einer schon markierten Passage.
- **Mehr Passagen als Stellen:** Eine Stelle zwischen zwei Passagen steht an beiden, deshalb 55 Passagen bei 32 Stellen.

## Stand gegen die Abnahme

| Punkt | verlangt | gemessen | Stand |
| --- | --- | --- | --- |
| Stellen je Seed | 32 / 33 / 38 und 52 / 44 / 61 | 32 / 33 / 38 und 52 / 44 / 61 | erfüllt |
| Auslassungen an einer gezeigten Stelle | 69,0 statt 49,0 | 69,0 statt 49,0 | erfüllt |
| Zuwachs markierte Zeit | 0,3 und 0,4 Punkte | 0,3 und 0,4 Punkte | erfüllt |
| Zuwachs je Sitzung | höchstens 2 Punkte | 0,3 und 0,4 Punkte | erfüllt |

## Grenzen

- **Dieselben Läufe und Referenzen wie im Spike.** Die Messung zeigt, dass die Umsetzung den Spike trifft, nicht, dass der Hinweis an anderen Sitzungen gleich viel zeigt. Die Grenzen aus [TOOL-107](TOOL-107-sprache-ohne-woerter.md#grenzen) gelten weiter.
- **Bewertung ohne Wissens-Hinweise.** Mit ihnen ist rund ein Punkt mehr Zeit markiert; die Zahl der neu markierten Passagen ist deshalb eher zu hoch als zu niedrig.
- **Die gespeicherten Sitzungen haben noch keine Sprachbereiche.** Die Messung teilt die Läufe im Speicher. An den Sitzungen im Hauptcheckout erscheint der Grund erst nach einem Lauf von `transcript diarize`.
- **Die gekappte Wortlänge ist nicht Teil dieser Messung.** Im Spike zeigte sie 77,0 Auslassungen bei 0,3 und 0,5 Punkten; ihre eigene Hörstichprobe und die Entscheidung folgen in diesem Ticket.
