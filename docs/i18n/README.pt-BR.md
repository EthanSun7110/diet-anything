# diet-anything

Encontra código morto, apaga um pedaço de cada vez numa cópia do seu repositório e roda os testes depois de cada remoção. Se uma remoção quebra algum teste, ela é desfeita.

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · Português · [Deutsch](README.de.md)

![Execução no projeto de exemplo](../../assets/terminal-demo.svg)

Depois de alguns dias trabalhando com Claude Code ou Cursor, costumam sobrar arquivos de backup que ninguém importa, helpers de uma abordagem abandonada, imports esquecidos e pacotes npm que nunca foram usados. O vulture e o knip acham quase tudo, mas a lista às vezes inclui um módulo carregado via `importlib` ou registro de plugins, então não dá para apagar tudo de uma vez. Esta ferramenta testa um por um.

No print, `stripe_hook.py` não é importado pelo nome em lugar nenhum, mas o `ledger.py` carrega ele com `importlib.import_module`. Apagar faz um teste falhar, então só essa remoção é revertida e as outras 10 ficam.

## Instalação

Python 3.10+, sem dependências.

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
diet-anything demo   # para ver funcionando no projeto de exemplo
```

## Uso

```bash
diet-anything scan .                              # só lista os candidatos
diet-anything proof . --cmd "pytest -q"           # testa as remoções num sandbox, sem mexer no seu diretório
diet-anything proof . --cmd "pytest -q" --apply   # aplica as que passaram, depois de conferir a lista
```

## Atenção

Quem decide o que pode ser apagado são os seus testes. Um script sem testes que ninguém importa pode ser apagado sem nada falhar, então confira a lista antes do `--apply`. Se o comando não rodar nenhum teste (`Ran 0 tests`), a ferramenta para sem apagar nada.

Mais detalhes no [README em inglês](../../README.md).
