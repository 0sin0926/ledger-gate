"""읽기 전용 리포트 (F5 뷰어의 정적 버전).

`ledger report -o ledger-report.html` 은 추적 매트릭스·Contract·지적과 사람 결정·Gate 결과를
파일 하나짜리 HTML 로 만든다. 서버를 띄우지 않고 브라우저로 열어 본다.
지적에 대한 결정은 화면이 아니라 CLI(`ledger finding decide`)로 한다.
"""
from __future__ import annotations

import html
import time

from . import gate, gitutil, store

CSS = """
:root{--bg:#fff;--fg:#37352f;--muted:#787774;--line:#e9e9e7;--soft:#f7f6f3;--ok:#2f7d4f;--bad:#c4554d;--warn:#b3741e}
@media (prefers-color-scheme:dark){:root{--bg:#191919;--fg:#e6e6e4;--muted:#9b9a97;--line:#2f2f2f;--soft:#232323;--ok:#5fbf86;--bad:#e3807a;--warn:#e0a65c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Segoe UI",sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 48px}h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px}
.muted{color:var(--muted)}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:16px 0}
.card{background:var(--soft);border-radius:8px;padding:10px 12px}.card b{display:block;font-size:22px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600}code{font:12px ui-monospace,Menlo,monospace;background:var(--soft);padding:1px 4px;border-radius:4px}
.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}.warn{color:var(--warn);font-weight:600}
.wrap{overflow-x:auto}
"""


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""))


def build(title: str = "Ledger Gate report") -> str:
    from .cli import build_trace
    records = store.read_all()
    cs = store.contracts(records)
    fs = store.findings(records)
    base = gate.base_commit()
    commits = gitutil.commits_between(base, gitutil.head())
    traces = [build_trace(c) for c in commits]
    full = sum(not t["warnings"] for t in traces)
    g = gate.check()

    rows = []
    for t in reversed(traces):
        subject = gitutil.git("log", "-1", "--format=%s", t["commit"])
        e_cell = " ".join(f'<span class="{"ok" if e["result"] == "PASS" else "bad"}">{_e(e["id"])} {e["result"]}</span>'
                          for e in t["evidence"]) or '<span class="warn">없음</span>'
        rows.append(
            f"<tr><td><code>{t['commit'][:7]}</code></td><td>{_e(subject)}</td>"
            f"<td>{_e(', '.join(c['ref'] for c in t['contracts'])) or '<span class=bad>없음</span>'}</td>"
            f"<td>{_e(', '.join(d['id'] for d in t['decisions'])) or '<span class=warn>없음</span>'}</td>"
            f"<td>{e_cell}</td><td>{len(t['files'])}</td>"
            f"<td>{'<span class=ok>연결</span>' if not t['warnings'] else '<span class=warn>' + _e(' / '.join(t['warnings'])) + '</span>'}</td></tr>")

    c_rows = []
    for c in cs.values():
        dw = "<br>".join(_e(x) for x in c.get("done_when", []))
        c_rows.append(f"<tr><td><code>{_e(store.cref(c))}</code></td><td>{_e(c.get('goal'))}</td><td>{dw}</td>"
                      f"<td>{_e(', '.join(c.get('scope', [])))}</td><td>{_e(c['status'])}</td></tr>")

    f_rows = []
    for f in fs.values():
        st = {"open": '<span class="warn">결정 대기</span>', "accepted": '<span class="ok">받음</span>',
              "rejected": '<span class="muted">안 받음</span>'}[f["status"]]
        f_rows.append(f"<tr><td><code>{_e(f['id'])}</code></td><td>{_e(f.get('severity'))}</td><td>{_e(f.get('issue'))}"
                      f"<div class=muted>{_e(f.get('location'))}</div></td><td>{st}</td><td>{_e(f.get('decision_why'))}</td></tr>")

    inspections = [r for r in records if r["type"] == "R" and r.get("kind") == "inspect"]
    i_rows = [f"<tr><td><code>{_e(r['id'])}</code></td><td>{_e(r.get('adapter'))} / {_e(r.get('model'))}</td>"
              f"<td>{_e(r.get('round'))}</td><td>{_e(', '.join(r.get('contracts', [])))}</td><td>{_e(r.get('verdict'))}</td>"
              f"<td>{sum(1 for f in fs.values() if f.get('inspection') == r['id'])}</td></tr>" for r in inspections]

    gate_html = ("<p class=ok>통과 — " if g["ok"] else "<p class=bad>위반 — ") + _e(format(len(g["violations"]))) + "건</p>"
    if g["violations"]:
        gate_html += "<ul>" + "".join(f"<li>{_e(v['rule'])} {_e(v['target'])}: {_e(v['message'])}</li>" for v in g["violations"]) + "</ul>"

    n = len(traces)
    cards = [("설치 이후 커밋", n), ("C·D·E 모두 연결", f"{full}/{n}" + (f" ({full / n:.0%})" if n else "")),
             ("Contract", len(cs)), ("지적 (결정 대기)", f"{len(fs)} ({sum(f['status'] == 'open' for f in fs.values())})"),
             ("Gate G1~G4", "통과" if g["ok"] else f"위반 {len(g['violations'])}")]
    card_html = "".join(f"<div class=card><span class=muted>{_e(k)}</span><b>{_e(v)}</b></div>" for k, v in cards)

    def table(head, body):
        if not body:
            return "<p class=muted>(없음)</p>"
        return "<div class=wrap><table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join(body) + "</table></div>"

    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(title)}</title><style>{CSS}</style></head>
<body><main><h1>{_e(title)}</h1>
<div class=muted>생성 {time.strftime('%Y-%m-%d %H:%M')} · base <code>{_e((base or '')[:7])}</code> · HEAD <code>{_e((gitutil.head() or '')[:7])}</code></div>
<div class=cards>{card_html}</div>
<h2>추적 매트릭스 (커밋 → C → D → E)</h2>{table(['커밋', '메시지', 'Contract', 'Decision', 'Evidence', '파일', '상태'], rows)}
<h2>Contract</h2>{table(['C@v', '목표', '완료 조건', 'scope', '상태'], c_rows)}
<h2>인스펙션</h2>{table(['R', '어댑터 / 모델', '라운드', 'Contract', '판정', '지적'], i_rows)}
<h2>지적과 사람 결정</h2>{table(['F', '심각도', '지적', '결정', '이유'], f_rows)}
<h2>Gate</h2>{gate_html}
</main></body></html>"""
