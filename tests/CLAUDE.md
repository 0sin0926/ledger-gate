# tests/ — 첫 마일스톤 판정

- `m1_scenario.sh [작업폴더]`: 임시 git 저장소에서 hook 설치 → C 2개 → (픽스처 답변 → Stop hook → 커밋 → run-test) ×10 → 음성 케이스(가짜 PASS, 실패 테스트, 블록 누락 2회) → `evidence/` 저장.
- `check_m1.py <작업폴더>`: 기준 M1-1~M1-4, NA 를 PASS/FAIL 로 판정, `evidence/check_result.txt` 기록.
- `fixtures/*.jsonl`: Claude Code transcript 형식을 흉내 낸 가짜 답변. `__N__` 을 sed 로 치환.

주의: 시나리오는 스냅샷 순서(01~04)와 커밋 수 10 에 의존한다. 시나리오를 바꾸면 check_m1.py 도 함께 고친다.
