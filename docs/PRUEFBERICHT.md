# Prüfbericht zur Lagerverwaltung

Die Tests liefen in getrennten lokalen Datenbanken. Es gab keinen Zugriff auf den produktiven Server, keine echten Verkäufe, keine Änderungen an Marktplätzen und keine Bereitstellung auf Hostinger. Die Beispieldateien [Artikel](artikel.csv) und [Rechnungsposten](easybill.csv) sind frei erfunden. Ein bereitgestelltes Easybill-Rechnungsausgangsbuch und der zugehörige zusammengefasste Rechnungspostenexport wurden lokal geprüft. Die Originaldaten sind nicht Teil des Repositorys.

## Stornos und Abgleich mit Einzelpositionen

- Beide bereitgestellten Exporte erneut gemeinsam im Arbeitsspeicher geprüft. Der Vergleich der Belegnummern ist vollständig. Die Stornoansicht findet einen möglichen Ersatz. Eine fachliche Bestätigung steht aus. Ohne zusätzliche Detaildaten wird keine Sammelzeile als passend zu Einzelpositionen ausgewiesen. Beide Prüflisten lassen sich ohne Buchung öffnen und exportieren.
- 16 zusätzliche Tests mit künstlichen Daten decken unter anderem die einmalige Zuordnung einer Ersatzrechnung, veraltete Eingaben, Berechtigungen, Filter, lange Beleglisten und Rundung ab. Der wiederholte Einzelimport von zwei Rechnungen mit zusammen drei 50er-Paketen liefert im Abgleich drei Pakete und keine Doppelzählung.
- In Chromium mit fiktiven Daten eine [Ersatzrechnung bestätigt und den Verlauf geöffnet](screenshots/stornos.png), im [Positionsabgleich](screenshots/positionsabgleich.png) Belege aufgeklappt, nach Abweichung und Beleg gefiltert und beide CSV-Downloads geprüft. Kein horizontaler Seitenüberlauf bei 1440 × 960, 1024 × 960 und 390 × 844. `check_stock` bestätigt die Testbestände.
- PostgreSQL 16 bestand alle 89 Anwendungstests. SQLite bestand 88 Tests einschließlich Upgrade, zwei Paralleltests sind PostgreSQL vorbehalten. `check` und `makemigrations --check --dry-run` ohne Befund. Für den Prüfverlauf ist [Migration 0008](UPGRADE.md) nötig.
- Der Abgleich mit echten Einzelpositionen und produktiven Artikelregeln sowie der Live-Test der API stehen weiterhin aus.

## Vorheriger Stand mit zusammengefassten Rechnungsposten

- Beide Originaldateien mit einem authentifizierten Django-Testclient gegen SQLite im Arbeitsspeicher geprüft. Bei den Belegnummern gab es in keiner Richtung Lücken. Die Beträge der beiden Exporte unterscheiden sich geringfügig. Die Anwendung zeigt die Differenzen und betroffene Beleggruppen. Eine genaue Einzelaufteilung ist im gelieferten Format nicht enthalten.
- Upload des Buchs und erneute Auswahl aus dem Verlauf, alle Seiten, Filter für fehlende SKUs, Mengenabweichungen und Stornos, CSV-Export, Wiederholung und abgewiesene Buchungsversuche geprüft. Es wurden weder Artikel noch Aufträge oder Bewegungen angelegt. Die Einzelpostenlogik bleibt für echte Belegpositionen separat verfügbar.
- Acht neue automatisierte Tests mit fiktiven Daten, darunter lange Nummernlisten, Beträge mit mehr als sechs Nachkommastellen, nicht zusammenpassende Dateien, doppelte Belegnummern innerhalb einer Zeile, Rollenrechte und erneuter Import.
- In Chromium [Sammelposten](sammelposten.csv) und [Ausgangsbuch](ausgangsbuch.csv) hochgeladen, Gruppenauswahl, Filter, Export und erneute Buchauswahl geprüft. [Screenshot der Auswertung](screenshots/sammelposten.png) bei 1440 × 960 sowie Überlaufprüfung bei 1024 × 844 und 390 × 844. Die Bestellliste blieb leer und `check_stock` bestätigte die bestehenden Testbestände.
- SQLite im Projektstamm mit `python lagerbestand_site/manage.py test` ergab 72 bestandene Tests einschließlich Upgrade und zwei übersprungene Paralleltests. Unter PostgreSQL 16 liefen alle 73 Anwendungstests einschließlich Paralleltests im isolierten Compose-Projekt erfolgreich. `check` und `makemigrations --check --dry-run` ohne Befund.

