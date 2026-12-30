# diet-anything

找出專案裡沒用到的程式碼，在一份副本裡一處一處地刪，每刪一處就跑一次測試。哪一處刪掉後測試失敗，就把那一處放回去。

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · 繁體中文 · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · [Deutsch](README.de.md)

![diet-anything 在範例專案上的執行結果](../../assets/terminal-demo.svg)

用 Claude Code、Cursor 連續改幾天需求後，repo 裡常會多出沒人 import 的備份檔、已放棄方案留下的 helper、重構後忘了刪的 import，以及 package.json 裡從沒用到的套件。vulture、knip 可以列出大部分，但清單裡常混著透過 `importlib` 或 plugin 機制動態載入的模組，沒辦法全部照刪。這個工具會幫你一個一個試。

上圖的 `stripe_hook.py` 沒被任何檔案直接 import，但 `ledger.py` 會用 `importlib.import_module` 載入它，刪掉後測試失敗，所以這一處被還原，其餘 10 處保留。

## 安裝

Python 3.10 以上，沒有第三方相依套件。

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
diet-anything demo   # 先在內建範例上看看效果
```

## 用法

```bash
diet-anything scan .                              # 只列出候選，不改檔案
diet-anything proof . --cmd "pytest -q"           # 在沙箱裡逐一刪除並跑測試，工作目錄不會被改動
diet-anything proof . --cmd "pytest -q" --apply   # 確認清單後再真正套用
```

## 注意

能不能刪完全由你的測試決定。沒寫測試、也沒被任何地方 import 的腳本，刪了也不會失敗，所以 `--apply` 前請先看過保留清單。如果測試命令一個測試都沒跑（`Ran 0 tests`），工具會直接停止。

完整說明請見[英文 README](../../README.md)。
