# Fan-Kultur Xperience · Lagerverwaltung

Django 5.2 LTS mit serverseitigen deutschen Ansichten, lokaler SQLite-Datenbank oder PostgreSQL auf dem VPS. Ein Artikel repräsentiert ein Motiv, eine Rolle oder eine andere physische Einheit. Verkaufsvarianten und Stücklisten bestimmen, welche Mengen tatsächlich das Lager verlassen.

**Vor dem ersten Update** die [Upgrade-Checkliste](docs/UPGRADE.md) lesen. Zuerst eine isolierte Kopie prüfen, vorhandene Datenbank und Medien sichern und den verwendeten Datenbankpfad dokumentieren. Neue Installationen und Bestandsübernahmen sind getrennte Abläufe.

[Update-Plan und offene Prüfungen](docs/UPDATEPLAN.md) · [Hostinger, Sicherungen und Rückfall](docs/BETRIEB.md) · [Prüfbericht, Grenzen und Screenshots](docs/PRUEFBERICHT.md) · [Auftrag](Lagerbestand-Codex-Prompt.md)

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
6. **Inventur** je Ort oder Kategorie eröffnen. Die Liste friert den Sollstand ein. Ist-Werte zum Listenzeitpunkt erfassen, jede Seite speichern, alle Differenzen prüfen und erst danach bestätigen. Spätere Bewegungen bleiben erhalten, weil nur Ist minus eingefrorenes Soll gebucht wird. Sobald eine andere Liste mit derselben Kombination aus Artikel und Ort bestätigt wird, ist die ältere offene Zählung für diese Position überholt. Die betroffene Liste bleibt lesbar und muss neu erstellt werden.
7. **Bestellungen** enthalten Pakete, Komponenten und Journal. Manuelle Bestellungen ab offen buchen sofort. Versand, Abschluss und reine Erstattung lassen den Abgang bestehen. Storno bzw. vollständige physische Retoure gleichen den noch gebuchten Rest aus. Teilrückläufe als kumulierte Paketanzahl eintragen. Eine finanzielle Gutschrift allein ist kein Warenzugang.

## Zählliste per CSV ausfüllen

1. Unter **Inventur** eine Liste anlegen. „Zählliste als CSV“ lädt alle Positionen herunter, auch bei aktivem Filter. Für die Inventur ist `correct_stock` erforderlich, für den Download zusätzlich `export_data` und für die Übernahme zusätzlich `manage_imports`.
2. Im Tabellenprogramm SKU, Ort und Kennungen als Text öffnen. Nur die Spalte **Ist** ändern. Ganze Zahlen ab 0 verwenden. Eine leere CSV-Zelle erhält den gespeicherten Wert, eine Null bedeutet ein leeres Fach. Zum Zurücksetzen eines gespeicherten Zählwerts im Webformular das Ist-Feld leeren und speichern.
3. Unter **Ist-Werte aus CSV übernehmen** die Datei hochladen. Teilmengen von Zeilen sind zulässig. Die Prüfung umfasst die gesamte Datei. Fremde, doppelte, veränderte oder veraltete Zeilen stoppen die Übernahme. Nach Änderungen eine frische Vorlage herunterladen.
4. Über „Offen“ fehlende Zählungen ergänzen, dann „Abweichungen“ prüfen. Erst „Inventur verbindlich buchen“ verändert den Bestand. Die Bestätigung gilt unabhängig vom Filter für die ganze Liste.

## Easybill-Rechnungsausgangsbuch auswerten

**Easybill-Importe → Datei auswählen → Spalten erkennen.** Der [Beispielexport](docs/ausgangsbuch.csv) enthält fiktive Rechnungen und Stornos. Das Ausgangsbuch hat eine Zeile pro Buchung. Die Anwendung verwirft Kundenfelder, Fälligkeit, Zusatzinfo und den freien Dokumententitel vor der Speicherung. Dateiname, Belegnummer und erkannte Marktplatzreferenzen bleiben im zugriffsgeschützten Verlauf. Dateinamen daher ohne personenbezogene Angaben wählen.

