"""Independent Silver consumer contract: no imports from transform/schema producer code."""
import hashlib
import hmac
import json
import re
from pathlib import Path

SCHEMA_VERSION = 'oulad-silver-schema-v2'
CONTRACT_SHA256 = 'e15317f914876487605000769cfd331772345990f11eedfd2f71da78501deeb7'
CONTRACT_PATH = Path(__file__).resolve().parents[2]/'config/silver_schema_contract.json'
TABLES = ('assessments','courses','studentAssessment','studentInfo','studentRegistration','studentVle','vle')


class SchemaError(ValueError):
    """Messages contain rule identifiers only, never record values or secrets."""


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()


def validate_contract(contract):
    if (type(contract) is not dict or contract.get('contract_version') != SCHEMA_VERSION
            or contract.get('contract_format') != 1 or digest(contract) != CONTRACT_SHA256):
        raise SchemaError('Missing, invalid or unsupported independent schema contract')
    return contract


def load_contract(path=CONTRACT_PATH):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise SchemaError('Duplicate schema contract field')
            result[key]=value
        return result
    try:
        contract=json.loads(Path(path).read_text(encoding='utf-8'),object_pairs_hook=pairs,
                            parse_constant=lambda _: (_ for _ in ()).throw(SchemaError('Invalid schema contract number')))
        return validate_contract(contract)
    except (OSError,ValueError,TypeError):
        raise SchemaError('Schema contract could not be verified') from None


def identifier(name):
    if type(name) is not str or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',name):
        raise SchemaError('Invalid contract relation identifier')
    return '"'+name+'"'


def validate_table_schema(db,table,relation,contract):
    validate_contract(contract)
    if table not in contract['tables']:raise SchemaError('Unknown contract table')
    actual=db.execute('DESCRIBE '+identifier(relation)).fetchall()
    expected=[(c['name'],c['type']) for c in contract['tables'][table]['columns']]
    if [(r[0],r[1]) for r in actual] != expected or any(r[0]=='id_student' for r in actual):
        raise SchemaError('Silver columns, order, type or identifier privacy violate contract: '+table)
    return {r[0]:r[2] for r in actual}


def expected_checks(contract,hmac_full):
    result={}
    for name,t in contract['tables'].items():
        for suffix in ('rows','source-ordinal','source-hash','primary-key'):
            result[name+'.'+suffix]='ERROR'
        if 'student_key' in {c['name'] for c in t['columns']}:
            result[name+'.student-key-format']='ERROR'
            if hmac_full:result[name+'.hmac']='ERROR'
        for col in t['columns']:
            if not col['nullable']:result[name+'.not-null.'+col['name']]='ERROR'
        for domain in t['domains']:result[name+'.domain.'+domain['column']]=domain['severity']
        for check in t['checks']:result[name+'.check.'+check['id']]=check['severity']
        for candidate in t['candidate_keys']:
            result[name+'.candidate.'+'.'.join(candidate['columns'])]='ERROR' if candidate['enforced'] else 'INFO'
    for fk in contract['foreign_keys']:result['fk.'+fk['child']+'->'+fk['parent']]='ERROR'
    result['fk.studentAssessment->studentInfo-derived']='ERROR'
    return result


