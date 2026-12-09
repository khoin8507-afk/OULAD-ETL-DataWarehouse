"""Offline final handover consistency checks. No Cloud, S3, SQL or secret access."""
import argparse,hashlib,json,re
from pathlib import Path
def verify(root):
    root=Path(root).resolve();data=root/'reports/final_system';checks=[]
    def read(name):return json.loads((data/name).read_bytes())
    def check(name,condition):
        if not condition:raise ValueError(name)
        checks.append(name)
    metrics=read('research_metrics.json');inventory=read('manifest_inventory.json')['layers'];matrix=read('requirements_matrix.json')['requirements'];ledger=read('test_release_ledger.json')['releases'];service=read('service_state.json');bench=read('benchmark.json')
    check('10 research requirements traced and PASS',len(matrix)==10 and {r['id'] for r in matrix}=={f'R{i:02}' for i in range(1,11)} and all(r['status']=='PASS' for r in matrix))
    for row in matrix:
        for key in ('implementation','evidence'):check(row['id']+' '+key+' exists',(root/row[key]).is_file())
    check('seven-table rows and bytes match accepted manifests',all(len(inventory[layer]['tables'])==7 and sum(t['rows'] for t in inventory[layer]['tables'].values())==10900970 and sum(t['parquet_bytes'] for t in inventory[layer]['tables'].values())==metrics[layer+'_parquet_bytes'] for layer in ('bronze','silver')))
    check('Gold counts are model-specific',len(inventory['gold']['tables'])==14 and sum(t['bytes'] for t in inventory['gold']['tables'].values())==metrics['gold_export_parquet_bytes'] and metrics['gold_rows']['fact_activity_daily']==8459320 and metrics['gold_rows']['fact_enrollment']==32593)
    check('click/HMAC/KPI totals preserve contract',metrics['total_clicks_fact']-metrics['kpi_eligible_clicks']==sum(metrics['click_exclusions'].values())==2262250 and metrics['hmac_rows']==10894378 and metrics['hmac_mismatches']==0 and metrics['kpi_comparison']['differences']==0 and metrics['tolerance_absolute']==1e-9)
    expected={'v0.1.0-silver-hardened':294,'v0.2.0-gold-warehouse':130,'v0.3.0-prefect-orchestration':189,'v0.4.0-superset-dashboard':5}
    check('release suites recorded separately, no summed project total',{r['tag']:r['clone_tests_passed'] for r in ledger}==expected and all(re.fullmatch('[0-9a-f]{40}',r['commit']) and re.fullmatch('[0-9a-f]{40}',r['annotated_tag_object']) for r in ledger))
    check('captured services retain safe handover state',service['status']=='G7_HANDOVER_STATE_PASS' and service['pointers_unchanged'] and service['production_local_preserved'] and service['prefect']['runner_stopped'] and not service['prefect']['active_owned_runs'] and len(service['prefect']['deployments'])==2 and all(d['paused'] and d['schedules']==0 and d['work_pool'] is None for d in service['prefect']['deployments']))
    check('missing measures stay missing, not zero or SLA',bench['actual_cost']['value'] is None and bench['full_continuous_pipeline_wall_seconds'] is None and bench['continuous_whole_pipeline_peak_disk_bytes'] is None and bench['cross_environment_speedup'].startswith('NOT_COMPUTED'))
    for name,h in read('runtime_preservation.json')['sha256'].items():check('runtime lock '+name,hashlib.sha256((root/name).read_bytes()).hexdigest()==h)
    for item in read('evidence_index.json')['files']:
        path=(root/item['path']).resolve();check('evidence '+item['path'],path.is_relative_to(root) and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==item['sha256'])
    documents=read('document_inventory.json')['documents'];links=0
    for name in documents:
        file=root/name;check('handover document '+name,file.is_file() and file.suffix=='.md')
        for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)',file.read_text(encoding='utf-8')):
            target=target.split('#',1)[0].strip('<>')
            if not target or re.match(r'^[a-z]+://|^mailto:',target):continue
            resolved=(file.parent/target).resolve();check('relative link '+name+' -> '+target,resolved.is_relative_to(root) and resolved.exists());links+=1
    return {'status':'HANDOVER_DOCUMENTATION_PASS','checks':len(checks),'documents':len(documents),'relative_links_checked':links,'runtime_or_data_execution':False,'cloud_calls':0,'source_changes':False}
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--output',type=Path);args=parser.parse_args();result=verify(args.root)
    if args.output:args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))
if __name__=='__main__':main()
