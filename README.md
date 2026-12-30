# diet-anything

Finds dead code, deletes it one piece at a time in a scratch copy of your repo, and runs your tests after each deletion. Anything that breaks a test gets put back.

English · [简体中文](README.zh-CN.md) · [繁體中文](docs/i18n/README.zh-TW.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md) · [Español](docs/i18n/README.es.md) · [Português](docs/i18n/README.pt-BR.md) · [Deutsch](docs/i18n/README.de.md)

![diet-anything running on the sample project](assets/terminal-demo.svg)

After a few long sessions with Claude Code or Cursor, I kept finding the same leftovers: a `pricing_v1_backup.py` nobody imports, helpers from an approach we dropped two days earlier, imports left behind by a refactor, npm packages that never got used.

vulture and knip will list most of that. The problem is that the list usually includes a module or two that's loaded through `importlib` or a plugin registry, so you can't delete the whole thing. You end up deleting one item, running the tests, deleting the next one, and so on.

This tool runs that loop for you.

In the screenshot, `stripe_hook.py` looks dead because nothing imports it by name. `ledger.py` loads it with `importlib.import_module`, so deleting it fails a test and that one deletion is rolled back. The other 10 are kept.

## Install

Python 3.10+. No dependencies.

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
```

To watch it run on a small sample project first:

```bash
diet-anything demo
```

## Usage

List candidates without changing anything:

```bash
diet-anything scan .
```

Try the deletions in a sandbox, running your tests after each one. Your working tree is not modified:

```bash
diet-anything proof . --cmd "pytest -q"
```

If the list of kept deletions looks right, apply them:

```bash
diet-anything proof . --cmd "pytest -q" --apply
```

`--pr-md` prints a before/after table for a PR description. `--svg` saves the output as an image like the one above. `--max-cuts N` limits how many deletions it tries.

## How it works

1. Python files are parsed with `ast` and `tokenize`. JS/TS/Go/Rust and `package.json` get a rougher regex-based pass.
2. The repo is checked out into a detached `git worktree`, or copied to a temp directory if it has uncommitted changes or isn't a git repo. `node_modules` and `.venv` are linked in, `.env` files are copied.
3. Your test command runs once first. If it fails, nothing happens.
4. For each candidate: delete, run tests, keep if they pass, restore if they don't.
5. With `--apply`, only the kept deletions are made to your real files.

Deleted automatically:

- files that nothing imports or mentions
- top-level Python functions and classes with no references
- unused single-name Python imports
- `dependencies` in `package.json` that don't appear in source, `scripts`, or root config files

Reported but left to you (or the agent skill below): duplicated blocks, functions that only forward to another call, very large files, files that are mostly comments, leftover `print` / `console.log` calls.

Skipped on purpose: anything with a decorator (`@app.get`, `@pytest.fixture`, `@celery.task`, ...), names in `__all__`, subclasses of `BaseModel` / `Enum` / `Protocol` / `TestCase`, migrations, Next.js route files (`page.tsx`, `layout.tsx`, `route.ts`), `*.config.*`, and packages such as `typescript`, `tailwindcss`, `postcss` and `@types/*` that are normally used without an import.

## Before you use `--apply`

Your tests are the only thing deciding what's safe. A script with no tests that nothing imports can be deleted without failing anything, so it will show up as kept. Read the list.

If the test command runs zero tests (`Ran 0 tests`, `collected 0 items`) or is something like `true`, it stops before deleting anything.

If you publish a library and people import your internal modules directly, diet-anything can't see their code. Use `scan` and decide yourself.

The test command runs once per candidate, so point it at something fast (`pytest tests/unit -x -q`) or use `--max-cuts`.

## Agent skill

Some cleanups need an edit rather than a deletion. There's a `SKILL.md` that tells Claude Code, Codex, Cursor or Antigravity to work the same way: one change, run the tests, revert if they fail.

```bash
diet-anything install-skill . --agent all
```

## License

MIT
