# Entwicklungsauftrag für Codex – Fan-Kultur Xperience Lagerbestand

## Ziel und Arbeitsweise

Entwickle das bestehende Repository `Phantomias1403/Lagerbestand` (Branch `master`, sofern weiterhin aktuell) zu einer dauerhaft nutzbaren, zuverlässigen und professionellen Lagerverwaltungssoftware für Fan-Kultur Xperience GmbH weiter. Das Unternehmen verkauft vor allem Aufkleber in unterschiedlichen Mengenvarianten, Sticker-Mixe und Klebeband sowie weitere Fanartikel über mehrere Verkaufskanäle. Stiqory ist eine weitere Marke. Die Software läuft derzeit primär als Suchsystem für Lagerorte. Die vorhandenen weiteren Funktionen sind noch nicht ausreichend zuverlässig oder praktisch nutzbar. Die zentrale Aufgabe ist daher, die tatsächlichen Warenbestände, Verkaufsdaten und Bestellungen in einem konsistenten System zusammenzuführen.

Arbeite im vorhandenen Projekt selbstständig bis zur funktionsfähigen Umsetzung. Analysiere den gesamten relevanten Code, das Datenmodell, Migrationen, UI, Importpfade, Tests und Deployment-Konfiguration. Ermittle konkrete Fehler, behebe ihre Ursachen und integriere die folgenden Funktionen. Nutze das vorhandene Django-Projekt und erhalte die vorhandenen Daten. Du darfst Architektur, interne Struktur und Gestaltung umfassend verbessern, sofern die bestehenden Arbeitsabläufe und Daten erhalten bleiben. Vermeide einen unnötigen Komplettneubau. Verwende nachvollziehbare, wartbare Module und eine zentrale Geschäftslogik statt mehrfach implementierter Bestandsberechnungen.

Erstelle zuerst einen kurzen Befund und eine interne Reihenfolge der Arbeiten. Fahre anschließend direkt mit der Umsetzung fort. Kläre offene fachliche Entscheidungen, soweit möglich, über konfigurierbare Regeln, Vorschauen und sinnvolle sichere Voreinstellungen. Erfinde keine SKU-Konventionen, Preise oder vorhandenen Produktionsdaten. Arbeite ohne produktive API-Zugänge mit repräsentativen, anonymen Testdaten. Ein fehlender produktiver Zugang darf die Implementierung und Offline-Prüfung nicht verhindern. Dokumentiere ausdrücklich, welche Live-Prüfungen noch ausstehen. Keine produktive Datenbank verändern, keine echten Bestellungen erzeugen, keine Marketplace-Bestände oder andere externe Geschäftsdaten schreiben.

## Prioritäten und Umfang

P0: Zuverlässige Artikel- und Lagerortsuche, physische Stückbestände, Varianten und Mixe, Bestandsbewegungen, Inventur, Easybill-CSV-Import, nachvollziehbare Bestellungen und Datenintegrität.

P1: Easybill-API-Import, sofern die benötigten Daten zugänglich sind, Auswertungen, Mindestbestand, Lagerreichweite, Nachbestellvorschläge, moderne Bedienoberfläche, Benutzerrechte, Datensicherung und praxistaugliches Hostinger-Deployment.

Vorerst nachrangig: direkte Marktplatzimporte (Amazon, eBay, Etsy, TikTok Shop, eigener Shop, LitCommerce), Einkaufsbestellungen, umfassende Lieferantenverwaltung, Kommissionierung und Versandabwicklung. Die Versandabwicklung bleibt aktuell bei Easybill. Erhalte vorhandene funktionierende Integrationen, stelle sie transparent als optional bzw. noch nicht vollständig getestet dar. Führe keinen zweiten automatisch bestandswirksamen Import für dieselbe Bestellung ein. Keine Barcode-Scanner-Funktion implementieren. Lege für diese späteren Ausbaustufen einen klaren Backlog in der Dokumentation an. Verwende keinen Platzhalterbutton, der in der Oberfläche eine fertig implementierte Funktion behauptet.

## 1. Analyse des vorhandenen Systems

Prüfe insbesondere:
- `lagerbestand_site/core/models.py`, `utils.py`, `views.py`, `urls.py`, `forms.py` und die Templates sowie vorhandene Tests.
- `lagerbestand_site/core/easybill.py`, `lagerbestand_site/amazon/importer.py`, die übrige Amazon-App und vorhandene Import-Management-Commands.
- Migrationen, Datenbankeinstellungen, Login/Benutzerverwaltung, Backup-/Restore-Funktionen, CSV-Import, Startskripte, requirements.txt, vorhandene Docker-/Serverkonfiguration und README.
- Prüfe, welche Funktionen tatsächlich zusammenarbeiten und welche nur fragmentarisch implementiert sind.

