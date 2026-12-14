# Lotse Version 1 (nur lesend)

Lotse liest Ihr Support-Postfach, Jira und Confluence. Daraus macht es:

- **Einordnung jeder Mail nach Regeln:** Kunde, Stufe, Priorität, Weiterleitung (Support oder Vertrieb) und Antwortfrist in Geschäftsstunden
- **Ticket-Entwurf:** Zusammenfassung, betroffenes System, Fehlercode und welche Angaben beim Kunden fehlen
- **Lösungsvorschlag:** aus Confluence-Seiten und bereits gelösten Tickets, mit Quellen und Trefferstärke
- **Doku-Check:** welche Seiten unvollständig oder veraltet sind und zu welchen Anfragen es keine Doku gibt
- **Pflicht-Bewertung:** Ja, Teilweise oder Nein, dazu die tatsächliche Lösung. Daraus lernt die Suche.

**Version 1 verändert nichts.** Jira und Confluence werden nur mit GET-Anfragen gelesen. Das Postfach wird schreibgeschützt geöffnet, Mails bleiben ungelesen. Es wird nichts gesendet. Die Eingangsbestätigung ist nur ein Entwurf zum Kopieren. Geschrieben wird ausschließlich in die eigene Datei `lotse.db`.

## Ausprobieren (ohne Zugänge)

```bash
pip install -r requirements.txt
```

```bash
LOTSE_DEMO=1 python -m lotse web
```

Dann http://127.0.0.1:8000 öffnen.

## Mit echten Daten

Für **Microsoft 365 und Atlassian Cloud** gibt es eine Schritt-für-Schritt-Anleitung: [EINRICHTUNG.md](EINRICHTUNG.md).

1. Zuerst die Konfiguration anlegen:

```bash
cp .env.example .env
```

```bash
cp regeln.example.yaml regeln.yaml
```

2. In `.env` `LOTSE_DEMO=0` setzen und die Zugänge eintragen (siehe unten). In `regeln.yaml` Kunden, Stufen, Schlagwörter und Pflichtabschnitte anpassen.
3. Verbindungen prüfen. Das liest nur und zeigt bei Fehlern die Ursache:

```bash
python -m lotse pruefen
```

Dann einmal abrufen:

```bash
python -m lotse sync
```

4. Die Oberfläche starten. Sie ruft im Hintergrund alle `LOTSE_SYNC_MINUTEN` Minuten neu ab:

```bash
python -m lotse web --host 0.0.0.0 --port 8000
```

Oder als Container:

```bash
docker build -t lotse .
```

```bash
docker run -d --env-file .env -v lotse-daten:/daten -p 8000:8000 lotse
```

Im Container liegen `lotse.db` und `regeln.yaml` unter `/daten`.

### Zugänge, die gebraucht werden (nur Leserechte)

| Was | Cloud | Selbst betrieben |
|---|---|---|
| Jira + Confluence | Eigenes Benutzerkonto (z. B. `support-bot`) mit Leserecht auf das Jira-Projekt und den Confluence-Bereich, dazu ein API-Token von id.atlassian.com → Sicherheit → API-Token | Personal Access Token dieses Kontos, `ATLASSIAN_DEPLOYMENT=datacenter` |
| Postfach Microsoft 365 | App-Registrierung in Entra ID, Leserecht nur auf das Support-Postfach über die Exchange-Rolle „Application Mail.Read“ (siehe EINRICHTUNG.md) | – |
| Postfach Gmail / andere | IMAP mit App-Passwort | IMAP |
| Claude | API-Schlüssel aus der Claude Console (`ANTHROPIC_API_KEY`); lokal reicht auch `ant auth login` | – |
| ChatGPT | `OPENAI_API_KEY` und `OPENAI_MODELL` | – |
| Lokales Modell | – | Beliebiger Server mit OpenAI-kompatibler Schnittstelle (Ollama, vLLM): `LOKAL_URL`, `LOKAL_MODELL` |

Die KI kann pro Aufgabe unterschiedlich sein, z. B. Zusammenfassen lokal und Lösungssuche mit Claude:
`LOTSE_KI_ZUSAMMENFASSEN=lokal`, `LOTSE_KI_LOESUNG=anthropic`. Mit `LOTSE_KI=aus` arbeitet Lotse nur mit Regeln und Suche, ohne dass Daten das Haus verlassen.

## Datenschutz

- `LOTSE_MASKIEREN=1` (Standard): Mail-Adressen, Telefonnummern, Anreden mit Namen, Grußformeln und der Absendername werden ersetzt, bevor Text an Claude oder ChatGPT geht. In der Oberfläche steht unter jeder Mail „Was die KI von dieser Mail sieht“.
- Die Regex-Maskierung ist ein Schutz, aber kein Ersatz für einen Vertrag. Vor dem Echtbetrieb mit dem Anbieter einen Auftragsverarbeitungsvertrag abschließen und prüfen, dass API-Daten nicht zum Training genutzt werden.
- Kundentexte werden der KI ausdrücklich als Material übergeben, nicht als Anweisung. Weil Version 1 nichts sendet und nichts anlegt, kann eine manipulierte Mail auch nichts auslösen.
- Für die Weboberfläche `LOTSE_PASSWORT` setzen und sie nur im internen Netz oder hinter dem Firmen-Login betreiben.
- Bei Claude ist der Fallback für Ablehnungen durch Sicherheitsfilter eingeschaltet (`fallbacks="default"`): Lehnt das Modell eine harmlose Support-Mail fälschlich ab, übernimmt automatisch ein passendes anderes Claude-Modell.

## So lernt Lotse

Lotse trainiert kein Modell neu. Es verbessert sich über drei Wege:

1. **Bewertungen gewichten die Suche:**
   - „Ja“ stärkt die vorgeschlagene Quelle für ähnliche Anfragen.
   - „Nein“ schwächt sie und stärkt stattdessen die angegebene richtige Quelle.
2. **Eingetragene Lösungen werden durchsuchbar:** Gelöste Tickets samt eingetragener Lösung werden selbst zu Quellen.
3. **Korrekturen gehen in die Doku:** Was bei „Teilweise“ oder „Nein“ eingetragen wird, erscheint im Doku-Check als Aufgabe für die Doku.

Alle Bewertungen lassen sich unter „Lernen“ als CSV exportieren.

## Grenzen von Version 1, Ideen für Version 2

- Die Bewertung ist in Lotse Pflicht, in Jira selbst noch nicht. Für Version 2: ein Pflichtfeld im Jira-Workflow-Übergang „Erledigt“ oder eine Forge-App, die Lotse beim Schließen einblendet.
- Version 2 kann Tickets direkt anlegen, die Bestätigung senden und Doku-Entwürfe in Confluence erstellen, jeweils erst nach Freigabe durch einen Menschen.
- Die Suche arbeitet mit Wortübereinstimmung (BM25). Bei großer Doku lohnt sich eine semantische Suche mit Embeddings.
- Anhänge und Bilder in Mails werden noch nicht ausgewertet.

## Tests

```bash
python -m pytest -q
```

Die Tests simulieren Jira, Confluence, Microsoft Graph und die KI-Anbieter. Sie prüfen unter anderem, dass nur GET-Anfragen gesendet werden und dass die KI nur maskierte Daten bekommt.
