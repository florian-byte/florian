# Lotse: KI für Mail, Jira und Confluence

Ziel: Eine Support-Mail kommt rein, und ohne dass jemand etwas abtippen muss, ist sie
bestätigt, nach Kunde und Dringlichkeit eingeordnet, als Jira-Ticket mit Lösungsvorschlag
aus Confluence vorbereitet. Wer das Ticket schließt, **muss** bewerten, ob der Vorschlag
stimmte, und die echte Lösung eintragen. Daraus lernt das System, und die Doku wird besser.

Der klickbare Prototyp liegt in `index.html` (nur Beispieldaten). Die lauffähige Version 1, die echte Daten liest, liegt in `v1/` (Anleitung in `v1/README.md`).

## Ablauf

1. **Mail kommt rein** (Postfach über Microsoft Graph, Gmail-API oder IMAP).
2. **Einordnen nach Regeln**: Kunde über die Absender-Domain, Stufe A/B/C mit SLA,
   Schlagwörter für Dringlichkeit, Weiterleitung (Support oder Vertrieb), Geschäftszeiten.
   Feste Regeln zuerst, die KI nur für das, was Regeln nicht können.
3. **Eingangsbestätigung**: feste Vorlage mit Ticketnummer und Frist („wir melden uns
   innerhalb von 4 Stunden“). Bewusst kein frei generierter KI-Text ohne Freigabe.
4. **Ticket-Entwurf**: Zusammenfassung, Kunde, Version, Fehlercode, fehlende Angaben
   („beim Kunden nachfragen: Version“), dazu die passendsten Confluence-Seiten mit Sicherheit in %.
5. **Freigabe** durch einen Menschen, dann Anlage in Jira (REST API).
6. **Schließen nur mit Bewertung**: Ja / Teilweise / Nein + Pflichtfeld „tatsächliche Lösung“.
   In Jira lässt sich das als Pflichtfeld im Workflow-Übergang „Erledigt“ erzwingen.
7. **Lernen**:
   - Ja: Seite wird für ähnliche Fälle stärker gewichtet.
   - Teilweise: Ergänzung landet als Hinweis an der Confluence-Seite.
   - Nein: falsche Seite abgewertet, richtige gestärkt, oder ein Entwurf für eine neue Seite.
8. **Doku-Check**: Jede Lösungsseite wird gegen eine Vorlage geprüft (Problem, Ursache,
   Lösung, Schritte, Version, Verantwortlich, letzte Prüfung < 12 Monate). Dazu Themen,
   zu denen Mails kommen, aber keine Seite existiert.

## „Training“ ehrlich gesagt

Man trainiert dafür kein eigenes Modell neu. Was funktioniert und bezahlbar ist:

- **Suche über die eigene Doku** (Embeddings + Vektordatenbank, z. B. pgvector),
  das Modell formuliert die Antwort nur aus den gefundenen Seiten und nennt die Quelle.
- **Feedback als Daten**: Jede Bewertung wird gespeichert und beeinflusst die Rangfolge
  der Treffer. Gelöste Tickets werden selbst durchsuchbar („ähnlich gelöst: SUP-1031“).
- **Doku verbessert sich**: Korrekturen werden zu Confluence-Entwürfen, die ein Mensch freigibt.

Das System wird also besser, weil Doku und Feedback besser werden, nicht weil das Modell
umtrainiert wird. Das ist nachvollziehbar und jederzeit korrigierbar.

## Welche KI

Eine dünne Schicht im Code, hinter der Claude, ChatGPT oder ein lokales Modell hängen kann,
pro Aufgabe wählbar (z. B. Einordnen günstig und schnell, Lösungsvorschlag mit dem stärksten
Modell, sensible Kunden nur lokal).

## Datenschutz

- Personendaten (Namen, Mail-Adressen, Telefonnummern) maskieren, bevor Text an einen
  externen Anbieter geht.
- Geschäfts-/API-Bedingungen der Anbieter prüfen (keine Trainingsnutzung),
  Auftragsverarbeitungsvertrag, EU-Datenhaltung wo möglich.
- Nichts mit KI-Inhalt geht ohne Freigabe nach außen.
- Zugriffsrechte aus Jira/Confluence übernehmen: Wer eine Seite nicht sehen darf,
  bekommt sie auch nicht als Vorschlag.

## Technik-Vorschlag für Version 1

| Teil | Vorschlag |
|---|---|
| Postfach | Microsoft Graph (Outlook/Exchange) oder Gmail-API, Webhook bei neuer Mail |
| Jira / Confluence | Atlassian REST API mit Service-Konto |
| Backend | Python (FastAPI) oder Node, Warteschlange für Vorab-Analyse |
| Suche | Postgres + pgvector, nachts Confluence neu einlesen |
| KI | Anbieter-Schicht für Claude / OpenAI / lokal |
| Oberfläche | Seitenleiste in Jira (Forge-App) oder eigene Web-App wie im Prototyp |

## Vorher prüfen

Atlassian bietet mit Jira Service Management und seinen KI-Funktionen (Rovo) Teile davon
schon an, etwa Zusammenfassungen und Antwortvorschläge aus Confluence. Je nach Lizenz lohnt
sich ein Vergleich, bevor man alles selbst baut. Das Besondere hier ist die **Pflicht-Bewertung
mit Lernschleife**, der **Doku-Vollständigkeitscheck** und die **freie Modellwahl**.

## Nächste Schritte

1. Mit 2–3 Kollegen den Prototyp durchklicken: Stimmt der Ablauf?
2. Regeln festlegen: Kundenstufen, SLAs, Bestätigungstext, Pflichtfelder.
3. Doku-Vorlage für Lösungsseiten in Confluence festlegen.
4. Version 1 nur lesend: Vorschläge anzeigen, nichts automatisch anlegen. Trefferquote messen.
5. Danach Ticket-Anlage und Lernschleife scharf schalten.
