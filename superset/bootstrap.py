"""Idempotent dashboard metadata through the official validated REST APIs only."""
import hashlib,json,math
from pathlib import Path
from api_client import SupersetAPI,CHECKPOINT
from dashboard_spec import *
ROOT=Path(__file__).resolve().parent

def main(api=None,output_dir=None):
    a=api or SupersetAPI(CHECKPOINT);journal=[];output=Path(output_dir) if output_dir else ROOT
    output.mkdir(parents=True,exist_ok=True)
    def save(status='RUNNING'): (output/'bootstrap-checkpoint.json').write_text(json.dumps({'status':status,'actions':journal},indent=2,ensure_ascii=False),encoding='utf-8')
    def action(method,path,payload):
        result=a.call(method,path,payload);journal.append({'method':method,'path':path,'payload_sha256':hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()});save();return result
    tables=a.list('dataset');dataset_ids={}
    for role,name in ((1,'kpi_weekly_engagement'),(2,'kpi_weekly_resource')):
        found=[t for t in tables if t['table_name']==name and t['schema']=='gold']
        assert len(found)==1,'Exactly one accepted physical KPI dataset is required'
        dataset_ids[role]=found[0]['id']
    existing=a.call('GET','/api/v1/dataset/'+str(dataset_ids[1]))['result']
    assert existing['table_name']=='kpi_weekly_engagement' and existing['schema']=='gold'
    added=next((c for c in existing['columns'] if c['column_name']=='g63_offering_week'),None)
    if added:assert added['expression']==OFFERING_WEEK
    else:
        allowed={'id','column_name','type','advanced_data_type','verbose_name','description','expression','extra','filterable','groupby','is_active','is_dttm','python_date_format','uuid'}
        columns=[{k:v for k,v in c.items() if k in allowed} for c in existing['columns']]
        columns.append({'column_name':'g63_offering_week','type':'VARCHAR','expression':OFFERING_WEEK,'verbose_name':'Học phần / Đợt mở / Tuần','description':MARKER+'; relative week label, never calendar time','groupby':True,'filterable':True,'is_active':True,'is_dttm':False})
        action('PUT','/api/v1/dataset/'+str(dataset_ids[1]),{'columns':columns})
    dashboards=[d for d in a.list('dashboard') if d.get('slug')==SLUG or d.get('dashboard_title')==TITLE]
    assert len(dashboards)<=1,'Dashboard collision; no duplicate creation'
    did=dashboards[0]['id'] if dashboards else action('POST','/api/v1/dashboard/',{'dashboard_title':TITLE,'slug':SLUG,'published':False})['id']
    existing_charts=a.list('chart');chart_ids={};forms={}
    for original in CHARTS:
        c={**original,'dataset':dataset_ids[original['dataset']]}
        found=[x for x in existing_charts if str(x.get('uuid'))==identity(c['key']) or x['slice_name']==c['name']]
        assert len(found)<=1,'Chart collision'
        if found:
            detail=a.call('GET','/api/v1/chart/'+str(found[0]['id']))['result'];assert MARKER in (detail.get('description') or ''),'Unowned chart; no overwrite'
        form=params(c)
        payload={'slice_name':c['name'],'description':MARKER+' | '+c['key']+' | G4/G5 contract; relative weeks. Non-additive metrics require one course/presentation/week per result group.','viz_type':c['viz'],'datasource_id':c['dataset'],'datasource_type':'table','params':json.dumps(form,ensure_ascii=False),'query_context':json.dumps(query_context(c,form)),'query_context_generation':False,'dashboards':[did],'uuid':identity(c['key'])}
        if found:cid=found[0]['id'];action('PUT','/api/v1/chart/'+str(cid),payload)
        else:cid=action('POST','/api/v1/chart/',payload)['id']
        chart_ids[c['key']]=cid;forms[c['key']]=form
    positions={'DASHBOARD_VERSION_KEY':'v2','ROOT_ID':{'type':'ROOT','id':'ROOT_ID','children':['GRID_ID']},'GRID_ID':{'type':'GRID','id':'GRID_ID','children':[],'parents':['ROOT_ID']}}
    def row(name,children):
        rid='ROW-'+name;positions[rid]={'type':'ROW','id':rid,'parents':['ROOT_ID','GRID_ID'],'children':children,'meta':{'background':'BACKGROUND_TRANSPARENT'}};positions['GRID_ID']['children'].append(rid)
        for child in children:positions[child]['parents']=['ROOT_ID','GRID_ID',rid]
    def markdown(name,text,height=80):
        compact={'hero':136,'scope-note':80,'overview':80,'weekly':90,'participation':90,'intensity':90,'resources':106,'footer':80}
        mid='MD-'+name;positions[mid]={'type':'MARKDOWN','id':mid,'children':[],'meta':{'code':text,'width':12,'height':math.ceil(compact.get(name,height)/8)}};row('md-'+name,[mid])
    def charts(name,keys):
        children=[]
        for key in keys:
            c=next(x for x in CHARTS if x['key']==key);cid=chart_ids[key];node='CHART-'+str(cid)
            positions[node]={'type':'CHART','id':node,'children':[],'meta':{'chartId':cid,'sliceName':c['name'],'uuid':identity(key),'width':c['width'],'height':math.ceil((130 if key=='scope' else c['height'])/8)}};children.append(node)
        row(name,children)
    markdown('hero','# Learning Analytics\n**LEARNING ANALYTICS · VERIFIED GOLD SNAPSHOT**  \n22 đợt mở học phần · 817 course-weeks · 8.613 resource-weeks · 37.342.849 lượt tương tác đủ điều kiện',130)
    markdown('scope-note','**Phạm vi khoa học:** A, E, D và các tỷ lệ không cộng dồn giữa các học phần/tuần. Chọn **1 học phần + 1 đợt mở + 1 tuần** cho thẻ KPI. Khi chọn nhiều grain, các thẻ này để trống và hiện hướng dẫn; C vẫn cộng dồn. Bộ lọc loại tài nguyên chỉ áp dụng nhóm 05.',85)
    charts('scope',['scope'])
    markdown('overview','## 01 — Tổng quan',50);charts('overview',['clicks','active','rate'])
    markdown('weekly','## 02 — Xu hướng tương tác theo tuần\nToàn bộ các tuần của phạm vi học phần/đợt mở đã chọn; **bỏ qua bộ lọc tuần**. Tuần tương đối, không phải ngày lịch.',75);charts('weekly',['weekly'])
    markdown('participation','## 03 — Tham gia học tập\nMỗi cột là một học phần–đợt mở–tuần; A + (E − A) = E. Biểu đồ bỏ qua bộ lọc tuần để giữ xu hướng, không cộng các cột thành số người duy nhất.',80);charts('participation',['participation','inactive'])
    markdown('intensity','## 04 — Cường độ hoạt động\nC/A và D/A tính từ các thành phần tại đúng một grain. Mẫu số 0 → NULL; không lấy trung bình của các tỷ lệ.',75);charts('intensity',['avg_clicks','avg_days'])
    markdown('resources','## 05 — Sử dụng tài nguyên\nC_type cộng dồn theo bộ lọc. Tỷ trọng 100 × C_type/C được hiển thị riêng cho từng học phần–đợt mở–tuần–loại tài nguyên, mẫu số là C của **tất cả loại tài nguyên** trong grain đó.',85);charts('resources',['resource_clicks','resource_share'])
    markdown('footer','**Ký hiệu:** C lượt tương tác đủ điều kiện · A sinh viên hoạt động · E sinh viên đủ điều kiện · D ngày–sinh viên hoạt động. Các bộ lọc khác không thay đổi hợp đồng KPI. Không hiển thị định danh sinh viên. Nguồn: Gold snapshot chỉ đọc, đã kiểm định G4/G5.',85)
    ids=list(chart_ids.values());resource_ids=[chart_ids[c['key']] for c in CHARTS if c.get('resource')];trend_ids=[chart_ids[c['key']] for c in CHARTS if c.get('ignore_week')]
    filters=[]
    for key,name,col,dataset,default,parents,excluded in [('module','Học phần','code_module',1,['AAA'],[],[]),('presentation','Đợt mở học phần','code_presentation',1,['2013J'],['NATIVE_FILTER-module'],[]),('week','Tuần tương đối','week_number',1,[1],['NATIVE_FILTER-module','NATIVE_FILTER-presentation'],trend_ids),('resource','Loại tài nguyên · nhóm 05','activity_type',2,None,['NATIVE_FILTER-module','NATIVE_FILTER-presentation'],[i for i in ids if i not in resource_ids])]:
        f={'id':'NATIVE_FILTER-'+key,'name':name,'filterType':'filter_select','type':'NATIVE_FILTER','targets':[{'datasetId':dataset_ids[dataset],'column':{'name':col}}],'controlValues':{'multiSelect':True,'enableEmptyFilter':False,'defaultToFirstItem':False,'inverseSelection':False,'searchAllOptions':False},'cascadeParentIds':parents,'scope':{'rootPath':['ROOT_ID'],'excluded':excluded},'chartsInScope':[i for i in ids if i not in excluded],'tabsInScope':[],'defaultDataMask':{'extraFormData':{'filters':[{'col':col,'op':'IN','val':default}]} if default else {},'filterState':{'value':default} if default else {}}}
        filters.append(f)
    colors={LABELS['clicks']:'#2563EB',LABELS['active']:'#14B8A6',LABELS['inactive']:'#CBD5E1',LABELS['resource_clicks']:'#0EA5E9','AAA, 2013J':'#2563EB'}
    metadata={'native_filter_configuration':filters,'cross_filters_enabled':False,'color_scheme':'supersetColors','label_colors':colors,'refresh_frequency':0,'expanded_slices':{},'filter_bar_orientation':'HORIZONTAL','show_chart_timestamps':False,'chart_configuration':{},'global_chart_configuration':{'scope':{'rootPath':['ROOT_ID'],'excluded':ids},'chartsInScope':[]}}
    css=(ROOT/'dashboard.css').read_text()
    action('PUT','/api/v1/dashboard/'+str(did),{'dashboard_title':TITLE,'slug':SLUG,'position_json':json.dumps(positions,ensure_ascii=False),'css':css,'json_metadata':json.dumps(metadata,ensure_ascii=False),'published':True})
    manifest={'status':'DASHBOARD_CREATED_VALIDATION_PENDING','dashboard_id':did,'dashboard_url':'http://127.0.0.1:18088/superset/dashboard/'+SLUG+'/','datasets':list(dataset_ids.values()),'charts':chart_ids,'filters':filters,'bootstrap_actions':journal,'g63_pass':False}
    (output/'dashboard-manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8');save('BOOTSTRAP_PASS');print(json.dumps({'status':manifest['status'],'dashboard_id':did,'charts':chart_ids,'datasets':[1,2]}));return manifest
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--url',default='http://127.0.0.1:18088');parser.add_argument('--login-file',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();client=SupersetAPI(CHECKPOINT if not args.login_file else None,base_url=args.url,login_file=args.login_file)
    main(client,args.output)
