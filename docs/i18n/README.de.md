# diet-anything

Sucht toten Code, löscht ihn Stück für Stück in einer Kopie deines Repos und führt nach jeder Löschung die Tests aus. Was einen Test kaputt macht, wird zurückgesetzt.

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · Deutsch

![Lauf auf dem Beispielprojekt](../../assets/terminal-demo.svg)

Nach ein paar Tagen mit Claude Code oder Cursor bleiben oft Backup-Dateien liegen, die niemand importiert, Hilfsfunktionen aus einem verworfenen Ansatz, vergessene Imports und npm-Pakete, die nie benutzt wurden. vulture und knip finden das meiste davon, aber in der Liste steckt manchmal ein Modul, das per `importlib` oder über eine Plugin-Registry geladen wird. Alles auf einmal löschen geht also nicht. Dieses Tool probiert es einzeln aus.

Im Screenshot wird `stripe_hook.py` nirgends namentlich importiert, `ledger.py` lädt es aber mit `importlib.import_module`. Das Löschen lässt einen Test fehlschlagen, also wird nur diese Löschung zurückgenommen, die anderen 10 bleiben.

## Installation

Python 3.10+, keine Abhängigkeiten.

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
diet-anything demo   # erst mal am Beispielprojekt ansehen
```

## Benutzung

```bash
diet-anything scan .                              # nur Kandidaten auflisten
diet-anything proof . --cmd "pytest -q"           # Löschungen in einer Sandbox testen, dein Arbeitsverzeichnis bleibt unverändert
diet-anything proof . --cmd "pytest -q" --apply   # nach Durchsicht der Liste übernehmen
```

## Achtung

Ob etwas gelöscht werden darf, entscheiden allein deine Tests. Ein Skript ohne Tests, das nirgends importiert wird, lässt sich löschen, ohne dass etwas fehlschlägt. Schau dir die Liste also vor `--apply` an. Läuft kein einziger Test (`Ran 0 tests`), bricht das Tool ab, ohne etwas zu löschen.

Mehr Details im [englischen README](../../README.md).