## Vorheriger Stand mit Rechnungsausgangsbuch

- Originaldatei über den authentifizierten Django-Testclient gegen SQLite im Arbeitsspeicher verarbeitet. Summen für Netto, die ausgewiesene Steuerspalte und Brutto gegen die Schlusszeile geprüft. Stornos, verschiedene Titelformate, fehlende Titel und eine Centabweichung erkannt. Kundenname, Adresse und Titel wurden im gespeicherten Lauf auf Abwesenheit geprüft. Keine echten Geschäftsdaten oder Dateiauszüge in den Testdateien.
- Direktimport, Kanalfilter, Seitenwechsel, Abgleichsexport, Schutz vor versehentlichem Artikelimport und fehlende Bestandswirkung geprüft. Für die Kombination mit simulierten Rechnungsposten wurden sowohl der direkte Zweitupload als auch die Auswahl aus dem Verlauf getestet. Nur die eindeutig zugeordnete Testposition wurde einmal gebucht. Der Stornofall blieb gesperrt.
- Mit [fiktivem Ausgangsbuch](ausgangsbuch.csv) in Chromium den [Abgleich](screenshots/ausgangsbuch.png) einschließlich Datumsauswertung, Filter, CSV-Download, Bestätigung und Bestelldetail geprüft. Bei 1440 × 960 visuell geprüft, bei 1024 × 844 und 390 × 844 ohne horizontale Seitenüberläufe. Anschließend meldete `check_stock` keine Differenzen.
- Neun weitere Regressionstests. Im Projektstamm ergab `python lagerbestand_site/manage.py test` unter SQLite 64 bestandene Tests und zwei übersprungene Paralleltests. PostgreSQL 16 im isolierten Compose-Projekt ergab mit `python manage.py test` 65 bestandene Anwendungstests einschließlich beider Paralleltests. Die separate Upgradeprüfung lief im SQLite-Lauf. Django-Systemprüfung und Migrationsabgleich ohne Befund. Aktueller Code und Testdatei wurden in das temporäre Testverzeichnis des bestehenden Images übertragen.
- Die neue Migration `0007_tiktok_channel` ergänzt eine Kanalauswahl. Sie führt keine Umschreibung vorhandener Belege durch. [Update-Plan](UPDATEPLAN.md) und [Upgradeplan](UPGRADE.md) vor dem Wechsel beachten.

## Folgeprüfung für Zähllisten und Belegabgleich

Im Anschluss an die erste Ausbaustufe wurden 14 Tests ergänzt. Die folgenden Zahlen dokumentieren den Zwischenstand vor dem Rechnungsausgangsbuch.

