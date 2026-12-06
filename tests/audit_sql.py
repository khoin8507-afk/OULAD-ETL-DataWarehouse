"""Auditor SQL, independent of production normalize/quality transformation functions."""
import hashlib
import hmac

TYPES={'id_assessment':'BIGINT','id_student':'BIGINT','id_site':'BIGINT','date':'INTEGER','date_submitted':'INTEGER',
 'date_registration':'INTEGER','date_unregistration':'INTEGER','module_presentation_length':'INTEGER','num_of_prev_attempts':'INTEGER',
 'studied_credits':'INTEGER','sum_click':'BIGINT','week_from':'INTEGER','week_to':'INTEGER','weight':'DECIMAL(9,4)','score':'DECIMAL(5,2)',
 'is_banked':'BOOLEAN','disability':'BOOLEAN'}
NULLABLE={'assessments':{'date'},'courses':set(),'studentAssessment':{'score'},'studentInfo':{'imd_band'},
 'studentRegistration':{'date_registration','date_unregistration'},'studentVle':set(),'vle':{'week_from','week_to'}}
STUDENTS=('studentAssessment','studentInfo','studentRegistration','studentVle')
MODULES=('AAA','BBB','CCC','DDD','EEE','FFF','GGG');PRESENTATIONS=('2013B','2013J','2014B','2014J')


def q(name):return '"'+name.replace('"','""')+'"'
def literals(values):return ','.join("'"+str(v).replace("'","''")+"'" for v in values)
def scalar(db,sql):return db.execute(sql).fetchone()[0]
def count(db,table,predicate='true'):return scalar(db,'SELECT count(*) FROM '+table+' WHERE '+predicate)
def excess(db,table,columns):
    return scalar(db,'SELECT coalesce(sum(n-1),0)::BIGINT FROM (SELECT count(*) n FROM '+table+' GROUP BY '+','.join(q(c) for c in columns)+')')


def typed(db,schema):
    for name,(cols,_) in schema.items():
        expressions=[]
        for col in cols.split():
            expr="disability='Y'" if col=='disability' else "CAST(is_banked AS BIGINT)=1" if col=='is_banked' else 'CAST('+q(col)+' AS '+TYPES.get(col,'VARCHAR')+')'
            expressions.append(expr+' AS '+q(col))
        db.execute('CREATE TEMP VIEW t_'+name+' AS SELECT '+','.join(expressions)+',source_row_number,source_sha256 FROM b_'+name)


def identity(db,key):
    ids=[r[0] for r in db.execute(' UNION '.join('SELECT id_student FROM t_'+n for n in STUDENTS)).fetchall()]
    rows=[(i,hmac.new(key,('oulad:student:'+str(i)).encode('utf-8'),hashlib.sha256).hexdigest()) for i in ids]
    db.execute('CREATE TEMP TABLE audit_identity(id_student BIGINT,student_key VARCHAR)')
    db.executemany('INSERT INTO audit_identity VALUES (?,?)',rows)
    return len(rows)


def expected(db,schema):
    for name,(columns,_) in schema.items():
        proj=[('i.student_key' if c=='id_student' else 'b.'+q(c)) for c in columns.split()]
        if 'id_student' in columns.split():proj=[p+' AS student_key' if p=='i.student_key' else p for p in proj]
        proj+=['b.source_row_number','b.source_sha256'];joins=''
        if 'id_student' in columns.split():joins+=' JOIN audit_identity i USING(id_student)'
        if name=='assessments':proj+=['b.date IS NULL AS deadline_unknown']
        if name=='studentInfo':proj+=["CASE b.imd_band WHEN '10-20' THEN '10-20%' ELSE b.imd_band END AS imd_band_normalized"]
        if name=='vle':proj+=['b.week_from IS NULL AND b.week_to IS NULL AS planned_window_unknown','(b.week_from IS NULL)<>(b.week_to IS NULL) AS planned_window_incomplete']
        if name=='studentRegistration':
            joins+=' JOIN t_courses c USING(code_module,code_presentation) JOIN t_studentInfo n USING(code_module,code_presentation,id_student)'
            proj+=['b.date_registration IS NULL AS registration_date_unknown','coalesce(b.date_unregistration<b.date_registration,false) AS registration_window_reversed',
                   'coalesce(b.date_registration<0,false) AS registration_before_course','coalesce(b.date_unregistration>c.module_presentation_length,false) AS unregistration_after_course',
                   "((n.final_result='Withdrawn' AND b.date_unregistration IS NULL) OR (n.final_result<>'Withdrawn' AND b.date_unregistration IS NOT NULL)) AS outcome_registration_inconsistent"]
        if name=='studentAssessment':
            joins+=' JOIN t_assessments a USING(id_assessment) JOIN t_courses c ON a.code_module=c.code_module AND a.code_presentation=c.code_presentation'
            proj+=['b.date_submitted<0 AS submission_before_course','b.date_submitted>c.module_presentation_length AS submission_after_course','b.score IS NULL AS score_unknown']
        if name=='studentVle':
            joins+=' JOIN t_courses c USING(code_module,code_presentation) JOIN t_studentRegistration r USING(code_module,code_presentation,id_student)'
            reason="CASE WHEN b.date<0 THEN 'pre_course' WHEN b.date>c.module_presentation_length THEN 'post_course' WHEN r.date_registration IS NULL THEN 'registration_unknown' WHEN b.date<r.date_registration THEN 'before_registration' WHEN r.date_unregistration IS NOT NULL AND b.date>=r.date_unregistration THEN 'from_unregistration' WHEN b.sum_click<=0 THEN 'invalid_click' ELSE 'eligible' END"
            proj+=['floor(b.date/7.0)::INTEGER AS week_index','b.date<0 AS pre_course_activity','b.date>c.module_presentation_length AS post_course_activity',
                   'r.date_registration IS NULL AS registration_date_unknown',reason+' AS activity_scope',"("+reason+")='eligible' AS eligible_day"]
        db.execute('CREATE TEMP VIEW audit_expected_'+name+' AS SELECT '+','.join(proj)+' FROM t_'+name+' b'+joins)