def verify_hmac(db,contract,secret,rows,prefix,bronze_prefix):
    if type(secret) is not bytes or len(secret)<32:raise SchemaError('Invalid HMAC key input')
    cache={};counts={}
    for name in contract['hmac']['student_tables']:
        mismatches=0;compared=0
        # Bounded ordinal windows avoid a whole-table raw-ID mapping join or persistent cache.
        for lower in range(1,rows[name]+1,100000):
            upper=min(rows[name]+1,lower+100000)
            a=db.execute('SELECT source_row_number,id_student FROM '+identifier(bronze_prefix+name)+
                         ' WHERE source_row_number>=? AND source_row_number<? ORDER BY source_row_number',[lower,upper]).fetchall()
            b=db.execute('SELECT source_row_number,student_key FROM '+identifier(prefix+name)+
                         ' WHERE source_row_number>=? AND source_row_number<? ORDER BY source_row_number',[lower,upper]).fetchall()
            if len(a)!=len(b) or len(a)!=upper-lower:raise SchemaError('HMAC row correspondence is incomplete')
            for offset,((oa,raw),(ob,key)) in enumerate(zip(a,b)):
                if oa!=ob or oa!=lower+offset:raise SchemaError('HMAC ordinal correspondence is invalid')
                if raw not in cache:
                    if type(raw) is not str or not re.fullmatch('[+-]?[0-9]+',raw):raise SchemaError('Invalid source identifier for HMAC verification')
                    try:value=int(raw)
                    except ValueError:raise SchemaError('Invalid source identifier for HMAC verification') from None
                    if not 0<=value<=9223372036854775807:raise SchemaError('Invalid source identifier range')
                    cache[raw]=hmac.new(secret,('oulad:student:'+str(value)).encode('utf-8'),hashlib.sha256).hexdigest()
                mismatches+=not hmac.compare_digest(cache[raw],key)
                compared+=1
        if compared!=rows[name]:raise SchemaError('HMAC verification did not cover every row')
        counts[name]={'rows_verified':compared,'mismatches':mismatches}
    return counts


def validate_silver(db,contract=None,*,sources=None,secret=None,prefix='s_',bronze_prefix='b_'):
    contract=load_contract() if contract is None else validate_contract(contract)
    relations={n:identifier(prefix+n) for n in TABLES}
    physical={n:validate_table_schema(db,n,prefix+n,contract) for n in TABLES}
    tables={};checks={};full=secret is not None
    required=expected_checks(contract,full)
    def record(id,count):
        if id not in required or id in checks or type(count) is not int or count<0:raise SchemaError('Invalid schema validation result')
        checks[id]={'severity':required[id],'count':count}
        if count and required[id]=='ERROR':raise SchemaError('Schema data contract failed: '+id)
    def count(sql,params=None):return db.execute(sql,params or []).fetchone()[0]
    for name,t in contract['tables'].items():
        relation=relations[name];rows=count('SELECT count(*) FROM '+relation)
        columns=[c['name'] for c in t['columns']]
        nulls=dict(zip(columns,db.execute('SELECT '+','.join('count(*) FILTER(WHERE '+identifier(c)+' IS NULL)' for c in columns)+' FROM '+relation).fetchone()))
        record(name+'.rows',abs(rows-sources[name]['rows']) if sources else 0)
        for col in t['columns']:
            if not col['nullable']:record(name+'.not-null.'+col['name'],nulls[col['name']])
        unique,lo,hi=db.execute('SELECT count(DISTINCT source_row_number),min(source_row_number),max(source_row_number) FROM '+relation).fetchone()
        record(name+'.source-ordinal',rows-unique+int(rows>0 and (lo!=1 or hi!=rows)))
        bad=count('SELECT count(*) FROM '+relation+" WHERE NOT regexp_full_match(source_sha256,'[0-9a-f]{64}')")
        hashes=count('SELECT count(DISTINCT source_sha256) FROM '+relation)
        if sources:bad+=count('SELECT count(*) FROM '+relation+' WHERE source_sha256 IS DISTINCT FROM ?',[sources[name]['source_sha256']])
        record(name+'.source-hash',bad+int(rows>0 and hashes!=1))
        if name=='studentVle':duplicate=rows-unique  # Single verified source hash + ordinal is the technical PK.
        else:duplicate=count('SELECT coalesce(sum(n-1),0)::BIGINT FROM (SELECT count(*) n FROM '+relation+' GROUP BY '+','.join(identifier(c) for c in t['primary_key'])+')')
        record(name+'.primary-key',duplicate)
        if 'student_key' in columns:record(name+'.student-key-format',count('SELECT count(*) FROM '+relation+" WHERE NOT regexp_full_match(student_key,'[0-9a-f]{64}')"))
        for candidate in t['candidate_keys']:
            excess=count('SELECT coalesce(sum(n-1),0)::BIGINT FROM (SELECT count(*) n FROM '+relation+' GROUP BY '+','.join(identifier(c) for c in candidate['columns'])+')')
            record(name+'.candidate.'+'.'.join(candidate['columns']),excess)
        for domain in t['domains']:
            col=identifier(domain['column'])
            record(name+'.domain.'+domain['column'],count('SELECT count(*) FROM '+relation+' WHERE '+col+' NOT IN ('+','.join('?' for _ in domain['values'])+')',domain['values']))
        for check in t['checks']:
            joins=check['joins'].format(**relations)
            record(name+'.check.'+check['id'],count('SELECT count(*) FROM '+relation+' s '+joins+' WHERE '+check['invalid_predicate']))
        tables[name]={'rows':rows,'null_counts':nulls,'physical_nullable':physical[name]}
    for fk in contract['foreign_keys']:
        predicate=' AND '.join('c.'+identifier(k)+'=p.'+identifier(k) for k in fk['columns'])
        bad=count('SELECT count(*) FROM '+relations[fk['child']]+' c WHERE NOT EXISTS (SELECT 1 FROM '+relations[fk['parent']]+' p WHERE '+predicate+')')
        record('fk.'+fk['child']+'->'+fk['parent'],bad)
    bad=count('SELECT count(*) FROM '+relations['studentAssessment']+' s JOIN '+relations['assessments']+' a USING(id_assessment) WHERE NOT EXISTS (SELECT 1 FROM '+relations['studentInfo']+' i WHERE i.student_key=s.student_key AND i.code_module=a.code_module AND i.code_presentation=a.code_presentation)')
    record('fk.studentAssessment->studentInfo-derived',bad)
    hmac_result=verify_hmac(db,contract,secret,{n:t['rows'] for n,t in tables.items()},prefix,bronze_prefix) if full else {}
    for name,result in hmac_result.items():record(name+'.hmac',result['mismatches'])
    if set(checks)!=set(required):raise SchemaError('Incomplete independent schema validation')
    return {'status':'PASS','contract_version':SCHEMA_VERSION,'contract_sha256':CONTRACT_SHA256,
            'tables':tables,'checks':checks,'hmac_mode':'full-source-correspondence' if full else 'format-and-relations-only','hmac':hmac_result}