Bei der vorbereitenden Codeinspektion wurden konkrete Ansatzpunkte gefunden, die du im aktuellen Stand bestätigen und beheben sollst:
- `allocate_stock_for_order` in core/utils.py zieht derzeit nur bei offen/bezahlt Mengen ab. `sync_stock_movements_for_order` baut abgebuchte Bewegungen neu auf. Prüfe insbesondere, dass ein Abschluss oder Versand einer Bestellung niemals fälschlich Ware zurückbucht und Storno/Retoure nur bei tatsächlicher Berechtigung und in korrekter Menge gegenbucht.
- Die Bestandssynchronisierung nutzt derzeit die direkte Positionsmenge am Artikel. Prüfe, ob Suffix-Multiplikatoren und Mix-Komponenten auf allen Import- und Bearbeitungspfaden korrekt in physische Basiseinheiten aufgelöst werden.
- Die Easybill-Importlogik erzeugt teils unbekannte SKUs als einzelne Stickerartikel und liest SKU-Felder wie number/item_number. Prüfe die tatsächlichen Easybill-Felder und verhindere eine versehentliche Anlage variantenbezogener Fantasieartikel oder falscher Kategorien.
- Der Amazon-Import überspringt teilweise unbekannte SKUs. Prüfe die Datenintegrität und die Konsistenz mit der gemeinsamen Bestandslogik. Eine Bestellung aus Easybill und direkt vom Marktplatz darf nicht doppelt zählen.
- Der vorhandene CSV-Artikelimport kann Bestände bei fehlenden oder unlesbaren Feldern auf 0 setzen. Behebe solche stillen Überschreibungen. Artikelstamm- und Verkaufsdatenimporte brauchen unterschiedliche Semantik.
- Der vorhandene Nutzerverwaltungsmodus kann optional sein. Prüfe Server- und Objektberechtigungen, insbesondere bei Bestandskorrekturen, Export, Backup, Import und administrativen Aktionen.
- Prüfe die historisch aufgetretene NOT NULL category_id-Problematik und die teilweise unterschiedliche Dokumentation zu SQLite, MySQL und PostgreSQL.
Diese Hinweise sind keine abschließende Fehlerliste. Untersuche das aktuelle Repository und behebe weitere nachvollziehbare Defekte.

## 2. Artikelstamm, SKU-Regeln und physische Bestände

Der physische Bestand wird pro tatsächlichem Produkt bzw. Einzelmotiv gespeichert. Bei Aufklebern ist die Basiseinheit ein einzelner Sticker, bei Klebeband eine Rolle, bei anderen Produkten die sinnvoll konfigurierte Basiseinheit. Verkaufskanäle verwenden momentan dieselben SKUs. Die Menge eines verkauften Pakets darf nicht mit der Menge einzelner Lagerartikel verwechselt werden.

Beispiel mit fiktiven SKUs:
- Basismotiv ST-FAN-A hat 1.000 einzelne Sticker.
- Verkaufsvariante für 50 Sticker: 2 verkaufte Pakete entnehmen 100 Stück.
- Verkaufsvariante für 100 Sticker: 1 verkauftes Paket entnimmt 100 Stück.
- Verkaufsvariante für 300 Sticker: 1 verkauftes Paket entnimmt 300 Stück.
- Nach allen drei Positionen sind 500 Einzelsticker übrig. Es gibt keinen zusätzlichen physischen Bestand für die Packungsgrößen.
- Ein Mix aus 4 Motiven zu je 25 Stickern entnimmt bei Bestellung von zwei Mixen je 50 Sticker von vier Basismotiven. Ein Mix darf nicht zusätzlich als physisches Gesamtprodukt abgebucht werden, sofern er aus den Basiskomponenten zusammengestellt wird.

Implementiere eine klare Datenstruktur für physische Artikel, Verkaufs-SKUs/Varianten und Stücklisten (Mixe). Nutze vorhandene ArticleMixComponent-, Category-, EndingCategory- und EndingComponent-Modelle sinnvoll oder migriere sie abwärtsverträglich. Erkennt oder konfiguriert werden können Präfix, Suffix, Multiplikator, Basiseinheit und exakte SKU-Zuordnungen. Regeln müssen nachvollziehbar sein, eindeutige Vorrangregeln haben und sich in einer verständlichen UI pflegen und an Test-SKUs ausprobieren lassen. Explizite Zuordnungen gehen vor allgemeinen Regeln. Erfinde keine konkreten Suffixe. Bei widersprüchlicher oder unbekannter Zuordnung Bestellposition speichern und zur Klärung anzeigen, keine falsche Bestandsänderung ausführen. Verhindere zirkuläre bzw. ungültige Stücklisten, Mehrfachabbuchungen und stille Rundung von Stückmengen.

Die Bestellposition speichert die Original-Verkaufs-SKU, Artikelbeschreibung, Paketanzahl, Einheiten pro Paket beziehungsweise Mix-Auflösung, zugeordnete physische Artikel und deren Mengen sowie die originalen monetären Werte. Historische Buchungen bleiben anhand der zum Buchungszeitpunkt verwendeten Regeln erklärbar. Spätere Änderungen eines Multiplikators dürfen alte Bewegungen nicht unbemerkt verändern. Änderungen müssen bewusst und nachvollziehbar auf betroffene Bestellungen angewendet werden können.

