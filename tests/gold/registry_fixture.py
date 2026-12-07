"""Synthetic evidence populated from frozen test contract, never runtime-generated expectations."""
from copy import deepcopy
from src.gold.test_contract import load_registry

def evidence(stage,root):
    r=load_registry(root);ids=r['stages'][stage][0];metadata={'invocation_id':'synthetic-contract-fixture','dbt_version':r['dbt_version']}
    return ({'metadata':metadata,'results':[{'unique_id':n,'status':'pass'} for n in ids]},
            {'metadata':metadata,'nodes':{n:deepcopy(v['definition']) for n,v in r['nodes'].items()},'macros':{n:deepcopy(v['definition']) for n,v in r['macros'].items()}})
