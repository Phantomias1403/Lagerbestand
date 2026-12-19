# Betrieb auf einem Hostinger-VPS

## Bestehenden Server zuerst prüfen

Der derzeitige Live-Datenbanktyp und die Traefik-Konfiguration sind unbekannt. Vor dem ersten Update die [Checkliste](UPGRADE.md) vollständig ausführen. Insbesondere außerhalb des Repositories sichern. Der Stand in Git ist keine Datensicherung. Auch die älteren eingecheckten Datenbankdateien und die Windows-Umgebung aus dem Ausgangsstand sind keine Installationsvorlage. Der Build schließt sie aus. Zugriffe auf bereits versionierte Altdaten prüfen und gegebenenfalls betroffene Passwörter wechseln.

- Bei bestehendem PostgreSQL zuerst auf einem Klon mit identischer Hauptversion testen. Vorhandenes Volume niemals mit einer anderen PostgreSQL-Hauptversion öffnen. Für PostgreSQL 16 gegebenenfalls per Dump in einen neuen Cluster übernehmen.
- Bei SQLite bisherige Datei ermitteln, im Stillstand kopieren und ausschließlich die Kopie als absolutes `DB_NAME` konfigurieren. Bei MySQL bisheriges System, Treiber und Zeichensatz dokumentieren. MySQL ist kein Bestandteil des neuen Compose-Images. Für die isolierte Migration einen Python-3.12-Client mit `mysqlclient` und passenden Systembibliotheken zusätzlich vorbereiten, `DB_ENGINE=django.db.backends.mysql` und Port 3306 explizit setzen. Die Kompatibilität an der realen DB-Version prüfen.
- Erst auf der Kopie mit ursprünglichem Backend auf neuen Stand migrieren. Nach Abgleich der Daten über **Datensicherung** ein Anwendungs-ZIP anlegen und in eine neue, leere, migrierte PostgreSQL-Installation übertragen. Prüfen, ob alle relevanten Daten inklusive Benutzer, Gruppen, Lagerorte und Bilder vorhanden sind. Beim backendübergreifenden ZIP-Umzug werden Passwörter neu gesetzt. Die native Sicherung für den vollständigen Rückfall behalten. Kein automatischer DB-Wechsel.

## Erstinstallation auf einer leeren Maschine

Vorausgesetzt sind Linux, Git, Docker Engine mit Compose v2 und ein auf den VPS zeigender eigener Hostname. Das Beispiel verwendet einen HTTPS-Reverse-Proxy auf demselben Host. Firewall nur für notwendige Dienste öffnen. Zugriff auf Docker und die Umgebungsdatei auf die Administration begrenzen.

```bash
git clone https://github.com/Phantomias1403/Lagerbestand.git
cd Lagerbestand
umask 077
cp .env.example .env
openssl rand -hex 48
openssl rand -hex 32
```

Vor dem Merge den geprüften Branch oder eine freigegebene Revision auschecken. Die beiden zufälligen Werte getrennt als `DJANGO_SECRET_KEY` und `DB_PASSWORD` in .env eintragen. `DJANGO_ALLOWED_HOSTS` auf die exakten Hostnamen ohne Protokoll und Pfad setzen. Django leitet die vertrauenswürdigen HTTPS-Ursprünge für CSRF daraus ab. `ENV=production` erzwingt DEBUG aus, sichere Cookies und HTTPS. Für die HSTS-Einstellungen einen dedizierten Host mit ausschließlich HTTPS-fähigen Unterdomains verwenden. DB-Zugangsdaten beim ersten Start dauerhaft festlegen. Ändern der Datei allein ändert bestehende PostgreSQL-Rollen nicht. Optionale Tokens bis zur Freigabe leer lassen.

```bash
docker compose config -q
docker compose build web
docker compose up -d --wait postgres
docker compose run --rm web python manage.py check --deploy
docker compose run --rm web python manage.py migrate --plan
docker compose run --rm web python manage.py migrate --noinput
docker compose run --rm web python manage.py createsuperuser
docker compose up -d --wait web
docker compose ps
docker compose logs --tail 100 web postgres
```

Bei einer Übernahme aus ZIP das leere Ziel vor dem Anlegen eines Administrators wie unten beschrieben wiederherstellen. Der Build führt `collectstatic --noinput` aus. WhiteNoise bedient /static/, angemeldete Benutzer erhalten /media/ über Django. Profilbilder liegen im Volume media. Externe Artikelbilder bleiben URLs. PostgreSQL hat keinen veröffentlichten Port. Gunicorn läuft als unprivilegierter Benutzer, wartet über Compose auf PostgreSQL und verarbeitet Anfragen bis 300 Sekunden. Die Healthchecks prüfen Datenbankbereitschaft und Zugriff auf die migrierte Ortstabelle. Beide Dienste starten nach einem Neustart automatisch, sofern Docker startet und die Dienste zuvor nicht manuell gestoppt wurden. Logs rotieren bei 10 MB mit fünf Dateien je Dienst.

## HTTPS und Proxy

