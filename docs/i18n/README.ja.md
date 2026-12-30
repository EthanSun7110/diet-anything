# diet-anything

使われていないコードを探して、リポジトリのコピー上で1つずつ削除し、そのたびにテストを実行します。テストが落ちた削除は元に戻します。

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · 日本語 · [한국어](README.ko.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [Deutsch](README.de.md)

![サンプルプロジェクトでの実行結果](../../assets/terminal-demo.svg)

Claude Code や Cursor で何日か作業すると、誰も import していないバックアップファイル、途中でやめた方針のヘルパー関数、消し忘れた import、使っていない npm パッケージが残りがちです。vulture や knip で候補は出せますが、`importlib` やプラグイン機構で動的に読み込まれているモジュールが混ざっていることがあるので、まとめて消すことはできません。このツールはそれを1つずつ試します。

上の例では、`stripe_hook.py` はどこからも名前で import されていませんが、`ledger.py` が `importlib.import_module` で読み込んでいます。削除するとテストが落ちるので、この1件だけ戻され、残りの10件はそのまま削除されます。

## インストール

Python 3.10 以上。依存パッケージはありません。

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
diet-anything demo   # 同梱のサンプルで動作を確認
```

## 使い方

```bash
diet-anything scan .                              # 候補を表示するだけ
diet-anything proof . --cmd "pytest -q"           # サンドボックスで削除とテストを繰り返す（作業ツリーは変更しない）
diet-anything proof . --cmd "pytest -q" --apply   # 結果を確認してから反映
```

## 注意

削除してよいかどうかは、テストの結果だけで判断しています。テストがなく、どこからも import されていないスクリプトは、消してもテストが落ちないので残す側に入りません。`--apply` の前に一覧を確認してください。テストが1件も実行されない場合（`Ran 0 tests` など）は何もせずに終了します。

詳しくは[英語の README](../../README.md) を参照してください。
