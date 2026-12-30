"""فحص صلة الإجابات بالسؤال قبل أي تحديث.
يشغّل الصفحة محلياً ويمرّ على كل الأسئلة المقترحة في المساعد وأسئلة مرجعية،
ويفشل إذا ظهرت مادة أو مرجع من جهة غير المذكورة في السؤال، أو مرجع ممنوع، أو نقص مرجع أساسي.
التشغيل: python3 tests/relevance_check.py  (يتطلب playwright وGoogle Chrome)"""
import asyncio, json, re, sys, os, subprocess, time, socket
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8799
CHROME = os.environ.get('CHROME', '/usr/bin/google-chrome')

CASES = [
 {"q": "وش التزامات إدارة الالتزام تجاه مجلس الإدارة حسب لائحة حوكمة شركات التأمين؟",
  "must": ["art:gov:ف15", "art:gov:ف123-124", "art:ir:م34"], "forbid": ["doc:rdsc950fdb", "doc:outs"]},
 {"q": "التزامات إدارة الامتثال تجاه مجلس الإدارة",
  "must": ["art:gov:ف123-124", "art:ir:م34"], "forbid": ["doc:rdsc950fdb", "doc:outs"]},
 {"q": "التزامات ادارة الالتزام او ادارة الامتثال حيال مجلس الادارة حسب هيئة التامين و الحوكمة وسوق المال",
  "must": ["art:gov:ف123-124", "art:ir:م34", "art:cmacgr:م52"], "forbid": ["doc:rdsc950fdb", "doc:outs"]},
 {"q": "مهام إدارة الالتزام", "must": ["art:gov:ف123-124"], "forbid": ["doc:rdsc950fdb", "doc:outs"]},
 {"q": "مدد تسوية مطالبات المركبات؟", "must": ["art:motorinst:م4-2"], "forbid": []},
 {"q": "متطلبات لجنة المراجعة حسب لائحة حوكمة الشركات", "must": ["art:cmacgr:م52"], "forbid": []},
 {"q": "دور لجنة المراجعة في ضمان الالتزام حسب لائحة حوكمة الشركات (هيئة السوق المالية)", "must": ["art:cmacgr:م52"], "forbid": []},
 {"q": "شروط إسناد المهام (Outsourcing) لشركات التأمين", "must": ["doc:outs"], "forbid": []},
 {"q": "وش متطلبات تعيين مدير الالتزام وعدم الممانعة؟", "must": ["doc:rds241c25"], "forbid": ["art:ir:م34", "art:gov:ف123-124"]},
 {"q": "متى يلزم إشعار السوق عند تملك 5% من أسهم شركة مدرجة حسب قواعد طرح الأوراق المالية والالتزامات المستمرة؟", "must": ["doc:cmaosco"], "forbid": []},
 {"q": "متطلبات لائحة سلوكيات السوق في التعامل مع شكاوى العملاء", "must": [], "forbid": ["doc:cmaosco"]},
 {"q": "مدد تسوية مطالبات المركبات؟", "must": [], "forbid": ["doc:cmaosco"]},
]

def starters():
    s = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    m = re.search(r'const STARTERS=\{(.*?)\n\};', s, re.S)
    qs = re.findall(r"'([^']+)'", m.group(1)) if m else []
    return [q for q in qs if len(q) > 12]

def key(x):
    return {'a': f"art:{x.get('d')}:{x.get('r')}", 'd': f"doc:{x.get('d')}", 'c': f"circ:{x.get('n')}", 'p': f"txt:{x.get('t')}"}[x['k']]

async def main():
    srv = subprocess.Popen([sys.executable, '-m', 'http.server', str(PORT)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try: socket.create_connection(('127.0.0.1', PORT), 0.2).close(); break
        except OSError: time.sleep(0.1)
    fails, report = [], []
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
            pg = await b.new_page()
            errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(f'http://127.0.0.1:{PORT}/index.html?t={time.time()}'); await pg.wait_for_timeout(1500)
            await pg.evaluate("loadTxt()"); await pg.wait_for_timeout(2500)
            allc = CASES + [{"q": q, "must": [], "forbid": []} for q in starters() if q not in [c['q'] for c in CASES]]
            for c in allc:
                r = await pg.evaluate("q=>{const o=buildLocal(q);return {d:o.dbg,c:o.content}}", c['q'])
                d = r['d']; A = [key(x) for x in d['a']]; Rf = [key(x) for x in d['r']]
                fam_ok = set(x['f'] for x in d['a'] + d['r'] if x.get('f'))
                prob = []
                if d['nd']:
                    nf = set(d.get('nf') or ['cma' if i in ('cmacgr', 'cmaosco') else 'ia' for i in d['nd']])
                    bad = [key(x) for x in d['a'] + d['r'] if x.get('f') and x['f'] not in nf]
                    if bad: prob.append('جهة غير المذكورة: ' + ', '.join(bad))
                for f in c['forbid']:
                    if f in A or f in Rf: prob.append('مرجع ممنوع: ' + f)
                for m in c['must']:
                    if m not in A: prob.append('ناقص مرجع أساسي: ' + m)
                none = 'ما لقيت نصاً' in r['c']
                report.append((c['q'], none, A, Rf, prob))
                if prob: fails.append((c['q'], prob))
            if errs: fails.append(('JS', errs))
            await b.close()
    finally:
        srv.terminate()
    for q, none, A, Rf, prob in report:
        print(('✗ ' if prob else '✓ ') + q[:70] + ('  [بدون إجابة]' if none else ''))
        print('    إجابة:', ' | '.join(A)[:400]); print('    مراجع:', ' | '.join(Rf)[:300])
        for x in prob: print('    !!', x)
    print(f"\n{len(report)} سؤال، {len(fails)} فيها مشكلة، {sum(1 for r in report if r[1])} بدون إجابة")
    sys.exit(1 if fails else 0)

asyncio.run(main())