def hmac_rows(db,key,row_counts):
    cache={};result={}
    for name in STUDENTS:
        checked=0;bad=0
        for low in range(1,row_counts[name]+1,100000):
            high=min(low+100000,row_counts[name]+1)
            a=db.execute('SELECT source_row_number,id_student FROM b_'+name+' WHERE source_row_number>=? AND source_row_number<? ORDER BY source_row_number',[low,high]).fetchall()
            b=db.execute('SELECT source_row_number,student_key FROM s_'+name+' WHERE source_row_number>=? AND source_row_number<? ORDER BY source_row_number',[low,high]).fetchall()
            if len(a)!=len(b) or len(a)!=high-low:raise ValueError('Independent HMAC row correspondence incomplete')
            for offset,((oa,raw),(ob,actual)) in enumerate(zip(a,b)):
                if raw not in cache:cache[raw]=hmac.new(key,('oulad:student:'+str(int(raw))).encode('utf-8'),hashlib.sha256).hexdigest()
                bad+=int(oa!=ob or oa!=low+offset or actual!=cache[raw]);checked+=1
        result[name]={'rows':checked,'mismatches':bad}
    return result


def foreign(db,prefix,child,parent,keys):
    columns=['student_key' if prefix=='s_' and k=='id_student' else k for k in keys]
    nulls=' OR '.join('c.'+q(c)+' IS NULL' for c in columns)
    equality=' AND '.join('c.'+q(c)+'=p.'+q(c) for c in columns)
    return scalar(db,f'SELECT count(*) FROM {prefix+child} c WHERE ({nulls}) OR NOT EXISTS (SELECT 1 FROM {prefix+parent} p WHERE {equality})')


