# mail_mover

Sortiert archivierte Mails in Jahresordner. Ein CronJob verschiebt stündlich jede Mail aus dem Archivordner
eines IMAP-Postfachs nach `Archiv/<Jahr>`, abhängig vom Empfangsdatum. Fehlende Jahresordner legt er an.

Wer im Mail-Programm auf „Archivieren“ klickt, muss sich um das Jahr also nicht kümmern.

## So funktioniert es

1. Anmelden mit den Daten aus einer Zugangsdatei.
2. Den Archivordner über sein IMAP-Attribut `\Archive` finden. Der Name ist je Anbieter verschieden und wird
   nicht konfiguriert.
3. Für jede Mail im Archivordner das Jahr aus dem Empfangsdatum bestimmen, ersatzweise aus dem `Date`-Header.
4. Alle Mails eines Jahres mit einem einzigen `MOVE` in den Jahresordner verschieben.

Ein zweiter Lauf findet einen leeren Archivordner und tut nichts. Hat eine Mail gar kein Datum, bleibt sie
liegen und erscheint bei jedem Lauf als Warnung im Log.

Die ausführliche Beschreibung des Verhaltens steht in [docs/spec.md](docs/spec.md).

## Dateien

| Datei | Inhalt |
|---|---|
| `archive.py` | Der Archivlauf für ein Postfach |
| `imap_util.py` | Zugangsdatei lesen und schreiben, Verbindung aufbauen |
| `cronjob.yaml` | Je ein CronJob pro Postfach |
| `pod.yaml` | Pod zum Testen im Cluster |
| `Dockerfile` | Image mit `archive.py` und `imap_util.py` |

## Zugangsdatei

Eine INI-Datei pro Postfach:

```ini
[DEFAULT]
host = imap.example.com
username = user@example.com
password = geheim
# optional:
port = 993
ssl = true
ssl_ca_file = /pfad/zur/ca.crt
```

Erzeugen lässt sie sich mit:

```sh
uv run python imap_util.py -n imap.example.com -u user@example.com -f gmx.ini
```

Ohne `-x` fragt das Skript das Passwort ab, so landet es nicht in der Shell-History. `--no-ssl` schaltet
auf unverschlüsseltes IMAP um, `-p` setzt den Port.

Zugangsdateien enthalten das Passwort im Klartext. Lege sie außerhalb des Repos ab, damit sie nicht
versehentlich committet werden.

## Lokal ausführen

Voraussetzung ist [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run python archive.py gmx.ini
```

Achtung: Das verschiebt echte Mails im angegebenen Postfach.

Lint und Formatierung wie in der CI:

```sh
uv run ruff check .
uv run ruff format --check .
```

Tests gibt es keine.

## Betrieb im Cluster

ArgoCD wendet `kustomization.yaml` im Namespace `default` an. Jedes Postfach hat einen eigenen CronJob,
zeitversetzt um 30 Minuten:

| CronJob | Zeitplan | Zugangsdatei |
|---|---|---|
| `mail-archive-gmx` | stündlich zur vollen Stunde | `/var/run/secrets/gmx` |
| `mail-archive-strato` | stündlich zur halben Stunde | `/var/run/secrets/strato` |

Ein Lauf darf höchstens 30 Minuten dauern, und es läuft nie mehr als einer gleichzeitig.

Die Zugangsdateien kommen aus dem Secret `imap-credentials`. Es wird nicht in diesem Repo verwaltet und
muss von Hand angelegt werden:

```sh
kubectl create secret generic imap-credentials -n default \
  --from-file=gmx=gmx.ini --from-file=strato=strato.ini
```

**Weiteres Postfach:** Einen Schlüssel im Secret ergänzen und einen CronJob in `cronjob.yaml` kopieren, mit
dem neuen Pfad und einer anderen Minute.

### Image und Versionen

- Jeder Push auf `main`, der den Image-Inhalt ändert, baut `ghcr.io/sg26565/mail_mover:1.0.<Laufnummer>`
  (dazu `latest`) und taggt den Commit mit `v1.0.<Laufnummer>`. Das Paket ist öffentlich.
- Die CronJobs nutzen eine feste Version. Renovate öffnet für jede neue Version einen PR, der
  `cronjob.yaml` hochsetzt. Eine Codeänderung wirkt also erst, wenn dieser PR gemergt ist.
- Der Workflow baut nur, wenn sich Dockerfile, Python-Code, `pyproject.toml`, `uv.lock` oder der Workflow
  ändern (`paths`). Sonst würde der Renovate-PR für `cronjob.yaml` ein neues Image bauen, das wieder einen
  Renovate-PR auslöst, ohne Ende.
- Für einen größeren Versionssprung `VERSION_PREFIX` im Workflow erhöhen, etwa auf `1.1` oder `2.0`.

### Testen im Cluster

```sh
kubectl apply -n default -f pod.yaml
kubectl exec -it -n default mail-mover -- python archive.py /var/run/secrets/gmx
kubectl delete -n default pod mail-mover
```

Der Pod nutzt `latest`, also den neuesten Stand von `main`, und beendet sich nach 8 Stunden selbst.