Artikelstamm:
- Name, SKU, Kategorie, Bild, Marke (optional z. B. Fan-Kultur oder Stiqory), Thema, Verein/Stadt und Format, soweit sinnvoll und bekannt.
- Netto-Einkaufspreis pro physischer Basiseinheit und ein Netto-Verkaufspreis pro Basiseinheit als eigener, klar benannter optionaler Artikelstammwert. Preise mit Decimal und ausreichender Genauigkeit für Cent-Bruchteile speichern, nicht auf 2 Nachkommastellen pro Sticker runden. Einkaufspreis unbekannt und Einkaufspreis 0 unterscheiden.
- Zusätzlich tatsächlich realisierte Verkaufspreise aus Bestellpositionen berechnen und den letzten sowie gewichteten durchschnittlichen Preis je physischer Einheit anzeigen. Originalwerte je Verkaufsvariante und Bestellung erhalten. Bei Mixen nur nach dokumentierter, konfigurierbarer Verteilungsregel Preis oder Umsatz auf Komponenten zuordnen. Ohne Verteilungsregel Umsatz dem Mix zuordnen und physische Verkäufe der Komponenten trotzdem korrekt auswerten. Kein mehrfaches Addieren desselben Umsatzes.
- Optionale EAN, Lieferant als einfacher Stammdatenwert, Lieferzeit, Mindestbestellmenge, Nachbestellziel und Mindestbestand. Keine eigene umfassende Einkaufs-/Lieferantenverwaltung in dieser Phase.
- Aktive/inaktive Artikel, sichere Archivierung mit erhaltenen Bewegungen, keine Löschung historisch referenzierter Artikel.
- CSV-Stammdaten-Import/-Export mit Feldmapping, Vorschau, Validierung und Fehlerliste. Fehlende Felder ändern bestehende Werte nicht. Bestandsänderungen erfolgen über einen dokumentierten Buchungsvorgang statt stillem Überschreiben.

## 3. Lagerplätze, Suche und Bestandsbewegungen

Die schnelle Suche nach SKU, Artikelname und Lagerort ist derzeit der wichtigste tatsächlich genutzte Workflow. Sie soll mindestens genauso schnell und bequem bleiben, auch für mehrere Tausend Artikel. Biete schnelle Suche (inkl. exakter SKU, Teilstrings, Varianten-Auflösung), gute Filter, Tastaturbedienung und eine klare Anzeige des Haupt- und Nebenlagerorts. Halte die bestehende Zuordnung beim Upgrade vollständig aufrecht.

Implementiere getrennte Bestände pro Lagerort und Summe je physischem Artikel. Mehrere Lagerorte sind möglich. Eine Umbuchung zwischen zwei Lagerorten ändert den Gesamtbestand nicht. Erhalte vorhandene Standorttexte und Bestände. Falls aus Altbeständen nicht bekannt ist, wie sich ein Artikel auf Haupt- und Nebenlager verteilt, übertrage seinen Gesamtbestand genau einmal in einen dafür sichtbaren, zu klärenden Bestand bzw. eindeutig zugeordneten Lagerort. Erfinde keine Verteilung.

Buchungsarten: Wareneingang, Abgang/Verkauf, Storno/Retoure, Verlust, Inventurdifferenz, Korrektur, Lagerumbuchung und dokumentierter Anfangsbestand. Jede Buchung speichert Artikel, Lagerort(e), vorzeichenbehaftete Menge, Zeitpunkt, Grund, Benutzer/Systemquelle und gegebenenfalls Bezug zur Verkaufsposition/Import-ID. Keine doppelte Wirkung und keine stillen Änderungen historischer Buchungen. Korrekturen über nachvollziehbare Gegen- oder Differenzbuchungen.

Definiere eine gemeinsame transaktionale Bestandsbuchungslogik, die in manueller Bearbeitung, CSV, API, Inventur und späteren Integrationen genutzt wird. Nutze passende Datenbankconstraints und Schutz gegen parallele Buchungen/Doppelimporte; prüfe Rollbacks. Bestandsänderung und Bewegungsprotokoll müssen konsistent sein. Der berechnete Bestand muss jederzeit mit dem Bewegungsjournal abgleichbar sein. Bei Live-Import und manuellen Buchungen sichtbare Fehlbestände melden; keine negativen Werte auf 0 kappen oder Bestellungen verschwinden lassen. Negative Bestände durch echte Sales können bewusst dokumentiert und als Klärfall sichtbar werden, statt reale Verkaufsdaten zu verlieren. Keine willkürliche Entnahme aus unbekannten Lagerplätzen; Entnahmereihenfolge konfigurierbar machen oder Lagerort als ungeklärt behandeln.

Implementiere Inventur mit vorbereiteten Zähllisten nach Lagerplatz oder Kategorie, Soll-/Ist-Vergleich, Differenzvorschau und bestätigter Korrekturbuchung, Zähldatum, Verantwortlichem und Historie. Optional Bestandszählung aus CSV übernehmen. Berücksichtige zwischenzeitlich entstandene Buchungen, damit Inventuren keine aktuellen Verkäufe überschreiben.

## 4. Easybill-Rechnungsposten-CSV – zentrale Importfunktion

Diese Funktion ist besonders wichtig. Easybill ist die zentrale Verkaufsdatenquelle. Der Nutzer hat bereits einen realen Rechnungspostenexport für 2026 benutzt. Dessen tatsächliche Kopfzeile lautet:

```csv
Nummer;Beschreibung;Anzahl;"Nummer (Rechnungsposten)";"Beschreibung (Rechnungsposten)";Dokumentennummer;Dokumentenland;Versandzielland;Steuerland;Steuersatz;EK;Steuer;Rohgewinn;Nettoumsatz;Währung
```

