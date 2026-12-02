"""本次作者授权外形修订：隔离编译、真实提交重放和可回退安装；不代填人工审查。"""
import json, os, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / '修订工作区/20261029_外形修订'
sys.stdout.reconfigure(encoding='utf-8')

def read(p):
    return json.loads(p.read_text(encoding='utf-8'))

def save(p, v):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(v, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

def run(root, args):
    r = subprocess.run([sys.executable, *args], cwd=root,
        env=dict(os.environ, PYTHONIOENCODING='utf-8'), capture_output=True, encoding='utf-8')
    print(r.stdout, end='')
    if r.returncode:
        raise RuntimeError(r.stderr or r.stdout)

def initialize():
    if STAGE.exists():
        raise RuntimeError('隔离目录已存在，不覆盖')
    backup = ROOT / 'archive/appearance_before_20261029'
    if backup.exists():
        raise RuntimeError('备份已存在，不覆盖')
    for folder in ['canon','state','briefs','reports','正文','rules','planning','scripts','generators','tests']:
        shutil.copytree(ROOT/folder, STAGE/folder)
        if folder not in ['tests','generators']:
            shutil.copytree(ROOT/folder, backup/folder)
    shutil.copy2(ROOT/'AGENTS.md', STAGE/'AGENTS.md')
    (STAGE/'archive/2026-08-10_重写前').mkdir(parents=True)
    for n in range(68,75):
        save(STAGE/f'inputs/ch{n:03d}-brief.json', read(ROOT/f'briefs/ch{n:03d}.json'))
        save(STAGE/f'inputs/ch{n:03d}-delta.json', read(ROOT/f'briefs/ch{n:03d}-delta.json'))
    snap=ROOT/'state/history/before_ch068'
    for p in snap.glob('*.json'):
        if p.name not in ['characters.json','locations.json']:
            shutil.copy2(p,STAGE/'state'/p.name)
    rows=[json.loads(s) for s in (ROOT/'state/timeline.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    (STAGE/'state/timeline.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows if r['chapter']<68),encoding='utf-8')
    chars=read(STAGE/'canon/characters.json')
    for c in chars['characters']:
        if (c.get('first_appearance_chapter') or 0)>=68:
            c['first_appearance_chapter']=None
    save(STAGE/'canon/characters.json',chars)
    print('备份与隔离基线已建立；正式项目未改。')

def prepare(n):
    b=read(STAGE/f'inputs/ch{n:03d}-brief.json')
    a=['scripts/compile_brief.py','--chapter',str(n),'--title',b['title'],'--time',b['time']['start'],
       '--start-day',str(b['time']['relative_day']),'--start-minute',str(b['time']['start_minute']),
       '--max-hours',str(b['time']['maximum_elapsed_hours']),'--location',b['location'],
       '--characters',','.join(b['present_character_ids']),'--force']
    mapping={'goal':'scene_goal','character-goal':'character_goal','conflict':'central_conflict',
       'result-boundary':'result_boundary','story-function':'story_function','turning-point':'turning_point',
       'cost':'required_cost_or_consequence','end-hook-type':'end_hook_type'}
    for flag,key in mapping.items(): a+=['--'+flag,b[key]]
    for key,flag in [('location_ids','location-id'),('thread_ids','thread-id'),('debut_character_ids','debut-character'),('required_facts','required-fact'),('forbidden_outcomes','forbidden-outcome')]:
        for v in b.get(key,[]): a+=['--'+flag,v]
    for v in b['compiled_context'].get('active_knowledge',[]): a+=['--knowledge-id',v['id']]
    for key,value in b['progress_contract'].items(): a+=['--'+key.replace('_','-'),value]
    run(STAGE,a)
    d=read(STAGE/f'inputs/ch{n:03d}-delta.json')
    d['brief_revision_id']=read(STAGE/f'briefs/ch{n:03d}.json')['revision_id']
    save(STAGE/f'briefs/ch{n:03d}-delta.json',d)
    chapter=next((STAGE/'正文').glob(f'第{n:03d}章*.md'))
    run(STAGE,['scripts/validate_chapter.py',str(chapter),'--brief',f'briefs/ch{n:03d}.json'])
    run(STAGE,['scripts/review_chapter.py',str(chapter),'--brief',f'briefs/ch{n:03d}.json','--delta',f'briefs/ch{n:03d}-delta.json','--output',f'reports/ch{n:03d}-appearance-review.json'])

def commit(n):
    review=f'reports/ch{n:03d}-appearance-review.json'
    chapter=next((STAGE/'正文').glob(f'第{n:03d}章*.md'))
    run(STAGE,['scripts/delta_check.py',f'briefs/ch{n:03d}-delta.json',f'briefs/ch{n:03d}.json','--chapter-file',str(chapter),'--review',review,'--require-review'])
    shutil.copy2(STAGE/review,STAGE/f'reports/ch{n:03d}-review.json')
    if n<74:
        run(STAGE,['scripts/commit_chapter.py',str(chapter),'--brief',f'briefs/ch{n:03d}.json','--delta',f'briefs/ch{n:03d}-delta.json','--review',f'reports/ch{n:03d}-review.json','--confirmed-by-user'])

def install():
    sys.path.insert(0,str(ROOT/'scripts'))
    from framework import digest
    for item in read(ROOT/'reports/revision_appearance_20261029.json')['affected']:
        for name,expected in item['files'].items():
            if digest(ROOT/name)!=expected: raise RuntimeError('正式文件有新变更：'+name)
    run(STAGE,['scripts/check_project.py'])
    names=[]
    for folder in ['canon','state','briefs','reports','正文','rules','planning']:
        names += [p.relative_to(STAGE) for p in (STAGE/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    before={str(p):(ROOT/p).read_bytes() if (ROOT/p).is_file() else None for p in names}
    try:
        for p in names:
            target=ROOT/p
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(STAGE/p,target)
        run(ROOT,['scripts/check_project.py'])
    except BaseException:
        for p,data in before.items():
            if data is None: (ROOT/p).unlink(missing_ok=True)
            else: (ROOT/p).write_bytes(data)
        raise
    save(ROOT/'reports/appearance_install_20261029.json',{'status':'installed','authorization':'作者：按你说的改','replayed_committed_chapters':list(range(68,74)),'pending_chapter':74,'backup':'archive/appearance_before_20261029','stage':str(STAGE),'changed_body_chapters':[68,71],'exact_body_metadata_unchanged':True})
    print('修订安装完成；74章仍待确认。')

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='init': initialize()
    elif mode=='prepare': prepare(int(sys.argv[2]))
    elif mode=='commit': commit(int(sys.argv[2]))
    elif mode=='install': install()
