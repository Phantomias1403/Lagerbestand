# Update-Plan für den Lagerbetrieb

## Bereits nutzbar

- Physische Artikel, Standorte, Suche, Varianten, Stücklisten, Bewegungsjournal und Inventur einschließlich CSV und Schutz vor mehrfacher Korrektur.
- Rechnungsposten mit Vorschau, Prüfung, Analyse, Stichtag, Nachbuchung und eingeschränkter Rücknahme. Das Ausgangsbuch ist eine eigenständige Auswertung und optionale Ergänzung. Bestehende Belege lassen sich nach Bestätigung um fehlende Angaben ergänzen.
- Sammelposten mit kommagetrennten Belegnummern, Gruppenvergleich zum Ausgangsbuch, Kennzeichnung von Stornobezügen und Simulation mit den aktuell gepflegten Artikelregeln. Der Originalexport wurde in einer isolierten Datenbank geprüft.
- Abgleich der Sammelposten mit gespeicherten Easybill-Einzelpositionen über Belegnummer und Verkaufs-SKU. Paketanzahl und Nettosumme, fehlende Daten, Zusatzpositionen und mehrdeutige Zuordnungen sind pro Zeile prüfbar.
- Storno, Original und mögliche Ersatzrechnungen in einer gemeinsamen Ansicht mit dokumentierter Entscheidung, Verlauf und CSV-Export. Rückläufe werden separat in der Bestellung gebucht.
- Umsatz nach Datum und Kanal, Kostenabdeckung, Mindestbestand und Nachbestellung sowie Rechte, Anwendungs-ZIP, lokale Starter und Compose-Konfiguration.

## Vor der Freigabe prüfen

| Priorität | Was noch zu klären ist | Abnahmekriterium |
| --- | --- | --- |
| P0 | Einzelpositionen je Rechnung aus detailliertem Export oder API mit Sammelposten und realem Artikelstamm abgleichen | Für Paket, Mix, Rolle, Versand, Rabatt, Druck und Gutschrift sind SKU-Feld, Menge und Wertbasis belegt. Ein erneuter Import ändert weder Umsatz noch Bestand. |
| P0 | Stornos, Ersatzrechnungen, fehlende Titel und doppelte Marktplatzreferenzen fachlich prüfen | Tatsächliche Warenrückläufe und reine Finanzkorrekturen sind getrennt. Nur belegte Bewegungen werden gebucht. |
| P0 | Bestand und Lagerorte auf einer gesicherten Kopie der Betriebsdaten prüfen | Mengen je SKU, Altjournal, Lagerorte und Benutzer sind abgeglichen. Der Stichtag steht fest. |
| P1 | Easybill-API mit kleinem Lesefenster prüfen | Dokument- und Positions-IDs, Preisbasis, Zahlungsstatus, Stornokennzeichen und Seitenwechsel sind bestätigt. Erst danach regelmäßige Buchungen aktivieren. |
| P1 | Betriebsprobe auf der tatsächlichen Windows- und Hostinger-Umgebung durchführen | Start, HTTPS, Medien, Rechte, Sicherung und Wiederherstellung einschließlich nativer DB-Sicherung sind nachgewiesen. |

## Entwicklung nach der Prüfung

1. Abweichende SKU-Felder, Betragsdefinitionen oder Titelformate nur mit bestätigten Beispielen im Importprofil und in Regressionstests ergänzen. Ein Belegkopf allein kann die Positionsprüfung nicht ersetzen.
2. Direkte Importe für Amazon, eBay, Etsy, TikTok Shop, eigenen Shop oder LitCommerce nur bei einer nachgewiesenen Datenlücke in Easybill einplanen. Amazon bleibt ein getrennter Leseabgleich.
3. Einkauf, detaillierte Lieferantenverwaltung und Kommissionierung gehören in eine spätere Ausbaustufe. Versand bleibt bei Easybill. Eine Scannerfunktion ist nicht Teil dieses Auftrags.

[Anleitung](../README.md) · [Prüfbericht](PRUEFBERICHT.md) · [Datenübernahme](UPGRADE.md) · [Serverbetrieb](BETRIEB.md)
