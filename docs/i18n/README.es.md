# diet-anything

Busca código muerto, lo borra de a una pieza en una copia de tu repo y corre los tests después de cada borrado. Si un borrado rompe un test, se deshace.

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · Español · [Português](README.pt-BR.md) · [Deutsch](README.de.md)

![Ejecución sobre el proyecto de ejemplo](../../assets/terminal-demo.svg)

Después de unos días trabajando con Claude Code o Cursor suelen quedar archivos de respaldo que nadie importa, helpers de un enfoque descartado, imports olvidados y paquetes de npm que nunca se usaron. vulture y knip encuentran la mayoría, pero a veces la lista incluye algún módulo que se carga con `importlib` o desde un registro de plugins, así que no se puede borrar todo de una vez. Esta herramienta prueba uno por uno.

En la captura, `stripe_hook.py` no se importa por nombre en ningún lado, pero `ledger.py` lo carga con `importlib.import_module`. Al borrarlo falla un test, así que solo ese borrado se revierte y los otros 10 se mantienen.

## Instalación

Python 3.10+, sin dependencias.

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
diet-anything demo   # para verlo con el proyecto de ejemplo
```

## Uso

```bash
diet-anything scan .                              # solo lista candidatos
diet-anything proof . --cmd "pytest -q"           # prueba los borrados en un sandbox, sin tocar tu árbol de trabajo
diet-anything proof . --cmd "pytest -q" --apply   # aplica los que pasaron, después de revisar la lista
```

## Ojo

Lo único que decide si algo se puede borrar son tus tests. Un script sin tests que nadie importa se puede borrar sin que falle nada, así que revisa la lista antes de usar `--apply`. Si el comando no ejecuta ningún test (`Ran 0 tests`), se detiene sin borrar nada.

Más detalles en el [README en inglés](../../README.md).