1. Belegdatum, Netto, Steuer und Brutto je Währung prüfen. Die Summenzeile dient der Kontrolle. Umsätze enthalten die Vorzeichen der Datei, Stornos erscheinen an ihrem eigenen Datum. Die Ansicht zeigt immer eine Datei. Überlappende Exporte lassen sich einzeln prüfen und werden weder untereinander noch mit dem Dashboard addiert.
2. Unter „Umsatz nach Belegdatum“ Tag, Woche, Monat oder Jahr wählen. Nach Kanal, Art, Datum oder Referenz filtern. Der Export erfordert zusätzlich das Recht `export_data`. Bei leeren Steuerspalten wird die Abdeckung angezeigt. Eine Centdifferenz bleibt sichtbar. Easybill-Rohgewinn wird aus diesem Buch nicht übernommen.
3. Der Kanal ergibt sich nur aus vollständig erkannten Titelformaten für Amazon, eBay, Etsy und TikTok Shop. Eine zweite abweichende Nummer im TikTok-Titel verhindert die Zuordnung. Ohne eindeutigen Treffer bleibt der Kanal unbekannt. Die Nummern sind Vorschläge aus dem Titel. Vor der Bestätigung gegen die Originalrechnung prüfen.
4. Existieren bereits passende Easybill-Bestellungen, „Ergänzungen prüfen“ öffnen und anschließend in der Gesamtansicht bestätigen. Es werden nur fehlende Daten, Kanäle und Bestellreferenzen ergänzt. Der Verlauf protokolliert die Änderung. Buchungsstatus, Preise und Bestand bleiben erhalten. Bei einem Storno den verlinkten Beleg öffnen und den tatsächlichen Warenfluss prüfen.
5. Sind noch keine Positionen vorhanden, anschließend die Rechnungsposten hochladen. Im Schritt „Belegdaten ergänzen“ das gespeicherte Buch auswählen oder direkt als zweite CSV anhängen. Der Vergleich erfolgt über die vollständige Dokumentennummer einschließlich führender Nullen. Bei vollständig bekannten Positionsbeträgen werden Netto, Währung und soweit vorhanden Brutto verglichen. Stornos, mehrfach vergebene Referenzen und widersprüchliche Summen bleiben im Lauf zur Prüfung. Im bestandswirksamen Modus bleiben auch Belege ohne Treffer im ausgewählten Buch ungebucht.

Das Ausgangsbuch allein liefert keine SKUs oder Paketanzahlen. Es kann deshalb keine Artikelverkäufe, Lagerabgänge, pro Stück erzielten Preise oder verlässlichen Deckungsbeiträge belegen. Dafür werden Rechnungsposten oder geprüfte API-Positionen benötigt.

### Stornos und Ersatzrechnungen prüfen

1. Im Ausgangsbuch **Stornos prüfen** öffnen. [Die Ansicht](docs/screenshots/stornos.png) stellt das Storno der Rechnung mit derselben Dokumentennummer gegenüber. Ein fehlendes Original oder ein abweichender Betrag bleibt sichtbar.
2. Als Ersatz kommt eine weitere, nicht stornierte Rechnung im selben Buch mit gleicher Marktplatzreferenz, gleichem Kanal und gleicher Währung infrage. Sie darf nicht vor dem Original liegen. Fehlt das Original, gilt das Stornodatum als frühester Termin. Die Referenz allein beweist keinen Ersatz. Belege und Versand vor der Bestätigung kontrollieren.
3. Unter **Prüfstand dokumentieren** Ersatzrechnung, reine Finanzkorrektur oder belegten Warenrücklauf auswählen und ohne Kundendaten begründen. Das Recht `add_cancellationreview` ist dafür zusätzlich erforderlich. Pro Buch kann eine Ersatzrechnung nur einmal zugeordnet werden. Bei einer Korrektur den Fall wieder öffnen. Die vorherige Entscheidung bleibt im Verlauf.
4. Über die verlinkte Bestellung die Bewegungen prüfen. Nur einen tatsächlich eingegangenen, noch offenen Rücklauf dort erfassen. Der Prüfstand gilt nur für das geöffnete Buch und ändert weder Bestellung noch Lagerbestand. Ein erneut hochgeladenes Buch hat einen eigenen Verlauf.

## Zusammengefasste Rechnungsposten vergleichen

Unter **Easybill-Importe** den [Beispielexport mit Sammelposten](docs/sammelposten.csv) öffnen. Enthält die Spalte `Dokumentennummer` kommagetrennte Listen, öffnet sich die Auswertung für die gesamte Datei. Auch die einzelnen Zeilen derselben Datei bleiben dort. So wird kein Teil eines zusammengefassten Exports versehentlich als eigenständige Bestellung gebucht.