Beim Host-Proxy auf `http://127.0.0.1:8800` weiterleiten. Den originalen Host mitgeben. Eingehende Forwarded-Header am Proxy verwerfen und das Protokoll sicher auf https setzen. Nur deshalb ist `TRUST_PROXY=1` vorgesehen. Für nginx innerhalb eines bestehenden TLS-Servers beispielsweise folgende Konfiguration einsetzen.

```nginx
location / {
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    client_max_body_size 26m;
    proxy_read_timeout 310s;
    proxy_pass http://127.0.0.1:8800;
}
```

Bei containerisiertem Traefik im bestehenden Hostinger-Stack den Dienst web zusätzlich an das bereits konfigurierte externe Proxy-Netz anschließen, postgres ausschließlich im privaten Standardnetz belassen. Folgende Ergänzung als compose.override.yaml an Netz, Router, Zertifikatsresolver und Hostnamen der Installation anpassen. Kein Proxy darf den internen Datenbankport veröffentlichen.

```yaml
services:
  web:
    networks: [default, proxy]
    labels:
      traefik.enable: "true"
      traefik.docker.network: proxy
      traefik.http.routers.lager.rule: "Host(`lager.example.org`)"
      traefik.http.routers.lager.entrypoints: websecure
      traefik.http.routers.lager.tls: "true"
      traefik.http.routers.lager.tls.certresolver: letsencrypt
      traefik.http.services.lager.loadbalancer.server.port: "8000"
networks:
  proxy:
    external: true
```

Anschließend `docker compose config -q`, HTTPS-Weiterleitung, Zertifikatskette, Anmeldung, CSRF bei Formularen, CSS und `https://lager.example.org/health/` prüfen. Der Healthcheck erwartet HTTP 200 mit OK.

## Rechte

Im Django-Admin Gruppen einrichten und bestehende Konten zuweisen. Ein angemeldetes Lagerteam kann suchen, Artikel und Bewegungen sehen sowie eigene Nachrichten bearbeiten. Mitarbeiter ohne Fachrechte werden direkt in die Suche geleitet. Die Einstellung ENABLE_USER_MANAGEMENT öffnet keinen Gastzugang. Die Gruppenrechte addieren sich.

| Aufgabe | Zusätzliche core-Berechtigungen |
| --- | --- |
| Ein- und Ausgang, Umbuchung, Verlust | add_movement |
| Korrekturen und Anfangsbestand | add_movement, correct_stock |
| Inventur | correct_stock |
| Belege lesen, Finanzdaten, Statistiken, Nachbestellung | view_finance |
| Manuelle Belege pflegen | view_finance, change_order |
| Importierte Belege ändern oder klären | view_finance, change_order, manage_imports |
| Artikel pflegen | view_finance, add_article bzw. change_article |
| Varianten, Mixe | manage_rules |
| Kategorien und Endungen | manage_rules, view_finance |
| CSV und API | manage_imports, view_finance, für Bestandskorrekturen im Stamm zusätzlich correct_stock |
| Stornos und Positionsabgleich ansehen | manage_imports, view_finance |
| Stornoprüfung dokumentieren oder erneut öffnen | manage_imports, view_finance, add_cancellationreview |
| Prüflisten exportieren | manage_imports, view_finance, export_data |
| CSV-Export | export_data, view_finance |
| Anwendungssicherung | manage_backup, view_finance |
| Aktivitäten | view_activitylog |

Benutzer- und Gruppenverwaltung ausschließlich besonders vertrauenswürdigen Administratoren geben. Personalstatus allein erteilt keine Lagerrechte. Der Alt-ZIP-Import benötigt für Artikel auch Import- und Korrekturrechte. Unter Datensicherung werden alte CSV-Archive nur nach Auswahl und Bestätigung mit automatischer Vorsicherung importiert. Überlappende Auftrags-IDs und unbekannte Kategorien werden abgewiesen.

## Sicherung, Wiederherstellung und Updates

Vor Änderungen Schreiber und Zeitpläne anhalten. Die folgenden Befehle setzen den laufenden Compose-Stack mit PostgreSQL voraus. Im Projektstamm ausführen. Externes Sicherungsziel anpassen und freien Speicher prüfen. Für regelmäßige Sicherungen einen geschützten Wartungstermin einrichten.

```bash
set -eu
umask 077
SICHERUNG="$HOME/lager-backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$SICHERUNG"
git rev-parse HEAD > "$SICHERUNG/revision"
docker compose stop web
docker compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$SICHERUNG/lager.dump"
docker compose exec -T postgres pg_restore --list < "$SICHERUNG/lager.dump" > "$SICHERUNG/inhalt"
docker compose run --no-deps --rm -T web tar czf - media > "$SICHERUNG/media.tar.gz"
tar tzf "$SICHERUNG/media.tar.gz" > "$SICHERUNG/medien"
```

