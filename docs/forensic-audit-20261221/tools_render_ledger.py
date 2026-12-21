import json,re,sys
d=sys.argv[1]
f=json.load(open(d+'/findings.json')); v=json.load(open(d+'/verification.json'))['checks']
rows=["| ID | Sev | Status | Title |","|---|---|---|---|"]+[f"| {x['id']} | {x['severity']} | {x['status']} | {x['title']} |" for x in f]
vrows=["| ID | Claim | Result |","|---|---|---|"]+[f"| {x['id']} | {x['claim']} | {x['result']} |" for x in v]
s=open(d+'/AUDIT_LEDGER.md').read()
s=re.sub(r"## Findings \(summary.*?\n## ", "## Findings (summary; full records in findings.json — table generated)\n\n"+"\n".join(rows)+"\n\n## Verification of prior claims and test runs (generated from verification.json)\n\n"+"\n".join(vrows)+"\n\n## ", s, flags=re.S)
s=re.sub(r"## Verification of prior claims and test runs \(generated.*?\n## Verification", "## Verification", s, flags=re.S)
open(d+'/AUDIT_LEDGER.md','w').write(s)
