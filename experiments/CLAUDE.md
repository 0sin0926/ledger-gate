# experiments/ — 최종 지표 실험

- `seeded_defects/`: 테스트는 통과하지만 Contract 를 어기는 결함 10개를 심은 `cart.py` 로 인스펙터 탐지율을 잰다.
  - `run.sh <출력폴더> [adapter] [model]`: 임시 저장소에 설치 → Contract(완료 조건 8 + 금지 1) → 커밋 → run-test → `ledger inspect` → `score.py`.
  - `defects.json`: 정답(결함 id, 코드 조각, 어긴 규칙, 채점 키워드). 줄 번호는 코드 조각으로 찾으므로 cart.py 를 고치면 함께 고친다.
  - `score.py`: 위치(±2줄)+키워드로 자동 채점. 근사치이므로 출력 대응표를 사람이 확인한다.
- 실제 인스펙터 호출은 비용이 든다(claude 1회 약 0.3~1달러). 채점 로직만 볼 때는 `LEDGER_FAKE_INSPECTOR_FILE` + `fake` 어댑터.
- cart.py 의 결함은 일부러 심은 것이다. 고치지 않는다.
