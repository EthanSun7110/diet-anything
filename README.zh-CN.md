# diet-anything

自动检测并找出项目里没用的代码

[English](README.md) · 简体中文 · [繁體中文](docs/i18n/README.zh-TW.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md) · [Español](docs/i18n/README.es.md) · [Português](docs/i18n/README.pt-BR.md) · [Deutsch](docs/i18n/README.de.md)

![diet-anything 在示例项目上的运行结果](assets/terminal-demo.svg)

用 Claude Code、Cursor 连着改几天需求，仓库里总会多出一堆垃圾。vulture、knip 能把这些大部分列出来，但列表里经常混着靠 `importlib` 或插件机制动态加载的模块，没法全删。

这个工具做的就是这件事。

上图里的 `stripe_hook.py` 没有被任何文件按名字 import，看上去是死代码。但 `ledger.py` 是用 `importlib.import_module` 加载它的，删掉后测试失败，所以这一处被恢复了，其余 10 处保留。

## 安装

Python 3.10 及以上，没有第三方依赖。

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
```

想先看看效果，可以跑内置的示例项目：

```bash
diet-anything demo
```

## 用法

只列出候选，不改文件：

```bash
diet-anything scan .
```

在沙箱里逐个尝试删除并跑测试，工作区不会被改动：

```bash
diet-anything proof . --cmd "pytest -q"
```

看过保留列表没问题，再真正应用：

```bash
diet-anything proof . --cmd "pytest -q" --apply
```

`--pr-md` 输出一张能直接贴进 PR 的前后对比表，`--svg` 把输出存成上面那样的图，`--max-cuts N` 限制最多尝试几处。

## 原理

1. Python 文件用 `ast` 和 `tokenize` 解析；JS/TS/Go/Rust 和 package.json 用正则做一遍粗一些的检查。
2. 仓库会被检出到一个 detached 的 `git worktree` 里；如果有未提交的改动，或者不是 git 仓库，就复制到临时目录。`node_modules`、`.venv` 以链接方式带过去，`.env` 文件会复制过去。
3. 先跑一次测试命令，没通过就什么都不做。
4. 对每个候选：删掉，跑测试，通过就保留，失败就恢复。
5. 加了 `--apply` 时，只把保留下来的删除应用到你的文件上。

会自动删的：

* 没有被任何文件 import 或提到的文件
* 没有任何引用的 Python 顶层函数和类
* 没用到的单个 Python import
* package.json 的 `dependencies` 里，在源码、`scripts` 和根目录配置文件中都找不到的包

只报告、不自动删的：重复的代码块、只转发一次调用的函数、特别大的文件、大半是注释的文件、残留的 `print` / `console.log`。这些可以自己改，或者交给下面的 agent skill。

默认跳过的：带装饰器的函数和类（`@app.get`、`@pytest.fixture`、`@celery.task` 等）、`__all__` 里的名字、`BaseModel` / `Enum` / `Protocol` / `TestCase` 的子类、migrations 目录、Next.js 路由文件（`page.tsx`、`layout.tsx`、`route.ts`）、`*.config.*`，以及 `typescript`、`tailwindcss`、`postcss`、`@types/*` 这类一般不会被直接 import 的包。

## 用 `--apply` 之前

能不能删，完全由你的测试决定。一个没写测试、也没被任何地方 import 的脚本，删了也不会有测试失败，它会出现在保留列表里。所以请先看一遍列表。

如果测试命令一个用例都没跑（`Ran 0 tests`、`collected 0 items`），或者是 `true` 这种空命令，工具会直接停下，不删任何东西。

如果你维护的是对外发布的库，用户可能会直接 import 你的内部模块，这部分工具看不到。这种情况建议只用 `scan`，自己判断。

每个候选都要跑一次测试命令，最好指向跑得快的那部分（比如 `pytest tests/unit -x -q`），或者用 `--max-cuts` 限制数量。

## Agent skill

有些清理要改代码，不是直接删。仓库里带了一份 `SKILL.md`，让 Claude Code、Codex、Cursor、Antigravity 按同样的方式干活：改一处，跑测试，挂了就撤回。

```bash
diet-anything install-skill . --agent all
```

## License

MIT
