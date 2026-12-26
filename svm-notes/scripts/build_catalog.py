"""Public research/bounty cross-index; never executes submissions or changes status."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPOS = {'crust', 'crust-svm', 'percolator-crust', 'pqai', 'crypto-notes', 'cuda-crust'}


def link(value):
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r'https://github\.com/Solizardking/([\w.-]+)/(?:issues|pull)/[0-9]+(?:#issuecomment-[0-9]+)?', value, re.I)
    return value if m and m[1].lower() in REPOS else None


def load(path):
    return json.loads((ROOT / path).read_bytes())


def build():
    ledger = load('bounties/ledger.json')
    refs = load('contributors/public-references.json')['bounty_receipts']
    sources = load('svm-notes/registry/research-records.json')
    if sources['schema'] != 'crust/ecosystem-research-sources/v1':
        raise ValueError('invalid research sources')
    slots = []
    ids = {s['slot_id'] for s in ledger['slots']}
    records = []
    seen = set()
    for row in sources['records']:
        repo, number = row['repository'], row['pr']
        url = link(f'https://github.com/{repo}/pull/{number}')
        if not url or url in seen or not re.fullmatch(r'[0-9a-f]{40}', row['revision']):
            raise ValueError('invalid or duplicate research reference')
        if row['record_status'] not in ('merged_reference', 'submitted') or (row['slot_id'] and row['slot_id'] not in ids):
            raise ValueError('unknown record status or slot')
        seen.add(url)
        records.append({**row, 'url': url})
    for s in ledger['slots']:
        issue = link(s.get('issue_url') or f"https://github.com/{s.get('issue_repo',ledger['repo'])}/issues/{s['issue']}")
        if not issue:
            raise ValueError('invalid issue link')
        candidates = [refs.get(s['slot_id']), *(s.get(k) for k in ('pr_url','submission_url','report_comment_url','acceptance_comment_url','activation_comment_url'))]
        candidates += [r['url'] for r in records if r['slot_id'] == s['slot_id']]
        references = list(dict.fromkeys(x for x in map(link,candidates) if x))
        slots.append({'slot_id':s['slot_id'],'title':s['title'],'status':s['status'],'stage':s['stage'],
                      'contributor':s.get('contributor'), 'issue_url':issue, 'reward_sol':s['reward_sol'],
                      'references':references})
    return {'schema':'crust/ecosystem-research-catalog/v1','snapshot':ledger['updated_at'],
            'slots':sorted(slots,key=lambda x:x['slot_id']), 'research':sorted(records,key=lambda x:(x['track'],x['repository'],x['pr'])),
            'limits':['Bounty status is the ledger snapshot, not a payment or proof verdict.',
                      'PR revision identifies the referenced submission; not independent verification.',
                      'No code execution, signing, or payout action is performed.']}


def encoded():
    return json.dumps(build(),ensure_ascii=False,sort_keys=True,indent=2)+'\n'


if __name__ == '__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');a=p.parse_args()
    out=ROOT/'site/research-catalog.json'
    if a.check:
        if out.read_text(encoding='utf-8') != encoded():raise SystemExit('Research catalog stale')
    else:out.write_text(encoded(),encoding='utf-8',newline='\n')