Der frühere Export hatte rund 11.665 Datenzeilen und enthält auch Zeilen mit leeren Nummernfeldern, z. B. individuelle Druckaufträge. Die echten Geschäftsdaten sind nicht Bestandteil dieses Prompts oder eines öffentlichen Repositories. Nutze anonymisierte Fixtures, die dieselbe Struktur abbilden. Wenn der Nutzer eine echte Exportdatei bereitstellt, analysiere sie lokal und speichere sie außerhalb des versionierten Codes.

Importiere CSV-Exporte robust mit semikolongetrennten und gängigen alternativen CSV-Formaten, Anführungszeichen, eingebetteten Trennzeichen, BOM, UTF-8/typischen Windows-Kodierungen, deutschen oder internationalen Dezimaldarstellungen und großen Dateien. Verwende CSV-Parser statt split(';'). Unterstütze ein manuelles Feldmapping und speicherbare Easybill-Importprofile. Prüfe die tatsächliche Semantik beider Nummernfelder und der Beschreibungsfelder anhand bekannter Artikel. Biete eine Vorschau solcher Zuordnungen. Verwende vorhandene Artikel-SKUs und explizite Regeln. Fehlende SKU, Versandkosten, Rabatte, individuelle Druckleistungen, Gebühren, Gutschriften und sonstige Nicht-Lagerpositionen müssen sauber behandelt werden. Speichere die relevanten kaufmännischen Positionen, ohne sie blind als Bestandsartikel anzulegen. Unsichere Zuordnungen kommen in die Klärliste.

Für jede Position dauerhaft erhalten:
- Quellformat, Importlauf, Dokumentennummer, originale SKU-Felder und Originalbeschreibung, Anzahl, Währung, verfügbare Länder-, Steuer- und Wertangaben.
- Ermittelter Bestell-/Dokumentbezug, Zuordnung zur Verkaufsvariante, physische Mengen und zugehörige Bewegungen oder erklärter Grund für keine Buchung.
- Originale Preis-/Kosten-/Umsatzdaten und daraus abgeleitete Werte. Prüfe anhand der Exportsemantik, welche Werte pro Stück, pro Verkaufseinheit oder pro Zeile gelten. Verlasse dich nicht blind darauf, dass Nettoumsatz/EK den gesamten Zeilenwert darstellen. Bei Unklarheit Nutzer im Importprofil die Semantik festlegen lassen, mit plausibilisierter Beispielrechnung. Steuer, Rabatte und Versandkosten getrennt behandeln. Keine falschen Netto-/Brutto-Umrechnungen.
- Wenn ein Verkaufspaket 50 Sticker beinhaltet und die bestätigte Nettosumme einer Position 5 EUR für ein Paket ist, beträgt der reale Netto-Verkaufspreis 0,10 EUR pro Sticker. Bei zwei Paketen mit 10 EUR Nettosumme sind es weiterhin 0,10 EUR. Nicht nochmals durch Stückzahl teilen, wenn das Quellfeld bereits je Einzelstück vorliegt.
- Rohgewinn/EK aus Easybill nur gemäß bestätigter Definition übernehmen. Unbekannte oder nicht gepflegte EK nicht als echten Nullpreis und nicht als verlässlichen Gewinn behandeln.

Gruppiere zusammengehörige Positionen über zuverlässige Dokument-/Bestellidentifikatoren. Erhalte Importherkunft und Originalwerte auch bei nicht erkannter Identität. Eine Dokumentennummer ist nicht automatisch eine Marketplace-Bestellnummer. Die konkrete Kopfzeile hat keine eigenen Bestelldatum-, Kunden- oder Marktplatzfelder. Fehlende Daten über einen ergänzenden Dokumentexport, verlässliche API-Daten oder explizite Nutzereingaben ergänzen. Ein Importzeitpunkt ist kein Verkaufsdatum, ein Dokumentenland ist kein Marktplatz und ein 2026-Exportzeitraum kein exaktes Bestelldatum. Wenn nur ein Zeitraum bekannt ist, verwende ihn ausschließlich für passende aggregierte Zeitraum-Auswertungen; tägliche Verläufe und Bestellkanalstatistiken bleiben bis zur tatsächlichen Zuordnung entsprechend unvollständig markiert. Verarbeite nur die benötigten Kundendaten.

