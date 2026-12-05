# mail_mover – Spezifikation

Stand: 2026-12-05, aus dem Code abgeleitet (Commit 96cd24a). Beschreibt das **Ist-Verhalten**, damit
Erweiterungen eine Grundlage haben. Wo das Ist-Verhalten vermutlich nicht gewollt ist, steht es unter
„Bekannte Abweichungen“.

## Zweck

mail_mover hält IMAP-Postfächer aufgeräumt. Produktiv läuft nur **archive.py**: Es verschiebt jede Mail
aus dem Archivordner eines Postfachs in einen Unterordner für ihr Empfangsjahr (`Archive/2025`,
`Archive/2026`, …). Wer eine Mail archiviert, muss sich um das Jahr nicht kümmern.

`move.py` ist ein einmaliges Migrationswerkzeug (Gmail → Strato) und gehört nicht zum Container-Image.

## Begriffe

| Begriff | Bedeutung |
|---|---|
| Postfach / Kontext | Ein IMAP-Konto, beschrieben durch eine Zugangsdatei. Produktiv: `gmx`, `strato`. |
| Zugangsdatei | INI-Datei mit den Zugangsdaten eines Postfachs (siehe unten). |
| Archivordner | Der Ordner mit dem SPECIAL-USE-Attribut `\Archive` (RFC 6154). Sein Name wird nicht konfiguriert. |
| Jahresordner | Direkter Unterordner des Archivordners, dessen Name eine Jahreszahl ist. |
| Empfangsdatum | IMAP `INTERNALDATE` der Mail, ersatzweise der `Date`-Header aus dem ENVELOPE. |

## Komponenten

| Datei | Rolle |
|---|---|
| `imap_util.py` | `IMAPCredentials`: Zugangsdatei laden/schreiben, Verbindung aufbauen und anmelden. Als Skript: Zugangsdatei erzeugen. |
| `archive.py` | Archivlauf für ein Postfach. Aufruf: `python archive.py <zugangsdatei>`. |
| `move.py` | Migration Gmail → Strato, mit JSON-Cache je Mail. Nicht im Image. |
| `cronjob.yaml` | Zwei CronJobs: `mail-archive-gmx` (Minute 0) und `mail-archive-strato` (Minute 30), stündlich. |
| `externalsecret.yaml` | Pull-Secret `ghcr-login-secret` aus AWS SSM (`/k3s/default/.dockerconfigjson`). |
| `kustomization.yaml` | Bündelt `cronjob.yaml` und `externalsecret.yaml` im Namespace `default`. |
| `pod.yaml` | Pod zum lokalen Testen (`sleep 8h`, dann `kubectl exec`) mit den Zugangsdateien und `ghcr.io/…:latest`. Nicht Teil der Kustomization. |
| `Dockerfile` | `python:3.14`, Abhängigkeiten per `uv sync --locked`, enthält nur `archive.py` und `imap_util.py`. |

## Zugangsdatei

INI-Format, alle Schlüssel in der Sektion `[DEFAULT]`:

| Schlüssel | Pflicht | Standard | Bedeutung |
|---|---|---|---|
| `host` | ja | – | IMAP-Server |
| `username` | ja | – | Benutzername |
| `password` | ja | – | Passwort |
| `port` | nein | 993 | Port |
| `ssl` | nein | `true` | `true`: TLS ab Verbindungsbeginn (IMAPS). `false`: unverschlüsseltes IMAP, kein STARTTLS. |
| `ssl_ca_file` | nein | – | CA-Datei für die TLS-Prüfung statt des System-Truststores |

Erzeugen: `python imap_util.py -n <host> -u <user> -f <datei> [-p <port>] [--no-ssl] [--ssl_ca_file <pfad>]`.
Ohne `-x` wird das Passwort abgefragt und landet nicht in der Shell-History.

Der Socket-Timeout ist fest 60 s (`IMAPCredentials.timeout`) und nicht über die Datei einstellbar.

Im Cluster liegen die Dateien im Secret `imap-credentials` (Schlüssel `gmx`, `strato`), gemountet unter
`/var/run/secrets`. Dieses Secret wird **nicht** in diesem Repo verwaltet.

## Verhalten von archive.py

1. Zugangsdatei laden, per IMAPS verbinden und anmelden.
2. Archivordner über `\Archive` ermitteln.
3. Unterordner des Archivordners auflisten. Jeder Ordner mit genau zwei Pfadteilen
   (`<Archiv><Trenner><Name>`) wird als vorhandener Jahresordner gemerkt. Der Hierarchietrenner kommt
   vom Server, ersatzweise `.`.
