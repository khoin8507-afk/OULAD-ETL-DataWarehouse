"""Independent Decimal reconciliation from accepted base marts, not rendered KPI SQL."""
from decimal import Decimal,localcontext
import math
from src.gold.sources import GoldSourceError

ENG_BASE=('course_key','week_index','week_number','week_start_day','week_end_day','eligible_students','total_clicks','active_students','active_student_days')
RES_BASE=('course_key','week_index','activity_type','resource_clicks')
DERIVED=('active_rate','avg_clicks_per_active','avg_active_days','inactive_students')

def ratio(n,d):
    if d==0:return None
    with localcontext() as ctx:ctx.prec=40;return Decimal(n)/Decimal(d)

def close(actual,expected):
    return actual is None if expected is None else actual is not None and math.isfinite(float(actual)) and abs(Decimal(str(actual))-expected)<=Decimal('1e-9')

def records(db,name,columns):return db.execute('select '+','.join(columns)+' from gold.'+name+' order by all').fetchall()

def validate_kpis(db):
    courses={k:(m,p) for k,m,p in db.execute('select course_key,code_module,code_presentation from gold.dim_course').fetchall()}
    base=records(db,'mart_weekly_engagement',ENG_BASE);actual=records(db,'kpi_weekly_engagement',ENG_BASE+('code_module','code_presentation')+DERIVED)
    resource=records(db,'mart_weekly_resource',RES_BASE);resource_actual=records(db,'kpi_weekly_resource',RES_BASE+('code_module','code_presentation','week_number','total_clicks','resource_share_pct'))
    if len(base)!=len(actual) or len(resource)!=len(resource_actual):raise GoldSourceError('KPI grain/coverage differs')
    by_week={};differences=0
    for b,a in zip(base,actual):
        key,w,wn,start,end,E,C,A,D=b;by_week[(key,w)]=(wn,C)
        expected=(ratio(100*A,E),ratio(C,A),ratio(D,A),Decimal(E-A))
        differences+=int(a[:9]!=b or a[9:11]!=courses[key] or any(not close(x,y) for x,y in zip(a[11:],expected)))
    resource_totals={};shares={};null_shares=0
    for b,a in zip(resource,resource_actual):
        key,w,kind,clicks=b;wn,C=by_week[(key,w)];expected=ratio(100*clicks,C)
        differences+=int(a[:4]!=b or a[4:6]!=courses[key] or a[6:8]!=(wn,C) or not close(a[8],expected))
        resource_totals[(key,w)]=resource_totals.get((key,w),0)+clicks
        if a[8] is None:null_shares+=1
        else:shares[(key,w)]=shares.get((key,w),Decimal(0))+Decimal(str(a[8]))
    for key,(wn,C) in by_week.items():
        differences+=int(resource_totals.get(key,0)!=C or (C>0 and abs(shares.get(key,Decimal(0))-100)>Decimal('1e-9')))
    if differences:raise GoldSourceError('Independent KPI Decimal reconciliation differs')
    return {'engagement_rows':len(base),'resource_rows':len(resource),'engagement_kpi_cells':len(base)*6,'resource_value_cells':len(resource)*2,'differences':0,'absolute_tolerance':1e-9,'total_clicks':sum(x[6] for x in base),'resource_clicks':sum(x[3] for x in resource),'null_resource_shares':null_shares,'components_preserved':True}