def validate_commit(report,manifest):
    contract=validate_contract(manifest['processing']['schema_definition'])
    if (type(report) is not dict or set(report)!={'status','contract_version','contract_sha256','tables','checks','hmac_mode','hmac'}
            or report['status']!='PASS' or report['contract_version']!=SCHEMA_VERSION
            or report['contract_sha256']!=CONTRACT_SHA256 or report['hmac_mode']!='full-source-correspondence'
            or type(report['tables']) is not dict or set(report['tables'])!=set(TABLES)
            or type(report['checks']) is not dict or set(report['checks'])!=set(expected_checks(contract,True))
            or type(report['hmac']) is not dict or set(report['hmac'])!=set(contract['hmac']['student_tables'])):
        raise SchemaError('Incomplete schema validation commit')
    for id,severity in expected_checks(contract,True).items():
        row=report['checks'][id]
        if (type(row) is not dict or set(row)!={'severity','count'} or row['severity']!=severity
                or type(row['count']) is not int or row['count']<0 or (severity=='ERROR' and row['count']!=0)):
            raise SchemaError('Invalid schema validation commit result')
    for name,t in report['tables'].items():
        spec=contract['tables'][name];m=manifest['tables'][name]
        if (type(t) is not dict or set(t)!={'rows','null_counts','physical_nullable'}
                or type(t['rows']) is not int or t['rows']!=m['rows'] or digest(t['null_counts'])!=digest(m['null_counts'])
                or m['schema']!=[{'name':c['name'],'type':c['type']} for c in spec['columns']]
                or set(t['null_counts'])!={c['name'] for c in spec['columns']}
                or any(type(v) is not int or not 0<=v<=t['rows'] for v in t['null_counts'].values())
                or any(t['null_counts'][c['name']] for c in spec['columns'] if not c['nullable'])
                or type(t['physical_nullable']) is not dict or set(t['physical_nullable'])!=set(t['null_counts'])
                or any(v not in ('YES','NO') for v in t['physical_nullable'].values())):
            raise SchemaError('Schema commit and table metadata disagree')
        if name in report['hmac']:
            h=report['hmac'][name]
            if type(h) is not dict or h!={'rows_verified':t['rows'],'mismatches':0} or any(type(v) is not int for v in h.values()):
                raise SchemaError('HMAC schema verification coverage is incomplete')
