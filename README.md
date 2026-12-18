# Fan-Kultur Xperience · Lagerverwaltung

Django 5.2 LTS mit serverseitigen deutschen Ansichten, lokaler SQLite-Datenbank oder PostgreSQL auf dem VPS. Ein Artikel repräsentiert ein Motiv, eine Rolle oder eine andere physische Einheit. Verkaufsvarianten und Stücklisten bestimmen, welche Mengen tatsächlich das Lager verlassen.

**Vor dem ersten Update** die [Upgrade-Checkliste](docs/UPGRADE.md) lesen. Zuerst eine isolierte Kopie prüfen, vorhandene Datenbank und Medien sichern und den verwendeten Datenbankpfad dokumentieren. Neue Installationen und Bestandsübernahmen sind getrennte Abläufe.

[Hostinger, Sicherungen und Rückfall](docs/BETRIEB.md) · [Prüfbericht, Grenzen und Screenshots](docs/PRUEFBERICHT.md) · [Auftrag](Lagerbestand-Codex-Prompt.md)

## Lokal starten

Python 3.12 mit venv und Internetzugang für die erste Paketinstallation bereitstellen. Die Starter verwenden `.lager-venv` und führen beim Start Migrationen aus. Sie lassen die alte `.venv` unangetastet. Lokal keine Produktionskonfiguration ablegen. Der bevorzugte Pfad ist `db.sqlite3` im Projektstamm. Existiert nur `lagerbestand_site/db.sqlite3`, wird sie weiterverwendet. Bei mehreren Dateien den richtigen **absoluten** Pfad vor dem Start über `LOCAL_DB` wählen. Die alten versionierten Dateien namens `lagerbestand_db` werden weder automatisch geöffnet noch übertragen.

Unter Windows in der Eingabeaufforderung im Projektordner starten.

```bat
start_local.bat
```

Nach dem ersten Start mit Strg+C stoppen und nur für eine neue Installation einmalig den ersten Admin anlegen. Bei abweichendem Pfad vorher im selben Fenster `set "DB_NAME=%LOCAL_DB%"` setzen.

```bat
.lager-venv\Scripts\python.exe lagerbestand_site\manage.py createsuperuser
start_local.bat
```

Unter Linux und macOS mit Bash im Projektstamm entsprechend starten. Beim ersten Mal nach den Migrationen mit Strg+C stoppen.

```bash
bash start_local.sh
.lager-venv/bin/python lagerbestand_site/manage.py createsuperuser
bash start_local.sh
```