4. Archivordner auswählen (schreibend), alle Mails (`SEARCH ALL`) mit `ENVELOPE` und `INTERNALDATE` holen.
5. Für jede Mail:
   - Betreff dekodieren (RFC 2047), nur fürs Log. Nicht dekodierbare Teile werden durch `�` ersetzt,
     nie wird deshalb abgebrochen.
   - Jahr = Jahr des Empfangsdatums. Fehlt jedes Datum, bleibt die Mail mit einer WARNING im Log im
     Archivordner liegen und wird beim nächsten Lauf erneut gemeldet.
   - Fehlt der Jahresordner, wird er sofort angelegt.
   - Die UID wird dem Zielordner zugeordnet.
6. Erst nach Schritt 5: je Zielordner ein `MOVE` mit allen UIDs, dann eine Logzeile pro Mail.
7. Ordner schließen, abmelden.

Eigenschaften:

- **Idempotent:** Ein zweiter Lauf findet einen leeren Archivordner und tut nichts.
- **Einzelne Mails blockieren nicht:** Mails ohne Datum werden übersprungen, der Rest wird verschoben.
- **Alles oder nichts bei anderen Fehlern:** Scheitert Schritt 5 aus einem anderen Grund (z. B. Verbindung),
  wird gar nichts verschoben. Nur schon angelegte Jahresordner bleiben.
- Nur der Archivordner selbst wird bearbeitet, nicht seine Unterordner.
- Logging mit Level INFO auf stderr. Der Exit-Code ist ≠ 0 bei jeder Ausnahme, damit der Job als fehlgeschlagen gilt.

## Verhalten von move.py (Altlast)

`python move.py <kontext>` liest `<kontext>_google.ini` und `<kontext>_strato.ini` und kopiert, ohne zu
löschen:

1. feste Zuordnung `INBOX→INBOX`, `[Gmail]/Archiv→Archive`, `[Gmail]/Entwürfe→Drafts`,
   `[Gmail]/Gesendet→Sent Items`, `[Gmail]/Papierkorb→Trash`, `[Gmail]/Spam→Spam`;
2. danach alle übrigen Gmail-Labels (ohne `\Noselect`, `\All`, `[Gmail]/…`) auf gleich benannte Ordner mit
   Trenner `.`.

Jede Mail wird als JSON unter `<skriptordner>/<kontext>/<zielordner>/<uid>.json` zwischengespeichert. Nach
dem APPEND steht dort `target_uid`. Ein Neustart überspringt so schon kopierte Mails.

## Betrieb

- CronJobs: `concurrencyPolicy: Forbid`, `activeDeadlineSeconds: 1800` – ein hängender Lauf wird nach
  30 min beendet und blockiert die folgenden nicht.
- Image: `ghcr.io/sg26565/mail_mover:<VERSION_PREFIX>.<Laufnummer>` (zusätzlich `latest`), gebaut bei einem
  Push auf `main`, der den Image-Inhalt ändert (`*.py`, `Dockerfile`, `pyproject.toml`, `uv.lock`, …). Der
  Commit bekommt den Tag `v<Version>`. PRs bauen nur zur Probe.
- Die CronJobs nutzen eine feste Version. Eine Codeänderung wirkt erst, wenn `cronjob.yaml` auf die neue
  Version gehoben ist. Das macht Renovate per PR: `renovate.json` meldet `cronjob.yaml` beim
  Kubernetes-Manager an. Voraussetzung ist, dass das Paket auf ghcr öffentlich ist, sonst sieht Renovate
  die Tags nicht.
- Lint: `ruff check` und `ruff format --check` in der CI. Tests gibt es keine.
- Python ≥ 3.14, einzige Laufzeitabhängigkeit `IMAPClient >=4.1,<5`.

## Bekannte Abweichungen (Ist ≠ vermutlich gewollt)

Keine bekannten (Stand 2026-12-05).

## Erweiterungspunkte

- **Weiteres Postfach:** Schlüssel im Secret `imap-credentials` ergänzen, CronJob in `cronjob.yaml` mit
  anderem Pfad und versetzter Minute kopieren.
- **Andere Ablagelogik** (z. B. Monat, Absender): Schritt 5 legt den Zielordner fest. Wer die Logik
  ändert, sollte sie als Funktion `Mail → Ordnername` herauslösen. Dann ist sie ohne IMAP-Server testbar.
- **Andere Quellordner:** Heute fest `\Archive`. Andere SPECIAL-USE-Attribute (`\Sent`, `\Trash`) gehen
  über denselben Mechanismus.
