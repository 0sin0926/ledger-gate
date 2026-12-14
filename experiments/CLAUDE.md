# experiments/ — 최종 지표 실험

## seeded_defects/ — 인스펙터 탐지율

테스트는 통과하지만 Contract 를 어기는 결함 10개를 심은 세트 두 개.

| 세트 | 내용 | 용도 |
|---|---|---|
| `cart/` | 장바구니 합계 (`cart.py`) | 튜닝용 — 프롬프트를 고칠 때 결과를 봤다 |
| `booking/` | 회의실 예약 (`booking.py`) | held-out — 프롬프트를 확정한 뒤에만 돌렸다 |

각 세트: 결함 코드, 통과하는 테스트, `contract.json`(목표·완료 조건·금지 조건·테스트 모듈), `defects.json`(정답: id, 코드 조각, 어긴 규칙, 채점 키워드).

- 실행: `sh experiments/seeded_defects/run.sh <cart|booking> <출력폴더> [adapter] [model]`
  임시 저장소에 설치 → Contract → 커밋 → run-test → `ledger inspect` 1회 → `score.py`.
  최종 지표는 세트마다 3회씩 돌렸다 (병렬 실행 가능, 저장소가 각자 따로 생긴다).
- 채점: `python3 experiments/seeded_defects/score.py <세트 폴더> <실험 저장소>`
  위치(±2줄) + 키워드. 느슨한 채점(결함마다 대응 지적이 있나)과 엄격한 채점(지적 하나 ↔ 결함 하나, 이분 매칭)을 함께 낸다.
  인스펙터의 줄 번호는 자주 어긋나므로, 대응표와 지적 원문을 사람이 다시 확인한다.
- 결과: `seeded_defects/results/` (tuning_run*, final_<세트>_<회차>). 요약은 `docs/metrics.md`.
- 비용: claude 어댑터(Sonnet 5.5) 1회 약 $0.11~0.12, 16~20초. 채점 로직만 볼 때는 `LEDGER_FAKE_INSPECTOR_FILE` + `--adapter fake`.
- 줄 번호는 `defects.json` 의 코드 조각으로 찾으므로 결함 코드를 고치면 함께 고친다. 결함은 일부러 심은 것이니 고치지 않는다.

## hook_overhead.py — hook 지연

`python3 experiments/hook_overhead.py [반복 수]`: 임시 저장소에서 SessionStart·UserPromptSubmit·Stop hook 을 N 번 실행해 프로세스 시작을 포함한 wall time 의 중앙값·최댓값과 brief 길이를 낸다.
