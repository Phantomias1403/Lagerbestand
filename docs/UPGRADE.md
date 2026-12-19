# Befund und Upgradeplan

Ausgangspunkt ist master 67adf92. Die Kategorien sind Pflicht, der bisherige CSV-Fallback auf „Sticker“ oder eine beliebige Kategorie verfälscht Daten. Die Bestandslogik löscht das Journal beim Speichern und erstattet abgeschlossene Verkäufe. Suffixe und Mixe wirken dort nicht. Easybill erfindet Artikel und Datum, Amazon überschreibt Kernbestellungen, die Auswertung dividiert auch Eurobeträge durch 100. Die Debug-Aktionen können das gesamte Journal löschen. ZIP-Import ersetzt Bewegungen ohne Abgleich. Zwei Starter löschen virtuelle Umgebungen und wählen teils einen anderen DB-Pfad als manage.py. Test-Discovery kollidiert mit dem äußeren Python-Paket, ein Amazon-Mock zeigt ins falsche Modul, der Namensfallback liefert eine E-Mail. Die vorhandenen SQLite-Dateien haben verschiedene Migrationsstände (0001, 0002, 0004). Keine enthält einen repräsentativen Artikelbestand. Daraus lässt sich die Serverdatenbank nicht ableiten.

Reihenfolge der Arbeiten

1. Schema erweitern, Altwerte abgrenzen, Buchungen und Inventur zentralisieren.
2. Verkäufe und Artikel getrennt prüfen, API und CSV zusammenführen.
3. Rechte, Bedienung und Auswertungen auf dieselben Daten stellen.
4. Sicherung, Installation, Regressionstests und Browserprüfung.

## Erweiterung um das Rechnungsausgangsbuch

Bei einer Installation mit `core 0006` steht noch `0007_tiktok_channel` aus. Die Migration ergänzt die TikTok-Auswahl im Bestellmodell. Sie verändert keine Mengen oder historischen Zuordnungen. Nach dem Wechsel bereits geöffnete Importvorschauen aktualisieren. Für frühere Installationen gilt zusätzlich die Bestandsübernahme weiter unten.

Mit `core 0008_cancellation_reviews` kommt eine leere Tabelle für den Prüfverlauf pro Ausgangsbuch und Dokument hinzu. Nach der Sicherung auf einer Kopie `python lagerbestand_site/manage.py migrate` im Projektstamm ausführen. Bestehende Belege, Umsätze und Lagerbewegungen bleiben unverändert. Berechtigten Gruppen für das Dokumentieren zusätzlich `add_cancellationreview` zuweisen. Ein Rollback auf 0007 würde die Prüfhistorie entfernen. Vor einem Rückwechsel den Stand vollständig sichern.

## Vor jeder Migration

- Wartungsfenster vereinbaren. Webserver, Importjobs und sonstige Schreiber anhalten. Aktiven Commit, DB_ENGINE, Host, tatsächlichen Datenbanknamen bzw. absoluten SQLite-Pfad, Medienpfad und Konfiguration getrennt sichern. Keine der mitgelieferten Datenbanken als Live-Bestand voraussetzen.
- Mit restriktiven Dateirechten sichern. SQLite im Stillstand über `sqlite3 /pfad/db.sqlite3 ".backup '/sicher/alt.sqlite3'"`, PostgreSQL mit `pg_dump -Fc -f /sicher/alt.dump "$DB_NAME"`, MySQL mit `mysqldump --single-transaction "$DB_NAME" > /sicher/alt.sql`. Zugangsdaten über lokale Clientkonfiguration bereitstellen. Medien inklusive Profilbilder separat mit `tar -czf /sicher/media.tar.gz media` sichern. Sicherung verschlüsselt extern ablegen und in isolierter Kopie wiederherstellen.
- Zuerst auf dieser Kopie mit gleichem DB-Typ testen. Migrationen mit `python manage.py showmigrations` und `python manage.py migrate --plan` kontrollieren. Anzahl Benutzer, Artikel, Kategorien, Positionen, Bestellungen, Bewegungen sowie SKU, Standorte und Bestand je Artikel vor und nach Migration vergleichen. Bei fehlenden Kategorien oder abweichendem Schema stoppen und Stammdaten in der Kopie klären. Keine Reset- oder Fake-Migration.
- Der gespeicherte Bestand wird einmal als Anfangsbestand ausgewiesen. Nur bei genau einem eindeutigen Ort wird er dort eingebucht, sonst unter „Ungeklärt“. Alte Bewegungen bleiben als Altjournal lesbar. Altaufträge haben keine sichere Positionszuordnung zum Journal und bleiben für automatische Nachbuchungen gesperrt. Abweichungen prüfen, zählen, anschließend mit dokumentierter Differenz korrigieren.
- Nach Freigabe mit frischer Sicherung im Wartungsfenster wiederholen. Keine parallelen alten und neuen Prozesse. Bei Fehlern neue Prozesse stoppen, bisherige Version und Konfiguration mit vollständiger Sicherung in separater DB und separatem Medienverzeichnis starten. Nachträgliche Buchungen vor Rückwechsel abgleichen. Schema allein zurückzudrehen würde neue Historie verlieren.