1. Unter **Mit Rechnungsausgangsbuch vergleichen** ein bereits eingelesenes Buch wählen oder das [passende Buch](docs/ausgangsbuch.csv) hochladen. Für beide Dateien sollte derselbe Zeitraum gelten. Die Ansicht zeigt gemeinsame und fehlende Belegnummern. Führende Nullen bleiben erhalten.
2. Nettoumsatz und Steuer werden einmal je Zeile summiert. Ein Punkt oder Komma trennt die Nachkommastellen, Tausendertrennzeichen sind im Sammelformat unzulässig. Beträge mit bis zu 16 Nachkommastellen bleiben im Original erhalten. Der Abgleich vergleicht je Währung die Summen vor der Anzeige auf Cent. Brutto der Posten ergibt sich aus Netto plus Steuer. Das Buch liefert den ausgewiesenen Rechnungsbetrag.
3. Unter **Bruttoabgleich** die Gruppen prüfen. Beispielhaft verknüpft eine gemeinsame Versandzeile zwei Rechnungen. Sämtliche Zeilen, die direkt oder indirekt über Belegnummern zusammenhängen, werden als eine Gruppe abgeglichen. Der Gruppenbetrag sagt nichts über die Aufteilung auf einzelne Rechnungen aus.
4. Über SKU, Titel oder Dokumentennummer suchen und nach abweichenden Mengen, Stornobezug oder fehlenden Zuordnungen filtern. Der Export enthält die Auswahl, die Summen darüber gelten für die gesamte Datei. `Nummer` ist die Verkaufs-SKU, wenn `Nummer (Rechnungsposten)` leer ist. Abweichende befüllte Nummern bleiben offen. Die aktuell gepflegten Regeln bestimmen die angezeigten Basismengen und rechnerischen Einzelpreise. Mixe ohne Preisverteilung erhalten keinen Komponentenpreis.
5. Die Auswertung erzeugt keine Lagerbewegungen und keine zusätzlichen Umsätze im Dashboard. Eine Zeile mit drei verkauften Paketen und zwei Rechnungsnummern enthält keine Zuordnung der drei Pakete zu den einzelnen Rechnungen. Auch bei gleicher Menge und Belegzahl können Stornos die Verteilung verändern. Für konkrete Buchungen einen Einzelpostenexport oder geprüfte API-Positionen verwenden. Nach Aktualisierung alte, fehlgeschlagene Sammelimporte neu hochladen.

### Mit Einzelpositionen im System abgleichen

Nach dem Import detaillierter Easybill-Belege im Sammelpostenlauf **Einzelpositionen abgleichen** wählen. [Die Ansicht](docs/screenshots/positionsabgleich.png) zeigt je Zeile die Paketanzahl und den Nettowert aus beiden Quellen. Über die Belegliste lassen sich verknüpfte Bestellungen aufrufen. Der CSV-Export berücksichtigt die aktuellen Filter.

- **Passend** bedeutet, dass für alle genannten Rechnungen die exakte Verkaufs-SKU gefunden wurde und Paketmenge und Nettosumme in gleicher Währung übereinstimmen. Mehrere Einzelpositionen werden vor der Rundung auf Cent addiert. Steuer, Versand und die physische Auflösung sind getrennt zu prüfen.
- **Abweichung** kennzeichnet Unterschiede bei Menge oder Netto. **Unvollständig** weist auf fehlende Belege, SKUs oder Nettowerte hin. **Zusätzlich** zeigt eine Verkaufs-SKU, die nur in den Einzelpositionen des Belegs vorkommt.
- **Prüfen** betrifft unter anderem Stornos im verknüpften Buch, Rückläufe, fehlende Währungen und mehrfach verwendete Kombinationen aus Beleg und SKU. Solche Zeilen werden nicht automatisch aufgeteilt. Ohne verknüpftes Buch fehlen dessen Stornohinweise.

## Easybill-Rechnungsposten einzeln importieren

