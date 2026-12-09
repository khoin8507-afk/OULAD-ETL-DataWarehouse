"""Pin the actual supported Python from the unchanged official base image."""
import importlib.metadata as metadata,json,platform,re,sys
from pathlib import Path

def validate_python(actual,expected):
    if not re.fullmatch(r'3\.(10|11|12)\.\d+',str(expected)) or actual!=expected:
        raise ValueError('Exact supported base Python required')

def main():
    from packaging.utils import canonicalize_name
    validate_python(platform.python_version(),sys.argv[2])
    values={canonicalize_name(d.metadata['Name']):d.version for d in metadata.distributions()}
    assert values['apache-superset']=='6.1.0' and values['sqlalchemy']=='1.4.54'
    record=Path('/opt/g6/base-packages.json')
    drivers={'duckdb':'1.5.4','duckdb-engine':'0.17.0','psycopg2-binary':'2.9.11'}
    if sys.argv[1]=='before':record.write_text(json.dumps({'python':platform.python_version(),'packages':values},sort_keys=True))
    else:
        previous=json.loads(record.read_text());validate_python(platform.python_version(),previous['python'])
        assert all(values.get(n)==v for n,v in previous['packages'].items() if n not in drivers)
        assert all(values.get(n)==v for n,v in drivers.items())
        assert set(values)<=set(previous['packages'])|set(drivers)
        Path('/opt/g6/runtime-packages.json').write_text(json.dumps(values,sort_keys=True))
        from sqlalchemy import create_engine,text
        engine=create_engine('duckdb:///:memory:',connect_args={'config':{'threads':1,'memory_limit':'256MB'}})
        with engine.connect() as con:assert con.execute(text('select 1')).scalar()==1
        engine.dispose()
if __name__=='__main__':main()