- SQLite im Projektstamm mit `python lagerbestand_site/manage.py test` ergab 55 bestandene Tests einschließlich Upgrade und zwei übersprungene Paralleltests. `check` und `makemigrations --check --dry-run` waren ohne Befund. Für diese Zwischenstufe war keine zusätzliche Datenbankmigration nötig.
- PostgreSQL 16 im isolierten Compose-Projekt mit `python manage.py test` ergab 56 bestandene Anwendungstests. Bei zwei gleichzeitig bestätigten Zähllisten für denselben Artikel am selben Ort wurde nur eine Korrektur gebucht. Der erste Containerlauf konnte die alte Beispieldatei wegen ihrer Dateirechte nicht lesen. Der erfolgreiche Lauf verwendete den aktuellen Quellcode samt Beispieldatei unter dem Anwendungsbenutzer in einem temporären Verzeichnis des Testcontainers.
- Chromium mit Playwright bei 1440 × 960 sowie Überlaufprüfung bei 1024 × 844 und 390 × 844. Die [Inventur-CSV](screenshots/inventur-csv.png) mit negativer Zählung wurde vollständig zurückgewiesen. Die korrigierte Datei mit drei Zahlen ergab zwei Abweichungen. Bei ungespeicherten Eingaben war die Bestätigung gesperrt. Nach Bestätigung waren Journal und Bestände laut `check_stock` konsistent.
- Der [Belegabgleich](screenshots/belegabgleich.png) mit den beiden fiktiven Dateien [Rechnungsposten](easybill.csv) und [Belegdaten](belege.csv) ergab drei Treffer bei vier Dokumenten. Vorschau erneuert, im Analysemodus übernommen und erneut geprüft. Die vorhandenen Belege wurden erkannt. Automatisierte Tests prüfen zudem Konflikte, nicht passende Nummern, Stichtag und die Bestätigung aus einem veralteten Browserfenster.

## Was sich am Datenbestand ändert

Der [Befund vor der Migration](UPGRADE.md) beschreibt die Fehler der bisherigen Version. Die neue Buchungslogik trennt Verkaufsmenge, physische Menge und Lagerort. Sie speichert die aufgelösten Komponenten und Kosten je Position. Statuswechsel und Korrekturen buchen nur die Differenz. Beim Abschluss eines Auftrags bleiben verkaufte Stücke ausgebucht. Die Inventur korrigiert die Abweichung zum eingefrorenen Soll.

CSV und API benutzen denselben Belegabgleich. Die Vorschau zeigt je Position die Wirkung oder den Grund für die ausbleibende Buchung. Unbekannte SKUs bleiben zur Klärung erhalten. Amazon dient separat zum Abgleich. Der Artikelimport hat eigene Regeln für Pflichtfelder und leere Werte. [Bedienung, Zuordnung und Formeln](../README.md) erläutern die Entscheidungen im Detail.

## Prüfungen der ersten Ausbaustufe

| Umgebung und Aufruf | Ergebnis |
| --- | --- |
| Linux, Python 3.12, Django 5.2.20, SQLite, im Projektstamm `python lagerbestand_site/manage.py test` | 42 bestanden, 1 übersprungen. Der Paralleltest erfordert Zeilensperren. Der isolierte Upgrade-Test lief mit. |
| PostgreSQL 16, im Webcontainer `python manage.py test` | Alle 42 Anwendungstests bestanden. 10 parallele Eingänge mit vier Threads ergaben 55 Einheiten am Artikel und am Ort sowie 10 Journalzeilen. Der separate SQLite-Upgrade-Test liegt außerhalb des Container-Testverzeichnisses. |
| `manage.py check`, `makemigrations --check --dry-run`, `collectstatic --noinput` | Systemprüfung ohne Befund, keine ausstehenden Modelländerungen, statische Dateien erfolgreich gesammelt. |
| Leere DB und Kopie von `lagerbestand_site/lagerbestand_db` mit `migrate`, danach `check_stock` | Migration erfolgreich. Die Kopie enthält einen gesperrten Altauftrag und keinen repräsentativen Artikelbestand. Keine Bestandsabweichung. |
| [Altmodell-Test](../tests/test_upgrade.py) ab core 0004 | Benutzer, Bestellung, Position, Preis, Bildpfad, Standorttexte und Altbewegung −2 erhalten. Der gespeicherte Bestand 123 wurde genau einmal unter „Ungeklärt“ übernommen. |
| Anwendungs-ZIP des Browserlaufs, `restore_snapshot … --confirm-empty` in frischer DB, danach `check_stock` | 55 Objekte wiederhergestellt, darunter vier Bestellungen und eine Variante. 898 Sticker und 10 Rollen, keine Differenz. Passwortübernahme ausgeschlossen. Der automatische Test prüft zusätzlich die Mediendatei. |
| `bash start_local.sh` mit eigenem LOCAL_DB und lokaler Bindung | Virtuelle Umgebung, Installation und Migration erfolgreich. `/health/` erreichbar. |
| Docker Compose mit Testkonfiguration, `config -q`, Image-Build, `up -d --wait postgres`, `run --rm web python manage.py check --deploy`, Migration und `up -d --wait web` | Keine Django-Deployment-Warnung. PostgreSQL und Gunicorn gesund, HTTP 200 über den lokalen Port mit simulierten HTTPS-Proxy-Headern. |