Ablauf:
1. Datei auswählen, Format und Felder erkennen, Umfang und Zeitraum anzeigen, Mapping bestätigen.
2. Vorschau ohne Bestandsänderung: neue/aktualisierte/bereits bekannte Dokumente und Positionen, unzugeordnete SKUs, ausgeschlossene Nicht-Lagerpositionen, physische Mengen je Artikel, erwartete Bestandsdifferenzen, Werte und Warnungen.
3. Importmodus ausdrücklich auswählen. Historischer Analyseimport speichert Bestellungen und Verkaufszahlen ohne Bestandsabbuchung. Bestandswirksamer Import bucht nur die relevanten, noch nicht gebuchten Bewegungen. Die historische Analyse ist bei erstmaligen Altimporten die sichere Voreinstellung, weil Altverkäufe oft schon in vorhandenen Beständen berücksichtigt sind. Ermögliche die kontrollierte Festlegung eines Bestandsstichtags/Anfangsbestands, unklare Altdaten zur Klärung und bewusstes Nachbuchen.
4. Importiert wird transaktional, mit sichtbarem Fortschritt, Fehlerdetails je Zeile/Bestellung und Ergebnis-Zusammenfassung. Problematische Buchungen dürfen weder Teilabgänge erzeugen noch still verworfen werden.
5. Wiederholte Importe derselben Datei und überlappender Zeiträume sind idempotent. Dateihash allein reicht nicht. Nutze stabile externe IDs, soweit verfügbar, und robustes dokumentbezogenes Positionsmatching. Erhalte mehrere tatsächlich identische Positionen eines Dokuments getrennt, falls sie legitim mehrfach vorkommen. Wenn ein Export lediglich Teilpositionen enthält oder Identität/Änderungen nicht sicher erkannt werden können, keine fehlenden Positionen löschen oder fälschlich stornieren. Unsichere Dubletten in Klärliste.
6. Importhistorie: Datei/Profil/Datum, Ergebnis, Warnungen und Bewegungen, Detailansicht und erneute Verarbeitung korrigierter Zuordnungen ohne Doppelbuchung. Kontrolliertes Rückgängigmachen eines Importlaufs mit Vorschau und Gegenbuchungen, soweit dies fachlich eindeutig ist und abhängige Änderungen berücksichtigt werden.

Der bisherige Artikelstamm-CSV-Import bleibt separat zugänglich. Ein Rechnungspostenexport beschreibt Verkäufe und ist allein kein Nachweis für den absoluten aktuellen Lagerbestand. Der absolute Bestand ergibt sich aus dem Anfangsbestand bzw. einer bestätigten Inventur und dokumentierten Bewegungen.

## 5. Easybill API und Bestellverwaltung

Easybill ist bevorzugte Integrationsquelle, da die Verkaufskanäle bereits dort angebunden sind. Prüfe die aktuellen offiziellen API-Dokumentationen und vorhandenen Implementierungen. Verifiziere erreichbare Endpunkte, Authentifizierung, tatsächliches Datenformat, SKU-Felder, externe Identifikatoren, Dokumenttypen, Pagination, Datum, Kanal und Status. Nutze keine geratenen Endpunkte wie einen nicht nachgewiesenen /articles-Endpunkt. Schaffe eine robuste, read-only Verbindungskontrolle, Import von Dokumenten/Positionen, zuverlässige Differenzaktualisierung und auf Wunsch regelmäßigen inkrementellen Import mit überlappendem Zeitraum. Speichere Zugangsdaten ausschließlich serverseitig über Umgebungsvariablen oder geeignetes Secret-Handling. Keine Kundendaten oder API-Tokens in Git, Logs oder Mock-Fixtures.

Importiere API- und CSV-Daten über einen gemeinsamen Normalisierungs-, Zuordnungs- und Bestandsdienst. Wenn sich dieselbe Bestellung auf beiden Wegen oder zusätzlich durch eine direkte Schnittstelle finden lässt, verknüpfe anhand belegbarer Identifikatoren. Andernfalls markiere einen Klärfall. Kein blindes Doppelabbuchen. Bei Netzwerkfehlern oder Teilantworten den vorhandenen Bestand nicht verändern oder Daten löschen. Pagination, Rate Limits, Retries mit Backoff, Timeouts und sichtbare Synchronisationsfehler behandeln. Stelle Fortschritt und letzte erfolgreiche Synchronisierung bereit. Nicht benötigte direkte Marketplace-Importe nicht ausbauen. Übernehme weitere Schnittstellen erst später, falls Easybill eine wichtige Information tatsächlich nicht liefert.

Bestellübersicht mit Suchfunktion, Filter nach dokumentiertem Status, Zeitraum, Kanal, SKU, Marke, unzugeordneten/gebuchten Positionen sowie Details. Nachvollziehbare Darstellung von Paketen, realer Stückmenge, Preis und Bestandsbewegungen. Statuswechsel und Änderungsverlauf erhalten. Erlaubte manuelle Korrekturen lösen nur den erforderlichen Differenzeffekt aus. Nach bestätigtem bestandswirksamem Verkauf bleibt die Ware auch nach Statuswechsel zu abgeschlossen/versandt abgebucht. Stornierungen buchen entsprechend der ursprünglichen Abbuchung zurück. Rückerstattung ohne physischen Wareneingang ist nicht automatisch eine Retoure.

Der genaue Zeitpunkt einer Bestandsabbuchung hängt von der verfügbaren, belegbaren Dokumentart und dem Workflow ab. Verwende für die normale Easybill-Verkaufsquelle als sinnvollen Standard bestätigte bestandsrelevante Verkäufe bzw. Rechnungen, mit konfigurierbarer Regel und Vorschau. Entwürfe, Angebote und doppelte Folgebelege sind nicht automatisch bestandsrelevant. Falls echte Bestell-/Versandstatus verfügbar sind, unterstütze eine klar erklärte Wahl. Stelle die Unterscheidung zwischen physischen Beständen und gegebenenfalls reservierten Mengen dar. Kein zusätzliches Pack-, Versandlabel- oder Tracking-System in dieser Ausbaustufe.