.env separat im Secret-Store sichern. Native Dumps enthalten unter anderem Passwort-Hashes und Kundendaten. Nur verschlüsselt extern ablegen. Erfolgreichen Restore in einem separaten Projekt mit eigenem Datenvolume prüfen. Keine pauschale Volume-Löschung durchführen. Für eine reine Sicherung danach web wieder starten.

Für reguläre Aktualisierungen nach Freigabe und getesteter Sicherung mit sauberem Arbeitsverzeichnis auf dem vorgesehenen Release-Branch arbeiten. Compose-Projektname und Volumes konstant halten.

```bash
git pull --ff-only
docker compose config -q
docker compose build web
docker compose run --rm web python manage.py check --deploy
docker compose run --rm web python manage.py migrate --plan
docker compose run --rm web python manage.py migrate --noinput
docker compose run --rm web python manage.py check_stock
docker compose up -d --wait web
docker compose ps
```

Rückfall bei fehlgeschlagenem Upgrade im Wartungsfenster mit dem gesicherten Commit und einem getrennten Compose-Projekt. Die ursprüngliche Konfiguration und korrekte PostgreSQL-Hauptversion verwenden. Die folgenden Restore-Befehle gelten für einen **leeren** PostgreSQL-Cluster im zweiten Projekt. Zuvor den besetzten Webport freigeben oder im Testprojekt ändern.

```bash
export COMPOSE_PROJECT_NAME=lager_restore
docker compose up -d --wait postgres
docker compose exec -T postgres sh -c 'pg_restore --exit-on-error --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$SICHERUNG/lager.dump"
docker compose run --rm -T web tar xzf - < "$SICHERUNG/media.tar.gz"
```

Erst nach Prüfung von Datenstand, Medien und Zugängen den Proxy umschalten. Für die frühere Version ohne Compose deren bisherige Startmethode mit der wiederhergestellten DB benutzen.

### Portables Anwendungs-ZIP

Nur eigene vertrauenswürdige Archive verwenden. Die Sicherung enthält Fachdaten, Benutzer ohne Passwörter, Gruppen, Regeln, Importe und lokale Medien. Die Anwendung liest keine Umgebungsgeheimnisse in die Sicherung. Sitzungen und Admin-Historie benötigen die native DB-Sicherung. ZIP-Datei bei ruhendem Schreibbetrieb exportieren. Für die Wiederherstellung zuerst eine neue Installation migrieren. Beispiel mit einer lokal auf dem VPS geschützten und für den Containerbenutzer lesbaren Datei.

```bash
docker compose run --rm -v "$PWD/lager.zip:/restore/lager.zip:ro" web python manage.py restore_snapshot /restore/lager.zip --confirm-empty
docker compose run --rm web python manage.py changepassword ADMINNAME
docker compose run --rm web python manage.py check_stock
```

Der Befehl erzeugt vorab eine Sicherung im Volume backups und verweigert befüllte Ziele. Alle Benutzer erhalten zunächst unbenutzbare Passwörter. Mit changepassword oder im Admin neu vergeben. Bei Fehlern ein neues leeres Ziel verwenden, da Medien außerhalb der Datenbanktransaktion liegen.

## Optionale Importe

`EASYBILL_API_KEY` ausschließlich serverseitig setzen. Nach Änderung den Dienst mit `docker compose up -d --force-recreate web` neu erstellen. In „Schnittstellen“ zuerst die Verbindung und eine kleine Vorschau in Analyse prüfen. Der interaktive Datumsfilter gilt für Änderungszeitpunkt und Rechnungsdatum. Für den inkrementellen Abruf über CLI ist der Änderungszeitpunkt maßgeblich. Dadurch werden ältere geänderte Rechnungen erfasst. Der letzte erfolgreich importierte CLI-Lauf bestimmt den Start des nächsten Fensters. Standardmäßig gibt es drei Tage Überlappung.

```bash
docker compose exec -T web python manage.py sync_easybill --since 2026-01-01
docker compose exec -T web python manage.py sync_easybill --overlap 3
```

Erst nach belegtem Feldabgleich und dokumentiertem Anfangsbestand optional `--live-from JJJJ-MM-TT` hinzufügen. `--paid-only` setzt den ausdrücklichen Status paid voraus. `--total-net cent` oder `--total-net major` nur bei bestätigter Bedeutung von total_price_net verwenden. Ohne diese Angabe bleiben die API-Preise Rohwerte. Bei gewünschtem Stundenlauf beispielsweise mit Cron und flock starten, hier sicher im Analysemodus. Pfad anpassen und Fehlerausgabe überwachen.

```cron
15 * * * * cd /srv/Lagerbestand && /usr/bin/flock -n .sync.lock /usr/bin/docker compose exec -T web python manage.py sync_easybill --overlap 3
```

Amazon bleibt ein optionaler Leseabgleich mit separater Tabelle. Nach Konfiguration der drei AMAZON-Variablen ist auch `python manage.py import_amazon_orders` verfügbar. Nur explizite Marktplatzreferenzen mit Kanal amazon erlauben eine Verknüpfung. Es gibt keine automatische Bestandswirkung dieser Vergleichsliste.
