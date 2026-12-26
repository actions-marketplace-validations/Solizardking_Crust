"""Conservative bootstrap translator: explicitly selected trusted Rust module.

Only top-level, unqualified pub fn scalar u64/bool bodies that parse and
type-check unchanged under Crust's core syntax are emitted. This is not a Rust
parser or rustc activity inventory. No generic, macro, unsafe, trait, or cfg
lowering; Rust checked-overflow profile is required for any runtime comparisons.
"""
import argparse, hashlib, json, re
from pathlib import Path
from compiler.interp import load_module

TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[^\s]', re.S)
HEADER = re.compile(r'pub\s+fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)\s*->\s*(u64|bool)\s*\{')
PARAM = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\s*:\s*(u64|bool)')

def candidates(source):
    # Match braces without counting braces in comments/strings; refuse malformed input.
    matches = [m for m in TOKEN.finditer(source) if not m.group().startswith(('//','/*'))]
    depth = 0; i = 0
    while i < len(matches):
        t = matches[i]; v = t.group()
        if depth == 0 and v == 'pub' and i+2<len(matches) and matches[i+1].group()=='fn':
            start=t.start(); name=matches[i+2].group(); j=i+3; nested=0
            while j<len(matches):
                vj=matches[j].group()
                if vj=='{':nested=1;break
                if vj==';':break
                j+=1
            if nested:
                while nested and j+1<len(matches):
                    j+=1; w=matches[j].group(); nested+=(w=='{')-(w=='}')
                if nested: raise ValueError('unbalanced function')
                yield name,source[start:matches[j].end()],source.count('\n',0,start)+1
                i=j+1;continue
        depth+=(v=='{')-(v=='}')
        if depth<0:raise ValueError('unbalanced braces')
        i+=1
    if depth:raise ValueError('unbalanced module')

def translate(source):
    records=[]; emitted=[]
    for name,body,line in candidates(source):
        # Do not require or infer cfg activity: this reports selected syntactic candidates.
        header=HEADER.match(body)
        entry={'name':name,'line':line,'body_sha256':hashlib.sha256(body.encode()).hexdigest()}
        if not header or any(not PARAM.fullmatch(p.strip()) for p in header[2].split(',') if p.strip()):
            entry.update(status='blocked',reason='unsupported scalar signature')
        else:
            draft=re.sub(r'^pub\s+','',body,1)
            # Only same-syntax safe core declarations. Rust-specific builtins/calls
            # are refused by Crust's parser or typechecker; reject reserved Crust
            # builtins because their Rust meaning is not established.
            try:
                if re.search(r'\b(?:trap|assert|muldiv|ceildiv|U64_MAX)\b', draft):
                    raise ValueError('Crust-only builtin or name requires a typed mapping')
                load_module(draft)
                entry.update(status='generated_core_checked',target_sha256=hashlib.sha256(draft.encode()).hexdigest())
                emitted.append(draft)
            except Exception as e:
                entry.update(status='blocked',reason=str(e))
        records.append(entry)
    return '\n\n'.join(emitted)+'\n',records

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    source=a.source.read_text();target,records=translate(source)
    a.output.mkdir(exist_ok=False); (a.output/'port.crust').write_text(target)
    receipt={'schema':'crust-anything/bootstrap/v1','source_sha256':hashlib.sha256(a.source.read_bytes()).hexdigest(),'syntactic_candidates':len(records),'generated_core_checked':sum(r['status']=='generated_core_checked' for r in records),'entries':records,'runtime_rust_comparison':False,'coverage_scope':'selected trusted source file, not active rustc bodies'}
    (a.output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n'); print(json.dumps(receipt,indent=2))