## 6. Auswertungen, Lagerreichweite und Nachbestellung

Ein Dashboard soll betriebswirtschaftlich für den aktuellen Betrieb nützlich sein. Implementiere nachvollziehbare KPIs und Drilldowns mit frei wählbarem Zeitraum sowie Filtern nach Marke, Kategorie, Thema, SKU und Vertriebskanal, soweit Daten bekannt sind.

- Verkäufe, Bestell-/Dokumentzahlen, Netto- und bei vollständigen Steuerwerten Bruttoumsatz; Umsatz je Tag, Woche, Monat, Jahr und belegtem Verkaufskanal.
- Meistverkaufte physische SKUs nach Stückzahl und Verkaufsvarianten nach Paketanzahl, Topseller nach Umsatz, Retouren/Stornos und Entwicklung über Zeit.
- Verkaufte einzelne Sticker und Klebebandrollen aus den aufgelösten Basiseinheiten, Mix-Komponenten eingeschlossen. Kein Doppelzählen von Paketen und Bestandseinheiten.
- Gesamtbestandsentwicklung und Bewegungsverlauf. Lagerwert auf Basis des Netto-EK je physischer Einheit; unbekannte EK gesondert markieren und Abdeckungsgrad zeigen.
- Gewinn/Deckungsbeitrag anhand tatsächlich verfügbarer Kosten (Wareneinsatz, ggf. belegte Gebühren und Versandkosten). Wenn nur Wareneinsatz vorliegt, eindeutig als Rohertrag bzw. vor weiteren Kosten ausweisen. Keine Behauptung eines vollständigen Gewinns. Währungen korrekt behandeln; nicht ohne Kursgrundlage unterschiedliche Währungen addieren.
- Aktuelle Unterschreitungen von Mindestbestand, Fehlbestände, Bestands- und Klärfälle.
- Durchschnittlicher Absatz in physischen Stück pro Tag für konfigurierbare Zeitfenster (z. B. 30/60/90 Tage), nachvollziehbare Lagerreichweite = verfügbarer Bestand / durchschnittlicher Tagesabsatz. Bei fehlender Datumshistorie oder Absatz 0 passende Anzeige, keine irreführenden Zahlen. Historienabdeckung kenntlich machen.
- Nachbestellvorschläge anhand durchschnittlichem Absatz, konfigurierbarer Lieferzeit, Sicherheits-/Mindestbestand, Zielreichweite und Mindestbestellmenge bzw. Verpackungseinheit. Formel dokumentieren, Annahmen offenlegen, Bestehendes nicht automatisch bestellen. Ohne ausreichende Historie mindestens statische Mindestbestandwarnung bereitstellen. Exportierbare Nachbestellliste.
- Ladenhüter mit konfigurierbarem Zeitraum und positiver Lagermenge; fehlende Verkaufsdaten nicht mit nachgewiesenem Nichtverkauf verwechseln.
- Dashboard-Filter, verständliche Diagramme, konsistente Summen, CSV-Export für relevante Statistiken. Große Listen paginieren. Abfragen mit geeigneten Indizes und Aggregationen performant gestalten.

## 7. Benutzeroberfläche und Bedienung

Entwickle eine moderne, hochwertige und zurückhaltende Warenwirtschaftsoberfläche mit eigenständigem Erscheinungsbild für Fan-Kultur Xperience. Bewahre die deutsche Sprache und gestalte die wichtigsten Arbeitsabläufe für Desktop und mittelgroße Bildschirme, bei sinnvoller responsiver Nutzung auch für Smartphone/Tablet. Verwende ein konsistentes Designsystem mit guter Typografie, überzeugenden Tabellen, sinnvollen Abständen, dezenten Akzenten, klaren Statusanzeigen und ausreichendem Kontrast. Nutze das vorhandene Branding, falls vorhanden. Vermeide übermäßige Verläufe, Glassmorphism, generische KI-Dashboards, unnötig große Karten, dekorative Badges und animationslastige Oberflächen. Effizienz steht im Vordergrund.

Vorgeschlagene Navigation: Dashboard, Artikel/Lagerorte, Bestände/Bewegungen, Inventur, Bestellungen, Easybill-Importe/Klärfälle, Statistiken, Nachbestellvorschläge, Einstellungen. Rollenbasierte Angebote für Administration und Sicherungen. Globale, unmittelbar erreichbare schnelle SKU-Suche samt Lagerorttreffern. Detailseite je Artikel mit aktuellem Bestand, allen Lagerorten, Varianten, Bewegungen und Verkaufshistorie. Relevante Filter persistent halten. Tastaturbedienung, eindeutige leere Zustände, verständliche Fehlermeldungen, Bestätigungen bei relevanten Bestandsaktionen, Spinner/Fortschritt bei Importen. Kein Funktionsverlust durch die Neugestaltung. Nutze bestehende Template-Architektur oder eine sinnvoll integrierte UI; eine neue separate Frontend-App ist nicht erforderlich.

## 8. Benutzer, Datensicherheit und Migrationen