Für den Image-Build war das Zertifikat der Testumgebung als temporäres BuildKit-Secret für pip erforderlich. Die abschließenden Anwendungstests liefen mit aktualisierten Quelldateien im vorhandenen Testcontainer. Ein vollständiger Neubau des letzten Stands auf Hostinger steht aus.

Die Tests decken unter anderem 50er-, 100er- und 300er-Pakete, Mixe mit wiederholten Komponenten, unzulässige Stücklisten, Rollen, Statuswechsel, Retouren, Storno, Umbuchung, veraltete Vorschauen, Transaktionsabbruch und fehlende Rechte ab. Für die Suche kamen 3.500 weitere Artikel hinzu. Der große CSV-Test verwendet 11.665 synthetische Positionen mit identischen Zeilen innerhalb eines Dokuments. Weitere Fälle prüfen Formate, doppelte und teilweise Exporte, spätere API-Ergänzung, Stichtag, Nachklärung, Wiederholung und Rücknahme. Das sind Funktionstests ohne Laufzeitgarantie für den VPS.

**Kontrollrechnung** für 2 × 50 Sticker bei 10 EUR Zeilennetto, 1,90 EUR Steuer und 0,025 EUR EK pro Sticker. Geprüft wurden 0,10 EUR Netto je Stück, 11,90 EUR brutto und 7,50 EUR Rohertrag. Bei 20 verbleibenden Stück und 100 Verkäufen in zehn Tagen ergeben sich zwei Tage Reichweite. Ohne bestätigte Historie bleibt die Reichweite offen.

## Visueller und funktionaler Browserlauf

In Chromium mit Playwright bei 1440 × 960 angemeldet, Kategorie und Artikel angelegt, Variante gespeichert und geprüft, über die globale Suche den Lagerplatz geöffnet und 40 Sticker von A-01 nach Z-11 umgebucht. Der Import zeigte fünf Zeilen in vier Belegen. Für den Test war der 03.03.2026 ausdrücklich als Datum vorgegeben. Nach Bestätigung wurde DEMO-04 über die Klärliste TEST-B zugeordnet. DEMO-01 zeigte 100 Sticker. Die Inventur von Z-11 ergab 38 statt 40 und damit −2. Der Dashboardfilter zeigte 17 EUR bekannten Nettoumsatz bei unvollständigen Werten. Danach wurde die Nachbestellliste geöffnet.

Bei 1024 × 844 und 390 × 844 wurden jeweils 18 Ansichten auf horizontale Seitenüberläufe geprüft. Keine Seite war breiter als der Bildschirm. Breite Tabellen können innerhalb ihres Bereichs scrollen.

[Artikelsuche](screenshots/suche.png) · [Mobilansicht](screenshots/mobil.png) · [Varianten](screenshots/varianten.png) · [Beleg](screenshots/beleg.png) · [Inventur](screenshots/inventur.png) · [Nachbestellung](screenshots/bedarf.png)

![Easybill-Vorschau mit Lagerwirkung und offener SKU](screenshots/vorschau.png)

![Dashboard mit anonymen Testwerten](screenshots/dashboard.png)

## Vor dem ersten produktiven Einsatz