Bei Sonderpfaden auch für direkte manage.py-Aufrufe `DB_NAME` entsprechend setzen. [Lokale Anmeldung](http://127.0.0.1:8000/login/) öffnen. Keine automatischen Admin-Konten. Die Anmeldung ist auch lokal Pflicht. Bei defekter Umgebung zuerst Python-Version und Pfad prüfen. Lokale Starter sind ausschließlich für Entwicklung vorgesehen.

## Tagesablauf

1. **Artikel & Lagerorte** über die globale Suche oder die Taste `/` öffnen. Artikelname, SKU, Verkaufsvariante, Hauptlager, Nebenlager und weitere gebuchte Orte werden durchsucht. Auf die SKU klicken, um Mengen, Bewegungen und Verkaufshistorie zu sehen.
2. **Kategorien** vor neuen Artikeln anlegen. Ein Präfix kann neue Artikel bei eindeutigem Treffer zuordnen. Bei unbekannter Kategorie stoppt der Stammimport. Die Aktion „Auf alle Artikel anwenden“ überschreibt die bisherigen Kategorie-Standardwerte am Artikel. Das Feld „Bisheriger Preis“ bleibt ein Altwert. Netto-EK und Netto-VK je Basiseinheit separat in EUR mit bis zu sechs Nachkommastellen eintragen. Leerer EK ist unbekannt, 0 ist ein expliziter Wert.
3. **Artikel-CSV** für den Stamm verwenden. Spalten prüfen, Vorschau lesen, erst dann bestätigen. Leere Felder behalten bestehende Werte. Eine befüllte Bestandsspalte enthält den absoluten Sollbestand. Die Differenz wird am einzigen bekannten oder am ungeklärten Ort gebucht. Bei mehreren Orten ist die Inventur vorzuziehen. Die Exportdatei enthält auch die Stammfelder. Führende Tabellenformeln werden im Export durch ein Apostroph entschärft.
4. **Varianten & Mixe** pflegen. Vorrang hat die exakte Verkaufs-SKU, dann die exakte Artikel-SKU, dann eine eindeutige Kategorie-Endung am vorhandenen Basisartikel. Schreibweise einschließlich Groß- und Kleinschreibung beachten. Für einen Mix einen leeren Artikel anlegen, dessen SKU laden und je Zeile die physische SKU und Menge durch Semikolon trennen. Keine verschachtelten Mixe. Mehrfachkomponenten werden addiert. Bei Suffix-Stücklisten ersetzen die Komponenten den Faktor. Für reine Suffix-Mixe ohne Basisartikel muss das Kategoriepräfix passen. Mit „SKU prüfen“ testen. Gespeicherte Verkaufspositionen behalten ihre bisherige Auflösung. Änderungen nur nach Prüfung am einzelnen Beleg mit „Regeln neu anwenden“ übernehmen.
5. **Bestand buchen** für Eingang, Ausgang, Schwund, Anfangsbestand und Umbuchungen. Abgänge positiv eingeben, für Korrekturen die vorzeichenbehaftete Differenz. Einen festen Entnahmeort im Stamm pflegen, wenn mehr als ein Ort existiert. Andernfalls bleibt die Entnahme bei mehrdeutiger Zuordnung unter „Ungeklärt“. Die Änderung der Standorttexte verschiebt keine Ware. Dafür eine Umbuchung ausführen. Negative Bestände bleiben sichtbar. Es gibt keine zusätzliche Reservierung.
6. **Inventur** je Ort oder Kategorie eröffnen. Die Liste friert den Sollstand ein. Ist-Werte zum Listenzeitpunkt erfassen, jede Seite speichern, alle Differenzen prüfen und erst danach bestätigen. Spätere Bewegungen bleiben erhalten, weil nur Ist minus eingefrorenes Soll gebucht wird. Für denselben Ort keine überlappenden Zähllisten abschließen.
7. **Bestellungen** enthalten Pakete, Komponenten und Journal. Manuelle Bestellungen ab offen buchen sofort. Versand, Abschluss und reine Erstattung lassen den Abgang bestehen. Storno bzw. vollständige physische Retoure gleichen den noch gebuchten Rest aus. Teilrückläufe als kumulierte Paketanzahl eintragen. Eine finanzielle Gutschrift allein ist kein Warenzugang.

## Easybill-Rechnungsposten importieren

1. Zunächst den Bestand durch Anfangsbuchung oder bestätigte Zählung festlegen. Schon enthaltene frühere Verkäufe gehören in die **Analyse**. Der Rechnungspostenexport allein ergibt keinen Anfangsbestand.
2. Unter **Easybill-Importe** eine CSV ohne unnötige Kundenspalten hochladen. UTF-8 mit oder ohne BOM und Windows-1252 werden unterstützt. Die Anwendung bewahrt die Quelldaten je Lauf auf. Dateigrenze 25 MB und 100.000 Zeilen. Die mitgelieferten [Rechnungsposten](docs/easybill.csv) und [Artikel](docs/artikel.csv) sind rein fiktiv.
3. Zuordnung kontrollieren. Die beiden Nummern- und Beschreibungsfelder bleiben getrennt. Bei zwei passenden Verkaufs-SKUs die richtige Spalte auswählen oder die Position später einzeln klären. Bei Bedarf ein Profil speichern. Das Profil speichert Feld- und Wertzuordnung. Modus und Zeitraum sind bei jedem Lauf neu festzulegen.
4. Wertbasis je Spalte anhand einer bekannten Rechnung prüfen. Bis dahin „Nur Originalwert“ verwenden. Bei 2 Paketen zu 50 Stück und 10 EUR Netto **für die Zeile** sind das 5 EUR je Paket und 0,10 EUR je Stück. Dieselbe Rechnung mit dem Quellwert 5 benötigt „Je Paket“. Steuerbetrag und Steuersatz unterscheiden. EK und Rohgewinn nur bei geklärter Definition übernehmen. Mehrdeutige Zahlen wie 1.234 benötigen eine explizite Formatwahl.
5. Ein Exportzeitraum gilt nur als Intervall. Ein festes Datum oder ein Kanal darf nur für eine entsprechend bekannte Datei ergänzt werden. Die Dokumentennummer ist keine Marktplatzreferenz. Ohne exakte Datierung erscheinen Belege nur in den passenden Gesamtsummen. Eine fehlende Zuordnung bleibt erkennbar.
6. **Nur Analyse** ist voreingestellt. Für neue, tatsächlich bestandswirksame Rechnungen ausdrücklich umschalten. Ein Stichtag schließt ältere sowie undatierte Belege von der Abbuchung aus. Ohne Stichtag umfasst die bestätigte Auswahl auch undatierte Belege. Stückzahlen, Beträge, unbekannte SKUs und Fehlbestände in der Vorschau prüfen. Bei Zeilenfehlern die Quelle oder das Mapping korrigieren.
7. Bestätigen und den Lauf im Verlauf öffnen. Wiederholungen und Teilbelege erzeugen keinen zweiten Abgang. Unklare Dokumentidentitäten im Lauf unter „Nur Klärfälle“ prüfen. Unbekannte Warenpositionen unter **Klärfälle** einzeln zuordnen, als Nichtlagerposition bestätigen oder nach Pflege der Regeln am Beleg neu auflösen. Versand, Gebühren und Druckleistungen bleiben kaufmännische Zeilen. Bei bereits gebuchten Positionen wirkt nur die Differenz.
8. Nachbuchung einzeln oder über erneute Vorschau im bestandswirksamen Modus. Über „Rücknahme prüfen“ können eindeutige Neuanlagen und Nachbuchungen ohne spätere Änderungen gegengebucht werden. Zurückgenommene Neuanlagen bleiben als gesperrte Belege erhalten. Bei Folgeänderungen, Wertkorrekturen und Stammimporten ist die Einzelkorrektur erforderlich.

Für einen isolierten Probelauf Kategorie `Test` mit Präfix `TEST-` anlegen, Artikelbeispiel importieren und `TEST-A50` als Verkaufsvariante von `TEST-A` mit Faktor 50 definieren. Im Rechnungsbeispiel sind Netto und Steuer Zeilenwerte. Die erste Position ergibt 100 Sticker. `TEST-OFFEN` bleibt absichtlich ungeklärt.

## Kennzahlen

Der Lagerwert summiert Bestand × bekannten Netto-EK der aktiven physischen Artikel. Die Abdeckung zählt Artikel. Verkaufspreise werden je Währung nach physischen Mengen gewichtet. Nur datierte Positionen liefern einen letzten Preis. Ein Mix hat eigenen Umsatz. Nur bei expliziter proportionaler Verteilung an der Verkaufs-SKU fließt der Stückpreis in die Komponentenpreise ein. Filter auf Komponenten wählen den zugehörigen Verkaufsposten einmal aus. Gefilterte Teilauswertungen unterschiedlicher Komponenten dürfen daher nicht wieder addiert werden.

Umsatz und Steuer werden je Währung separat ausgewiesen. Fehlende Werte schränken Brutto und Rohertrag ein. Der Rohertrag zieht belegten Wareneinsatz vor weiteren Kosten ab. Preis- und Kostenschnappschüsse sind mit dem Zeitpunkt der Zuordnung verbunden. Für historische Kosten sind Originalbelege zu prüfen. Rückläufe sind physische Mengen, finanzielle Korrekturen separat abgleichen.

Für die Nachbestellung die vollständige Absatzhistorie im gewählten Fenster bis heute prüfen. Der Tagesabsatz ist die datierte physische Absatzmenge nach Rückläufen geteilt durch Kalendertage. Reichweite = positiver Bestand / Tagesabsatz. Ohne Absatz wird keine Reichweite ausgegeben. Ziel = Mindestbestand + aufgerundetes Produkt aus Tagesabsatz und Summe von Lieferzeit und Zielreichweite in Tagen. Bei positiver Lücke mindestens die Mindestbestellmenge vorschlagen. Ohne bestätigte Historie greift nur der statische Mindestbestand. Ladenhüter setzen bestätigte Abdeckung, positiven Bestand und keinen Absatz voraus. Es wird keine Bestellung ausgelöst.

## Tests

```bash
.lager-venv/bin/python lagerbestand_site/manage.py check
.lager-venv/bin/python lagerbestand_site/manage.py makemigrations --check --dry-run
.lager-venv/bin/python lagerbestand_site/manage.py test
.lager-venv/bin/python lagerbestand_site/manage.py check_stock
```

Unter Windows den Interpreter wie oben ersetzen. Tests ausschließlich mit lokaler Testkonfiguration starten. Der letzte Befehl liest die ausgewählte Datenbank und meldet Abweichungen zwischen Journal, Artikel und Ortsmengen.