Erhalte bestehende Benutzer und Profile. Administrativer Bereich mit Rollen/Berechtigungen für Geschäftsführung/Admin und Mitarbeiter. Mitarbeiter sollen die Suche, Lagerorte und berechtigte Lagerbuchungen nutzen können; sensible Finanzdaten, Einstellungen, Importbestätigungen, Benutzerverwaltung, Backups, Exporte und Korrekturen rollenbezogen freigeben. Die genauen Rechte konfigurierbar bzw. über Django-Gruppen verwaltbar machen. Serverseitig in Views und Diensten erzwingen. Produktiver Betrieb erfordert Authentifizierung. Vermeide automatische Admin-Erstellung mit Standardpasswort und versteckte Login-Umgehung. ActivityLog nachvollziehbar halten, insbesondere für Bestandsänderungen und Importe.

- Vor jeder strukturellen Migration die bestehende Datenlage prüfen, Migrations- und Rückrollplan sowie Backup-Anleitung erstellen. Führe keine destruktiven Reset-Migrationen aus.
- Vorhandene Artikel, SKUs, Bilder, Kategorien, Lagerorttexte, Bestände, Bestellpositionen, Bewegungen und Benutzer erhalten. Bei nicht auflösbaren Altdaten einen nachvollziehbaren Migration-/Klärbericht erstellen. Bestandsjournal und bisheriger gespeicherter Bestand können voneinander abweichen; verändere historische Summen nicht ungeprüft. Ein Upgrade muss mit einer Kopie einer vorhandenen Datenbank getestet werden, sobald diese verfügbar ist; ansonsten mit repräsentativen Altmodell-Fixtures und Migrationstests.
- Backup und Restore vollständig und verständlich umsetzen, Datenbank, relevante Medien und konfigurierbare Regeln berücksichtigen. Keine Passwörter oder API-Schlüssel in Anwendungs-Exports. Wiederherstellung nur mit ausdrücklicher Auswahl und vorheriger Sicherung, niemals beim normalen Start.
- Eingaben und CSVs validieren, CSRF, Login, Rechte, sichere Passwörter, sichere Imports/Uploads und sensible Informationen berücksichtigen. CSV-Exporte gegen Formelinjektion absichern. Logrotation und nützliche Fehlerlogs ohne unnötige personenbezogene Daten.

## 9. Lokaler Start und Deployment auf Hostinger

Die bisherigen Server-Uploads und Installationen waren schwierig. Das Ergebnis muss in der Praxis zuverlässig auf einem Hostinger-VPS bereitstellbar und aktualisierbar sein. Lokal soll Windows unkompliziert funktionieren. Halte die Django-Anwendung als eine zusammenhängende Webanwendung gut wartbar, mit einer klaren Trennung lokaler und produktiver Einstellungen.

- Ermittele vorhandenes Docker-, Gunicorn-, Traefik/Reverse-Proxy- und Datenbank-Setup. Nutze die bestehende kompatible Struktur, wenn sie verlässlich ist. Bevorzugte reproduzierbare VPS-Variante ist Docker Compose mit Django/Gunicorn und PostgreSQL, persistenten Volumes und Healthchecks, integrierbar in die vorhandene Hostinger-Reverse-Proxy- bzw. Traefik-Infrastruktur. Wenn die Live-Installation eine andere DB nutzt, beschreibe den passenden sicheren Upgrade-/Migrationsweg. Keine Annahme der tatsächlichen Live-DB ohne Beleg und keine automatische Umstellung produktiver Datenbanken.
- Vollständige, getestete Beispiel-Konfiguration, .env.example mit Platzhaltern, klare Anweisungen zu persistenten Daten, Datenbankzugang, Hostnames, HTTPS/Reverse Proxy, Static/Media, collectstatic, Migrationen, allowed hosts, CSRF-Einstellungen, Secret Key, Produktionsmodus DEBUG=false und sichere Cookie-/Proxy-Einstellungen. Kein unnötiges öffentliches Freigeben der Datenbank.
- Einfache Start- und Update-Anleitung mit den tatsächlichen Befehlen. Erkläre Erstinstallation, Admin-Erstellung, Datenübernahme, regelmäßige Aktualisierung aus Git, Backups vor Migrationen, Logs und Rückfall auf die vorherige Version. Prozess- und Datenbankbereitschaft sinnvoll behandeln. Dienste sollen nach Neustarts wieder starten, Daten erhalten bleiben.
- Für lokale Windows-Entwicklung einen zuverlässigen Starter (start_local.bat oder gleichwertig) sowie bei Bedarf Bash-Skript bereitstellen. Verwende Projektpfade robust, eigene venv, python -m pip, klare Fehlermeldungen und stabile Datenbankpfade. Bei erneuten Starts dürfen Datenbank, Admin-Account oder bestehender Bestand nicht verschwinden. Vorhandene .venv nicht blind löschen. Abhängigkeiten kompatibel und reproduzierbar festlegen, vorhandenes Python/Django-Setup prüfen. Keine echten .env-Dateien, Datenbanken, Caches oder venv in Git committen.
- Führe in der verfügbaren Umgebung einen lokalen Start und soweit möglich Docker-/Produktions-Konfigurationsprüfung durch. Dokumentiere nachweislich getestete Befehle und was wegen fehlendem Windows/VPS nicht getestet werden konnte. Keine produktive Bereitstellung ohne separate Beauftragung.

## 10. Tests und Abschlusskriterien