1. **Daten sichern.** Den [Upgradeplan](UPGRADE.md) abarbeiten. Aktive DB und Medien identifizieren, Schreiber stoppen, Version und Konfiguration sichern, native Sicherung in isolierter Kopie wiederherstellen. Die alte virtuelle Umgebung und bereits im Ausgangsstand versionierte DB-Dateien blieben unverändert. Zugriffsrechte auf diese Altdaten prüfen und etwaige bisher verwendete Zugangsdaten wechseln.
2. **Kopie migrieren.** Migrationsplan, Benutzer, Standorttexte, Artikel, Belege und Journal abgleichen. `check_stock` ausführen. Unklare Ortsmengen zählen und klären. Gesperrte Altaufträge einzeln abgleichen. Anfangsbestand und Stichtag dokumentieren.
3. **Zugang prüfen.** Gruppen und Berechtigungen vergeben. [Betriebsanleitung](BETRIEB.md) für Proxy, Volumes und Rückfall verwenden. Windows-Starter, MySQL, native Sicherung und Wiederherstellung der tatsächlichen Server-DB, Hostinger, Traefik und öffentliches HTTPS wurden hier nicht praktisch geprüft.
4. **Easybill zunächst in „Nur Analyse“ prüfen.** Einen kleinen, lokal anonymisierten Export mit zwei gleichen Positionen, mehreren Paketen, Versand, Rabatt, Druckleistung und Gutschrift mit den Rechnungen vergleichen. Beide Nummern und Beschreibungen, Währung, Preisbasis, Steuer, EK und Rohgewinn prüfen. Datum, Kanal und externe Referenz nur aus gesicherten Zusatzdaten ergänzen. Dieselbe Datei nochmals einlesen und Belegzahl, Umsatz und unveränderten Bestand prüfen.
5. **API separat freigeben.** Das [offizielle SDK](https://github.com/easybill/php-sdk/tree/179625b) belegt REST v1, Bearer-Authentifizierung, Dokumentabruf und Beispiele für Positionsfelder. Die [API-Dokumentation](https://www.easybill.de/api) war aus der Testumgebung mit HTTP 403 gesperrt. Kein echter API-Schlüssel lag vor. Die Tests simulierten unter anderem Seitenwechsel, Verbindungsabbruch und HTTP 429. Mit serverseitigem Schlüssel lesend Liste und Detail desselben CSV-Belegs vergleichen. Dokument- und Positions-IDs, Nummernkreis, `number` und `item_number`, Datum, Kanalreferenz, `total_price_net` und Untereinheit, Entwürfe, Storno und Zahlungsstatus prüfen. Änderungsfilter `updated_at_from` und Seitenwechsel mit überlappenden Läufen kontrollieren. Auch Amazon wurde ausschließlich offline geprüft.
6. **Erst nach Abgleich buchen.** Auf der Kopie eine bekannte Rechnung nach dem Stichtag bestätigen, Stückzahlen und Ort kontrollieren und den Lauf wiederholen. Der zweite Lauf darf weder Bestand noch Umsatz erneut erhöhen. Erst nach erfolgreicher Probe und neuer Sicherung die Umstellung im Wartungsfenster durchführen.

## Grenzen und spätere Ausbaustufen

- Der Abgleich setzt einen eindeutigen Easybill-Nummernkreis voraus. Zweifelhafte Änderungen und Teilbelege erfordern Klärung. Rücknahme ganzer Läufe ist auf eindeutige Fälle ohne Folgeänderungen beschränkt. Für große API-Bestände sind kleine Zeitfenster und der CLI-Abruf sinnvoll.
- Keine verschachtelten Mixe oder separaten Reservierungen. Rückerstattung und physischer Wareneingang sind getrennte Vorgänge. Fehlende Kosten, Datums- und Kanalangaben begrenzen die Aussagekraft der Auswertung.
- Als Nächstes den Bedarf an zusätzlichen Datenquellen gegen Easybill prüfen. Direkte Anbindungen für Amazon, eBay, Etsy, TikTok Shop, eigenen Shop und LitCommerce nur mit eindeutigem Belegabgleich erweitern.
- Danach Einkaufsbestellungen und Lieferantenverwaltung, anschließend Kommissionierung prüfen. Versand bleibt bei Easybill. Eine Scannerfunktion ist nicht enthalten.