def metrics(db,entries,schema,relations,domains):
    """Every registered rule is dispatched; an unknown rule aborts instead of becoming zero."""
    results={};duplicates={}
    for entry in entries.values():
        rule,label,severity=entry['rule'],entry['table'],entry['severity']
        table,_,col=label.partition('.')
        b='b_'+table;t='t_'+table;s='s_'+table
        if rule=='COL-required':v=count(db,b,q(col)+' IS NULL')
        elif rule=='TYP-01':
            typ=TYPES.get(col)
            if col=='disability':predicate="disability NOT IN ('Y','N')"
            elif typ:
                target='BIGINT' if col=='is_banked' else typ;pattern=r'[+-]?[0-9]+(\.[0-9]{1,6})?' if col=='weight' else '[+-]?[0-9]+'
                predicate=f'{q(col)} IS NOT NULL AND (NOT regexp_full_match({q(col)},\'{pattern}\') OR try_cast({q(col)} AS {target}) IS NULL)'
                if col in ('weight','score'):predicate+=f' OR ({q(col)} IS NOT NULL AND try_cast({q(col)} AS DECIMAL(38,6)) IS DISTINCT FROM try_cast(try_cast({q(col)} AS {target}) AS DECIMAL(38,6)))'
            else:predicate=f'{q(col)} IS NOT NULL AND trim({q(col)})=\'\''
            v=count(db,b,predicate)
        elif rule=='TXT-01':v=count(db,b,q(col)+'<>trim('+q(col)+')')
        elif rule=='DOM-approved-code':v=count(db,b,q(col)+' IS NULL OR '+q(col)+' NOT IN ('+literals(MODULES if col=='code_module' else PRESENTATIONS)+')')
        elif rule=='SRC-lineage':v=count(db,b,'source_row_number IS NULL OR source_sha256 IS NULL')
        elif rule=='SRC-ordinal':v=excess(db,b,['source_row_number'])
        elif rule=='SEC-id-range':v=count(db,b,'try_cast(id_student AS BIGINT)<0')
        elif rule=='KEY-01':v=excess(db,t,schema[table][1])
        elif rule in ('FK-01','FK-Silver'):
            child,parent=label.split('->');keys=next(ks for c,p,ks in relations if c==child and p==parent)
            v=foreign(db,'t_' if rule=='FK-01' else 's_',child,parent,keys)
        elif rule in ('FK-01-derived','FK-Silver-derived'):
            prefix='t_' if rule=='FK-01-derived' else 's_';idcol='id_student' if prefix=='t_' else 'student_key'
            v=scalar(db,f'SELECT count(*) FROM {prefix}studentAssessment x JOIN {prefix}assessments a USING(id_assessment) WHERE NOT EXISTS (SELECT 1 FROM {prefix}studentInfo i WHERE i.{idcol}=x.{idcol} AND i.code_module=a.code_module AND i.code_presentation=a.code_presentation)')
        elif rule=='NUM-01':
            predicate={'courses':'module_presentation_length<=0','studentInfo':'num_of_prev_attempts<0 OR studied_credits<0','assessments':'weight NOT BETWEEN 0 AND 100','studentAssessment':'score NOT BETWEEN 0 AND 100'}[table];v=count(db,t,predicate)
        elif rule=='CLK-01':v=count(db,t,'sum_click<=0')
        elif rule=='COL-05':v=count(db,t,{'ERROR':'week_from>week_to','WARNING':'(week_from IS NULL)<>(week_to IS NULL)','INFO':'week_from IS NULL AND week_to IS NULL'}[severity])
        elif rule=='COL-03':v=count(db,t,"date IS NULL AND assessment_type"+('=\'Exam\'' if severity=='INFO' else '<>\'Exam\''))
        elif rule=='COL-01':v=count(db,t,'date_registration IS NULL')
        elif rule=='COL-02':v=count(db,t,('score' if table=='studentAssessment' else 'imd_band')+' IS NULL')
        elif rule=='COL-04':v=count(db,t,'date_unregistration IS NULL')
        elif rule=='TIM-03':v=count(db,t,'date_unregistration<date_registration')
        elif rule=='TIM-planned-week':v=count(db,t,'week_from<0 OR week_to<0')
        elif rule in ('DOM-01','DOM-02'):
            if col=='is_banked':v=count(db,b,'try_cast(is_banked AS BIGINT) NOT IN (0,1)')
            else:
                allowed=['TMA','CMA','Exam'] if col=='assessment_type' else ['Distinction','Pass','Fail','Withdrawn'] if col=='final_result' else domains[label]
                v=count(db,b,q(col)+' NOT IN ('+literals(allowed)+')')
        elif rule=='SEC-canonical-collision':
            union=' UNION '.join('SELECT id_student FROM b_'+n for n in STUDENTS)
            v=scalar(db,'SELECT count(*)-count(DISTINCT CAST(id_student AS BIGINT)) FROM ('+union+')')
        elif rule=='SEC-01-collision':v=scalar(db,'SELECT count(*)-count(DISTINCT student_key) FROM audit_identity')
        elif rule=='SEC-01-format':v=count(db,'audit_identity',"NOT regexp_full_match(student_key,'[0-9a-f]{64}')")
        elif rule=='TIM-01':v=count(db,t,'date<0' if table=='studentVle' else 'date_registration<0')
        elif rule in ('TIM-01-after','TIM-03-after'):
            v=count(db,t+' x JOIN t_courses c USING(code_module,code_presentation)',('x.date' if table=='studentVle' else 'x.date_unregistration')+'>c.module_presentation_length')
        elif rule in ('TIM-02-banked','TIM-02-not-banked'):v=count(db,t,'date_submitted<0 AND '+('is_banked' if rule=='TIM-02-banked' else 'NOT is_banked'))
        elif rule=='TIM-02-after':v=count(db,t+' x JOIN t_assessments a USING(id_assessment) JOIN t_courses c ON a.code_module=c.code_module AND a.code_presentation=c.code_presentation','x.date_submitted>c.module_presentation_length')
        elif rule.startswith('CON-01-'):
            predicate="i.final_result='Withdrawn' AND r.date_unregistration IS NULL" if rule.endswith('missing-unregistration') else "i.final_result<>'Withdrawn' AND r.date_unregistration IS NOT NULL"
            v=count(db,'t_studentRegistration r JOIN t_studentInfo i USING(code_module,code_presentation,id_student)',predicate)
        elif rule=='MAP-01-approved':v=count(db,'b_studentInfo',"imd_band='10-20'")
        elif rule=='REC-NULL':v=abs(count(db,b,q('id_student' if col=='student_key' else col)+' IS NULL')-count(db,s,q(col)+' IS NULL'))
        elif rule in ('DUP-01','KEY-02'):
            columns=list(schema['studentVle'][1])+(['sum_click'] if rule=='DUP-01' else [])
            v=excess(db,'t_studentVle',columns);duplicates[rule]=v
        elif rule=='REC-01-click-ledger':v=abs(scalar(db,'SELECT sum(sum_click) FROM s_studentVle')-scalar(db,'SELECT sum(sum_click) FROM t_studentVle'))
        else:raise ValueError('Auditor has no implementation for registered rule '+rule)
        results[entry['metric_id']]=int(v)
    return results,duplicates