Schreibe gezielte automatisierte Regressionstests und führe vorhandene plus neue Tests aus. Kritische Fälle sind insbesondere:
1. Mehrere 50er-, 100er- und 300er-Varianten buchen exakt die richtigen Einzelstücke vom selben Basismotiv ab. Mixe, mehrfache Komponenten, Artikel mit Basiseinheit Rolle und freie Suffix-Regeln stimmen.
2. Statuswechsel offen/bezahlt/abgeschlossen, Änderungen der Menge, Storno, Retoure, Lagerumbuchung, Inventur und konkurrierende Buchungen erhalten korrekte Bestände; vollständiger Rollback bei Fehlern.
3. Leere/ungültige SKU, fehlende Kategorie, Sonderposition, unbekannte Variante, negative Menge/Gutschrift, unlesbare Zahl und unbekannte Kosten sind nachvollziehbar und führen nicht zu willkürlichen Buchungen.
4. Easybill-CSV mit gegebener Kopfzeile, mehreren Positionen je Dokument, beiden SKU-Feldern und abweichenden Formatierungen; größere Datei mit ähnlich vielen Positionen wie der bekannte Export. Wiederholter Import, überlappender Export, echte identische Positionen, teilweise Exportdaten und ergänzende API-Daten führen nicht zu doppeltem Umsatz oder doppelten Bestandsabgängen.
5. Historischer Analyseimport lässt Anfangsbestand unverändert und speichert Bestellungen, Preise und Verkaufszahlen vollständig; bestandswirksamer Import bucht nur noch nicht berücksichtigte Mengen. Nachträgliche Klärung, Fehlerwiederholung und Rückgängigmachen sind konsistent.
6. Verkaufspreis pro Einzelstück, Gesamtnettoumsatz, Artikel- und Mixstatistik, Rohertrag, Lagerwert und Lagerreichweite stimmen mit definierten Testrechnungen überein. Fehlende Kosten, Zeitstempel und Kanäle bleiben als unbekannt erkennbar.
7. Migration einer repräsentativen alten Datenbank erhält Artikel, Benutzer, Standortinformationen, Bewegungen, Bestellungen und ursprüngliche Gesamtbestände. Neue DB kann vollständig migriert werden, Backup-/Wiederherstellungsweg funktioniert.
8. Rechtekontrolle für Mitarbeiter/Admin, Imports, Bestandskorrekturen und Exporte. Produktive Django-Konfigurationschecks. Performance und Bedienbarkeit für mehrere Tausend Artikel und viele Bestellpositionen.
9. UI im Browser visuell prüfen und wichtige Abläufe tatsächlich klicken: Artikel suchen/Lagerort finden, Variante bearbeiten, CSV-Vorschau, Klärfall, Importabschluss, Inventur, Lagerortwechsel, Bestelldetail, Dashboardfilter und Nachbestellliste. Prüfe responsive Darstellung, leere Zustände, Fehlermeldungen, Überläufe und Lesbarkeit. Liefere Screenshots der wichtigsten Ansichten mit anonymen Testdaten als Nachweis.

Erstelle oder aktualisiere:
- README mit verständlicher Installation und täglichem Arbeitsablauf, besonders Easybill-CSV Schritt für Schritt, historische vs. bestandswirksame Importe, SKU-Regeln, Anfangsbestand und Inventur.
- Dokumentation der Fehlerbefunde, Änderungen, Migrationsstrategie, Datenmodellentscheidungen, bekannten Grenzen, API-Verfügbarkeit und spätere Ausbaustufen.
- Beispiel-CSV bzw. anonymisierte Testdaten und optional einen klar getrennten Demo-Modus, der keine produktiven Daten verändert.
- Deployment-Anleitung für Hostinger und lokale Windows-Anleitung, Konfigurationsbeispiele, vollständige Abhängigkeiten.
- Aussagekräftigen Abschlussbericht mit den wirklich durchgeführten Tests und Ergebnissen, visuellen Nachweisen, offenen Zugangsdaten/Live-Prüfungen, gegebenenfalls noch benötigten echten Exportfeldern und den konkreten Schritten, die der Nutzer beim ersten Upgrade ausführen muss.

Sichere die Arbeit schrittweise in nachvollziehbaren Git-Commits auf einem Arbeitsbranch, sofern die Entwicklungsumgebung das unterstützt. Stelle einen reviewbaren Pull Request zur Verfügung oder, wenn die Git-Verbindung nicht funktioniert, einen vollständigen exportierbaren Patch bzw. eine ZIP als tatsächlich zugängliche Datei. Ändere master nicht direkt, führe keinen Force Push aus und überschreibe keine produktiven Daten. Vermeide eine einzige große ungesicherte Änderung. Keine echten Kundenexporte in Git.

Die Arbeit ist abgeschlossen, wenn die Kernabläufe P0 und P1 vollständig nutzbar sind, bestehende Daten erhalten bleiben, die relevanten automatisierten Tests bestehen und die lokale sowie VPS-Installation nachvollziehbar dokumentiert ist. Wenn eine fachliche Funktion wegen nicht verfügbarer externer Daten nicht verifiziert werden kann, liefere die testbare Implementierung mit konkretem Check für den späteren Live-Betrieb. Behaupte keine vollständige Live-Validierung ohne tatsächlichen Nachweis.
