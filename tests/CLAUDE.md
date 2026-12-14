# tests/ — 기능 테스트와 첫 마일스톤 판정

- `test_ledger.py`: W3~W6 기능 테스트(설치, brief, 인스펙터 fake 어댑터·라운드 상한·worktree 격리, Gate G1~G4·pre-push, 리포트·통계). 임시 git 저장소에서 `bin/ledger` 를 실제로 실행.
- `run_all.sh`: unittest + M1 시나리오 판정. E 를 남길 때 쓰는 표준 명령.

- `m1_scenario.sh <출력폴더>`: `<출력폴더>/repo` 에서 hook 설치 → C 2개 → 10단계(턴 시작 prompt hook → 편집 → 홀수 커밋 전 테스트 → 커밋 → 짝수 커밋 후 테스트 → Stop; 3단계는 Stop 이 커밋 앞, 7단계 형식 오류, 5b 결정만 한 턴, 9단계 전 C-02 개정, 10단계 빈 블록 반송) → 음성 케이스(가짜 PASS, 실패 테스트, 블록 누락 2회, 재설치, 위조 trailer) → `<출력폴더>/evidence` 저장.
- `check_m1.py <출력폴더>`: 기준 M1-1~M1-4, NA 를 PASS/FAIL 로 판정, `evidence/check_result.txt` 기록.
- `fixtures/*.jsonl`: Claude Code transcript 형식을 흉내 낸 가짜 답변. `__N__` 을 sed 로 치환.

주의: 판정은 스냅샷 이름(02, 03a, 03b), hook 출력 파일 이름, 커밋 수 10 과 단계별 배정에 의존한다. 시나리오를 바꾸면 check_m1.py 도 함께 고친다.