def row_differences(db,contract):
    result={}
    for name,spec in contract['tables'].items():
        columns=[c['name'] for c in spec['columns']]
        predicate=' OR '.join('e.'+q(c)+' IS DISTINCT FROM s.'+q(c) for c in columns)
        result[name]=scalar(db,'SELECT count(*) FROM audit_expected_'+name+' e FULL JOIN s_'+name+' s USING(source_row_number) WHERE '+predicate)
    return result


def weekly_readiness(db):
    db.execute('''CREATE TEMP TABLE audit_weeks AS SELECT c.*,w.week_index FROM s_courses c
        CROSS JOIN LATERAL range(0,floor(c.module_presentation_length/7.0)::INTEGER+1) w(week_index)''')
    db.execute('''CREATE TEMP TABLE audit_population AS SELECT w.code_module,w.code_presentation,w.week_index,count(DISTINCT r.student_key) eligible
        FROM audit_weeks w JOIN s_studentRegistration r USING(code_module,code_presentation)
        WHERE r.date_registration IS NOT NULL AND greatest(7*w.week_index,r.date_registration,0)
        <= least(7*w.week_index+6,w.module_presentation_length,coalesce(r.date_unregistration-1,w.module_presentation_length)) GROUP BY ALL''')
    db.execute('''CREATE TEMP VIEW audit_eligible AS SELECT a.* FROM s_studentVle a JOIN s_courses c USING(code_module,code_presentation)
        JOIN s_studentRegistration r USING(code_module,code_presentation,student_key)
        WHERE a.date BETWEEN 0 AND c.module_presentation_length AND a.sum_click>0 AND r.date_registration IS NOT NULL
        AND a.date>=r.date_registration AND (r.date_unregistration IS NULL OR a.date<r.date_unregistration)''')
    db.execute('''CREATE TEMP TABLE audit_weekly AS SELECT code_module,code_presentation,floor(date/7.0)::INTEGER week_index,
        sum(sum_click) clicks,count(DISTINCT student_key) active,count(DISTINCT (student_key,date)) active_days
        FROM audit_eligible GROUP BY ALL''')
    bad=scalar(db,'''SELECT count(*) FROM audit_weekly a LEFT JOIN audit_population p USING(code_module,code_presentation,week_index)
        WHERE p.eligible IS NULL OR a.active>p.eligible OR a.active_days*1.0/a.active>7''')
    resource=scalar(db,'''SELECT count(*) FROM (SELECT a.code_module,a.code_presentation,floor(a.date/7.0),v.activity_type,sum(a.sum_click)
        FROM audit_eligible a JOIN s_vle v USING(code_module,code_presentation,id_site) GROUP BY ALL)''')
    return {'weekly_population_groups':count(db,'audit_population'),'weekly_activity_groups':count(db,'audit_weekly'),
            'eligible_clicks':scalar(db,'SELECT sum(clicks) FROM audit_weekly'),'weekly_invariant_failures':bad,
            'resource_groups':resource,'registration_unknown_rows':count(db,'s_studentRegistration','date_registration IS NULL'),
            'negative_days_week_index_failures':count(db,'s_studentVle','week_index<>floor(date/7.0)::INTEGER'),
            'course_end_clicks':scalar(db,'SELECT sum(a.sum_click) FROM s_studentVle a JOIN s_courses c USING(code_module,code_presentation) WHERE a.date=c.module_presentation_length'),
            'eligible_course_end_clicks':scalar(db,'SELECT sum(a.sum_click) FROM audit_eligible a JOIN s_courses c USING(code_module,code_presentation) WHERE a.date=c.module_presentation_length'),
            'scope':'temporary audit SQL only; no Gold models/files created'}