1. Zunächst den Bestand durch Anfangsbuchung oder bestätigte Zählung festlegen. Schon enthaltene frühere Verkäufe gehören in die **Analyse**. Der Rechnungspostenexport allein ergibt keinen Anfangsbestand.
2. Unter **Easybill-Importe** eine CSV ohne unnötige Kundenspalten hochladen. UTF-8 mit oder ohne BOM und Windows-1252 werden unterstützt. Die Anwendung bewahrt die Quelldaten je Lauf auf. Dateigrenze 25 MB und 100.000 Zeilen. Die mitgelieferten [Rechnungsposten](docs/easybill.csv) und [Artikel](docs/artikel.csv) sind rein fiktiv.
3. Zuordnung kontrollieren. Die beiden Nummern- und Beschreibungsfelder bleiben getrennt. Bei zwei passenden Verkaufs-SKUs die richtige Spalte auswählen oder die Position später einzeln klären. Bei Bedarf ein Profil speichern. Das Profil speichert Feld- und Wertzuordnung. Modus und Zeitraum sind bei jedem Lauf neu festzulegen.
4. Wertbasis je Spalte anhand einer bekannten Rechnung prüfen. Bis dahin „Nur Originalwert“ verwenden. Bei 2 Paketen zu 50 Stück und 10 EUR Netto **für die Zeile** sind das 5 EUR je Paket und 0,10 EUR je Stück. Dieselbe Rechnung mit dem Quellwert 5 benötigt „Je Paket“. Steuerbetrag und Steuersatz unterscheiden. EK und Rohgewinn nur bei geklärter Definition übernehmen. Mehrdeutige Zahlen wie 1.234 benötigen eine explizite Formatwahl.
5. Ein Exportzeitraum gilt nur als Intervall. Ein festes Datum oder ein Kanal darf nur für eine entsprechend bekannte Datei ergänzt werden. Die Dokumentennummer ist keine Marktplatzreferenz. Ohne exakte Datierung erscheinen Belege nur in den passenden Gesamtsummen. Eine fehlende Zuordnung bleibt erkennbar.
6. **Nur Analyse** ist voreingestellt. Für neue, tatsächlich bestandswirksame Rechnungen ausdrücklich umschalten. Ein Stichtag schließt ältere sowie undatierte Belege von der Abbuchung aus. Ohne Stichtag umfasst die bestätigte Auswahl auch undatierte Belege. Stückzahlen, Beträge, unbekannte SKUs und Fehlbestände in der Vorschau prüfen. Bei Zeilenfehlern die Quelle oder das Mapping korrigieren.
7. Bestätigen und den Lauf im Verlauf öffnen. Wiederholungen und Teilbelege erzeugen keinen zweiten Abgang. Unklare Dokumentidentitäten im Lauf unter „Nur Klärfälle“ prüfen. Unbekannte Warenpositionen unter **Klärfälle** einzeln zuordnen, als Nichtlagerposition bestätigen oder nach Pflege der Regeln am Beleg neu auflösen. Versand, Gebühren und Druckleistungen bleiben kaufmännische Zeilen. Bei bereits gebuchten Positionen wirkt nur die Differenz.
8. Nachbuchung einzeln oder über erneute Vorschau im bestandswirksamen Modus. Über „Rücknahme prüfen“ können eindeutige Neuanlagen und Nachbuchungen ohne spätere Änderungen gegengebucht werden. Zurückgenommene Neuanlagen bleiben als gesperrte Belege erhalten. Bei Folgeänderungen, Wertkorrekturen und Stammimporten ist die Einzelkorrektur erforderlich.

Für einen isolierten Probelauf Kategorie `Test` mit Präfix `TEST-` anlegen, Artikelbeispiel importieren und `TEST-A50` als Verkaufsvariante von `TEST-A` mit Faktor 50 definieren. Im Rechnungsbeispiel sind Netto und Steuer Zeilenwerte. Die erste Position ergibt 100 Sticker. `TEST-OFFEN` bleibt absichtlich ungeklärt.

### Datum und Kanal aus einem zweiten Export ergänzen

Bei der Feldzuordnung optional eine [Belegdatei](docs/belege.csv) hochladen. Den Export vorher auf `Dokumentennummer` und mindestens eine der Spalten `Dokumentdatum`, `Vertriebskanal` oder `Marktplatz-Bestellnummer` beschränken. Keine Kundenfelder aufnehmen. Pro Dokumentennummer ist genau eine Zusatzzeile möglich. Führende Nullen erhalten. Datumsformat JJJJ-MM-TT oder TT.MM.JJJJ verwenden. Die zulässigen Kanäle stehen im Formular. Eine Marktplatzreferenz setzt einen belegten Kanal voraus.

Die Vorschau weist Treffer, fehlende Ergänzungen und ungenutzte Zusatzzeilen aus. Fremde Zusatzzeilen erzeugen keine Bestellung. Widersprüche zu den Rechnungsposten, doppelte Schlüssel oder eine Datei ganz ohne Treffer verhindern die Bestätigung. Bei fehlender Zuordnung greifen nur ausdrücklich eingetragene Vorgaben. Die Datei gehört zum Lauf und wird beim erneuten Prüfen übernommen. Sie lässt sich im Mapping ersetzen oder entfernen. „Vorschau erneuern“ behält die Auswahl bei. Für bestehende historische Rechnungen die Ergänzung zuerst in „Nur Analyse“ durchführen.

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
