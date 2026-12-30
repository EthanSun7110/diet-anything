# diet-anything

쓰이지 않는 코드를 찾아서 저장소 복사본에서 하나씩 지우고, 지울 때마다 테스트를 돌립니다. 테스트가 깨진 삭제는 되돌립니다.

[English](../../README.md) · [简体中文](../../README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · 한국어 · [Español](README.es.md) · [Português](README.pt-BR.md) · [Deutsch](README.de.md)

![예제 프로젝트 실행 결과](../../assets/terminal-demo.svg)

Claude Code나 Cursor로 며칠 작업하다 보면 아무도 import하지 않는 백업 파일, 중간에 버린 방식의 헬퍼 함수, 지우지 않은 import, 쓰지 않는 npm 패키지가 남습니다. vulture나 knip으로 후보는 찾을 수 있지만, `importlib`이나 플러그인으로 동적 로딩되는 모듈이 섞여 있을 수 있어서 한 번에 다 지울 수는 없습니다. 이 도구는 그걸 하나씩 시도합니다.

위 예시에서 `stripe_hook.py`는 이름으로 import하는 곳이 없지만 `ledger.py`가 `importlib.import_module`로 불러옵니다. 지우면 테스트가 실패하므로 이 항목만 복구되고 나머지 10개는 삭제된 상태로 남습니다.

## 설치

Python 3.10 이상, 외부 의존성 없음.

```bash
pip install git+https://github.com/EthanSun7110/diet-anything.git
diet-anything demo   # 내장 예제로 먼저 확인
```

## 사용법

```bash
diet-anything scan .                              # 후보만 출력
diet-anything proof . --cmd "pytest -q"           # 샌드박스에서 삭제와 테스트 반복 (작업 트리는 그대로)
diet-anything proof . --cmd "pytest -q" --apply   # 목록을 확인한 뒤 실제로 적용
```

## 주의

지워도 되는지는 테스트 결과로만 판단합니다. 테스트도 없고 아무 데서도 import하지 않는 스크립트는 지워도 테스트가 깨지지 않으니, `--apply` 전에 목록을 꼭 확인하세요. 실행된 테스트가 0개이면(`Ran 0 tests` 등) 아무것도 하지 않고 멈춥니다.

자세한 내용은 [영어 README](../../README.md)를 참고하세요.
