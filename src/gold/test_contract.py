"""Independent static required-test registry. Never learn a contract from the run under test."""
from pathlib import Path
from scripts.profile_oulad import checksum
from src.extract.oulad import fingerprint
from src.gold.sources import decode,GoldSourceError
from src.load.storage import ROOT

def load_registry(root=ROOT):
    p=Path(root)/'config/gold_test_registry.json'
    if not p.is_file() or p.is_symlink():raise GoldSourceError('Gold test registry missing or linked')
    r=decode(p.read_bytes())
    if set(r)!=set(('contract','dbt_version','definition_fields','stages','nodes','macros','definition_fingerprint')) or r['contract']!='oulad-gold-test-registry-v1':raise GoldSourceError('Invalid Gold test registry contract')
    if fingerprint({k:v for k,v in r.items() if k!='definition_fingerprint'})!=r['definition_fingerprint']:raise GoldSourceError('Gold test registry fingerprint differs')
    if set(r['stages'])!=set(('staging','dimensions','facts','marts','kpis','warehouse')) or len(r['nodes'])!=110:raise GoldSourceError('Gold test registry incomplete')
    for kind in ('nodes','macros'):
        for name,item in r[kind].items():
            if set(item)!=set(('definition','sha256')) or item['definition'].get('unique_id')!=name or fingerprint(item['definition'])!=item['sha256']:raise GoldSourceError('Gold test definition integrity differs')
    for variants in r['stages'].values():
        if not variants:raise GoldSourceError('Gold test contract empty')
        for ids in variants:
            if not ids or ids!=sorted(set(ids)) or not set(ids)<=r['nodes'].keys():raise GoldSourceError('Gold required test set invalid')
    return r

def node_definition(node,fields):
    d={k:node.get(k) for k in fields}
    if not isinstance(d.get('original_file_path'),str):raise GoldSourceError('Test source path missing')
    d['original_file_path']=d['original_file_path'].replace('\\','/')
    # dbt adds these executor dependencies only to tests selected for execution.
    # Bodies of ALL macros are pinned below; these state-dependent edges are not SQL semantics.
    deps=d.get('depends_on')
    if not isinstance(deps,dict) or set(deps)!=set(('nodes','macros')):raise GoldSourceError('Test dependencies malformed')
    runtime={'macro.dbt.get_limit_subquery_sql','macro.dbt.should_store_failures','macro.dbt.statement','macro.dbt.get_where_subquery'}
    d['depends_on']={'nodes':sorted(deps['nodes']),'macros':sorted(x for x in deps['macros'] if x not in runtime)}
    return d

def validate_required_tests(results,manifest,stage,root=ROOT):
    r=load_registry(root);rows=results.get('results');nodes=manifest.get('nodes');macros=manifest.get('macros')
    if stage not in r['stages'] or not isinstance(rows,list) or not rows or not isinstance(nodes,dict) or not isinstance(macros,dict):raise GoldSourceError('Gold test evidence empty or malformed')
    if results.get('metadata',{}).get('dbt_version')!=r['dbt_version'] or manifest.get('metadata',{}).get('dbt_version')!=r['dbt_version']:raise GoldSourceError('Gold test runtime differs from registry')
    ids=[x.get('unique_id') for x in rows if isinstance(x,dict)];tests=[i for i in ids if isinstance(i,str) and i.startswith('test.')]
    if len(ids)!=len(rows) or any(not isinstance(i,str) for i in ids) or len(set(ids))!=len(ids) or sorted(tests) not in r['stages'][stage]:raise GoldSourceError('Gold required test IDs missing, extra, duplicated or substituted')
    for row in rows:
        if row['unique_id'].startswith('test.') and row.get('status')!='pass':raise GoldSourceError('Gold required test did not pass')
    # Compare every declared test node too, preventing a supplied manifest from hiding changed definitions.
    for name,node in nodes.items():
        if isinstance(node,dict) and node.get('resource_type')=='test':
            if name not in r['nodes'] or fingerprint(node_definition(node,r['definition_fields']))!=r['nodes'][name]['sha256']:raise GoldSourceError('Gold test definition differs from frozen contract')
    for name in tests:
        if name not in nodes or nodes[name].get('resource_type')!='test':raise GoldSourceError('Required test node absent')
    for name,item in r['macros'].items():
        node=macros.get(name)
        if not isinstance(node,dict) or fingerprint({k:node.get(k) for k in item['definition']})!=item['sha256']:raise GoldSourceError('Gold test macro definition differs')
    return {'contract':r['contract'],'registry_sha256':checksum(Path(root)/'config/gold_test_registry.json'),'definition_fingerprint':r['definition_fingerprint'],'stage':stage,'test_ids':sorted(tests)}
