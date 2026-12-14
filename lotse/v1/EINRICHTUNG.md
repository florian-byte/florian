# Einrichtung: Microsoft 365 + Atlassian Cloud

Ziel: Lotse darf **genau ein Postfach lesen** (das Support-Postfach) sowie **Jira und Confluence lesen**. Mehr nicht.
Am Ende zeigt `python -m lotse pruefen` für alles „OK“.

Zeitbedarf: etwa 30 Minuten. Für Schritt 1 und 2 braucht ihr Admin-Rechte in Microsoft 365, für Schritt 3 ein Atlassian-Konto mit Leserechten.

---

## 1. App in Microsoft Entra ID registrieren

1. https://entra.microsoft.com öffnen, dann **Anwendungen → App-Registrierungen → Neue Registrierung**.
2. Name: `Lotse`. Kontotyp: **Nur Konten in diesem Organisationsverzeichnis**. Keine Umleitungs-URI. Registrieren.
3. Auf der Übersichtsseite notieren:
   - **Anwendungs-ID (Client)**: kommt nach `GRAPH_CLIENT_ID`
   - **Verzeichnis-ID (Mandant)**: kommt nach `GRAPH_TENANT_ID`
4. **Zertifikate & Geheimnisse → Neuer geheimer Clientschlüssel**, Laufzeit z. B. 12 Monate. Den **Wert** sofort kopieren, er wird nur einmal angezeigt. Er kommt nach `GRAPH_CLIENT_SECRET`. Das Ablaufdatum im Kalender eintragen.
5. **Unter „API-Berechtigungen“ nichts für Mail hinzufügen.** Die Berechtigung „Mail.Read“ als Anwendungsberechtigung würde der App erlauben, *jedes* Postfach der Firma zu lesen. Das Leserecht für genau ein Postfach kommt in Schritt 2.
6. Unter **Unternehmensanwendungen** die App `Lotse` öffnen und deren **Objekt-ID** notieren. Achtung: Das ist nicht die Objekt-ID der App-Registrierung. Sie wird in Schritt 2 gebraucht.

## 2. Leserecht nur für das Support-Postfach (Exchange Online)

Das geschieht mit „RBAC für Anwendungen“ in Exchange Online, in der PowerShell mit dem Modul `ExchangeOnlineManagement`:

```powershell
Connect-ExchangeOnline
```

```powershell
New-ServicePrincipal -AppId <GRAPH_CLIENT_ID> -ObjectId <Objekt-ID der Unternehmensanwendung> -DisplayName "Lotse"
```

```powershell
New-ManagementScope -Name "Lotse Support-Postfach" -RecipientRestrictionFilter "PrimarySmtpAddress -eq 'support@ihre-firma.de'"
```

```powershell
New-ManagementRoleAssignment -App <GRAPH_CLIENT_ID> -Role "Application Mail.Read" -CustomResourceScope "Lotse Support-Postfach"
```

```powershell
Test-ServicePrincipalAuthorization -Identity <GRAPH_CLIENT_ID> -Resource support@ihre-firma.de
```

Der letzte Befehl sollte für `Application Mail.Read` „InScope: True“ zeigen. Bis die Zuweisung wirkt, kann es bis zu zwei Stunden dauern.

> Ich konnte die Microsoft-Dokumentation beim Schreiben nicht live abrufen. Prüft die Befehle bitte gegen die aktuelle Seite „Role Based Access Control for Applications in Exchange Online“ auf learn.microsoft.com. Ob alles richtig gesetzt ist, zeigt am Ende ohnehin `python -m lotse pruefen --kontrolle ...` (Schritt 5).

Ist die App früher schon mit „Mail.Read“ als Anwendungsberechtigung in Entra ID freigegeben worden, diese Berechtigung dort wieder entfernen. Sonst gilt sie zusätzlich und für alle Postfächer.

## 3. Zugang zu Atlassian Cloud

Empfohlen ist ein eigenes Konto, z. B. `support-bot@ihre-firma.de`, mit Lizenz für Jira und Confluence:

1. Im Jira-Projekt die Berechtigung **Projekte durchsuchen** geben, z. B. über eine Rolle oder Gruppe mit Leserecht.
2. Im Confluence-Bereich die Berechtigung **Anzeigen** geben. Nicht mehr.
3. Mit diesem Konto unter https://id.atlassian.com/manage-profile/security/api-tokens ein **API-Token** erstellen. Ablaufdatum notieren.

Für einen ersten Test geht auch euer eigenes Konto. Dann sieht Lotse aber alles, was ihr seht.

## 4. `.env` ausfüllen

```bash
cp .env.example .env
```

```bash
cp regeln.example.yaml regeln.yaml
```

Die wichtigen Zeilen für Microsoft 365 und Atlassian Cloud:

```ini
LOTSE_DEMO=0

ATLASSIAN_URL=https://ihre-firma.atlassian.net
ATLASSIAN_DEPLOYMENT=cloud
ATLASSIAN_EMAIL=support-bot@ihre-firma.de
ATLASSIAN_TOKEN=...
CONFLUENCE_SPACES=SUP
JIRA_JQL_OFFEN=project = SUP AND statusCategory != Done ORDER BY created DESC
JIRA_JQL_ERLEDIGT=project = SUP AND statusCategory = Done AND resolved >= -90d ORDER BY resolved DESC

MAIL_MODUS=graph
GRAPH_TENANT_ID=...
GRAPH_CLIENT_ID=...
GRAPH_CLIENT_SECRET=...
GRAPH_POSTFACH=support@ihre-firma.de

LOTSE_KI=aus            # erst ohne KI testen, dann auf anthropic umstellen
LOTSE_PASSWORT=...      # Passwort für die Weboberfläche
```

`SUP` durch euren Projektschlüssel und Confluence-Bereich ersetzen. Der Schlüssel steht in Jira vor jeder Ticketnummer, bei Confluence in der Adresse des Bereichs (`/wiki/spaces/SUP/...`).

In `regeln.yaml` eure Kunden mit Mail-Domain und Stufe A/B/C eintragen.

## 5. Prüfen

```bash
python -m lotse pruefen --kontrolle ein-anderes-postfach@ihre-firma.de
```

Für `--kontrolle` ein Postfach nehmen, das Lotse **nicht** lesen darf, z. B. euer eigenes. Die Zeile „Beschränkung“ muss „OK“ zeigen. Steht dort FEHLER, hat die App zu viele Rechte (siehe Ende von Schritt 2).

Typische Meldungen:

| Meldung | Ursache |
|---|---|
| Client-Geheimnis falsch | Statt des **Werts** wurde die Geheimnis-ID kopiert |
| Die App darf dieses Postfach nicht lesen | Schritt 2 fehlt oder wirkt noch nicht (bis zu 2 Stunden warten) |
| Atlassian: Anmeldung abgelehnt | E-Mail passt nicht zum Token, oder das Token ist abgelaufen |
| Bereich nicht gefunden | Falscher Bereichsschlüssel, oder das Konto hat kein Anzeigerecht |
| 0 Tickets | Projektschlüssel in der JQL falsch, oder kein Leserecht im Projekt |

## 6. Erster Lauf

```bash
python -m lotse sync
```

```bash
python -m lotse web --host 0.0.0.0 --port 8000
```

Erst ohne KI ein paar Tage laufen lassen und schauen, ob Einordnung und Suchtreffer stimmen. Danach in `.env` `LOTSE_KI=anthropic` und `ANTHROPIC_API_KEY` setzen und erneut `pruefen` ausführen. Vorher mit Anthropic einen Auftragsverarbeitungsvertrag abschließen, und den Datenschutzbeauftragten informieren.
