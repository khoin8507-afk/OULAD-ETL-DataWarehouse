"""G4/G5 KPI contract at explicit course/presentation/week grain."""
import uuid
TITLE='OULAD Learning Analytics Dashboard'
SLUG='oulad-learning-analytics'
MARKER='oulad-g63-managed-v1'
GUARD='COUNT(DISTINCT (course_key, week_index)) = 1'
def one(expression):return 'CASE WHEN '+GUARD+' THEN '+expression+' ELSE NULL END'
SQL={
 'clicks':'SUM(total_clicks)',
 'active':one('MAX(active_students)'),
 'rate':one('100.0 * MAX(active_students) / NULLIF(MAX(eligible_students), 0)'),
 'avg_clicks':one('1.0 * MAX(total_clicks) / NULLIF(MAX(active_students), 0)'),
 'avg_days':one('1.0 * MAX(active_student_days) / NULLIF(MAX(active_students), 0)'),
 'inactive':one('MAX(eligible_students) - MAX(active_students)'),
 'resource_clicks':'SUM(resource_clicks)',
 'resource_share':one('100.0 * MAX(resource_clicks) / NULLIF(MAX(total_clicks), 0)'),
 'scope':"CASE WHEN "+GUARD+" THEN MAX(code_module) || ' / ' || MAX(code_presentation) || ' / Tuần ' || CAST(MAX(week_number) AS VARCHAR) ELSE 'CHỌN 1 HỌC PHẦN · 1 ĐỢT MỞ · 1 TUẦN — KPI không cộng dồn sẽ để trống' END"
}
LABELS={'clicks':'Total Clicks','active':'Active Students','rate':'Active Student Rate (%)','avg_clicks':'Avg Clicks / Active Student','avg_days':'Avg Active Days / Active Student','inactive':'Inactive Students','resource_clicks':'Resource Clicks','resource_share':'Resource Share (%)','scope':'Phạm vi KPI không cộng dồn'}
FORMATS={'clicks':',.0f','active':',.0f','rate':'.2f','avg_clicks':'.2f','avg_days':'.2f','inactive':',.0f','resource_clicks':',.0f','resource_share':'.2f'}
OFFERING_WEEK="code_module || ' / ' || code_presentation || ' · W' || LPAD(CAST(week_number AS VARCHAR), 2, '0')"
def metric(key):return {'expressionType':'SQL','sqlExpression':SQL[key],'label':LABELS[key],'hasCustomLabel':True,'optionName':'g63_'+key}
def identity(name):return str(uuid.uuid5(uuid.NAMESPACE_URL,'https://oulad.invalid/g63/'+name))

CHARTS=[
 {'key':'scope','name':'Phạm vi KPI • Course / Presentation / Week','dataset':1,'viz':'table','metrics':['scope'],'width':12,'height':100},
 {'key':'clicks','name':'Total Clicks · lượt','dataset':1,'viz':'big_number_total','metrics':['clicks'],'width':4,'height':180},
 {'key':'active','name':'Active Students · người trong một grain','dataset':1,'viz':'big_number_total','metrics':['active'],'width':4,'height':180},
 {'key':'rate','name':'Active Student Rate · %','dataset':1,'viz':'big_number_total','metrics':['rate'],'width':4,'height':180},
 {'key':'weekly','name':'Xu hướng tương tác theo tuần tương đối','dataset':1,'viz':'echarts_timeseries_line','metrics':['clicks'],'x':'week_number','groupby':['code_module','code_presentation'],'width':12,'height':320,'ignore_week':True},
 {'key':'participation','name':'Tham gia / Không tham gia · từng học phần–đợt mở–tuần','dataset':1,'viz':'echarts_timeseries_bar','metrics':['active','inactive'],'x':'g63_offering_week','groupby':[],'stack':True,'width':8,'height':330,'ignore_week':True},
 {'key':'inactive','name':'Inactive Students · E − A','dataset':1,'viz':'big_number_total','metrics':['inactive'],'width':4,'height':330},
 {'key':'avg_clicks','name':'Average Clicks per Active Student','dataset':1,'viz':'big_number_total','metrics':['avg_clicks'],'width':6,'height':190},
 {'key':'avg_days','name':'Average Active Days · ngày/người','dataset':1,'viz':'big_number_total','metrics':['avg_days'],'width':6,'height':190},
 {'key':'resource_clicks','name':'Resource Engagement · lượt theo loại tài nguyên','dataset':2,'viz':'echarts_timeseries_bar','metrics':['resource_clicks'],'x':'activity_type','groupby':[],'orientation':'horizontal','width':6,'height':400,'resource':True},
 {'key':'resource_share','name':'Resource Engagement · tỷ trọng đúng grain (%)','dataset':2,'viz':'table','metrics':['resource_clicks','resource_share'],'groupby':['code_module','code_presentation','week_number','activity_type'],'width':6,'height':400,'resource':True}
]

def params(c):
    result={'datasource':str(c['dataset'])+'__table','viz_type':c['viz'],'adhoc_filters':[],'time_range':'No filter','row_limit':10000,'color_scheme':'supersetColors','show_legend':True,'legendType':'scroll','legendOrientation':'top','emit_filter':False,'rich_tooltip':True,'tooltipTimeFormat':'','annotation_layers':[]}
    ms=[metric(k) for k in c['metrics']]
    if c['viz']=='big_number_total':result.update(metric=ms[0],y_axis_format=FORMATS[c['metrics'][0]],header_font_size=0.34,subheader_font_size=0.12,subheader='Một học phần · đợt mở · tuần' if c['key']!='clicks' else 'Cộng dồn đúng phạm vi lọc',force_timestamp_formatting=False)
    elif c['viz']=='table':result.update(query_mode='aggregate',groupby=c.get('groupby',[]),metrics=ms,all_columns=[],percent_metrics=[],include_search=False,page_length=10,show_cell_bars=c['key']!='scope',table_timestamp_format='',order_desc=False,column_config={LABELS[k]:{'d3NumberFormat':FORMATS[k]} for k in c['metrics'] if k in FORMATS})
    else:result.update(x_axis=c['x'],metrics=ms,groupby=c.get('groupby',[]),x_axis_sort_asc=True,order_desc=False,show_value=False,stack=c.get('stack',False),orientation=c.get('orientation','vertical'),y_axis_format=FORMATS[c['metrics'][0]],x_axis_title='Tuần tương đối' if c['key']=='weekly' else ('Loại tài nguyên' if c.get('resource') else 'Học phần / đợt mở / tuần'),x_axis_label_rotation=35 if c['key']=='participation' else 0,markerEnabled=False,area=c['key']=='weekly',opacity=0.12,logAxis=False,truncateYAxis=False)
    if c['viz'] not in ('table','big_number_total'):
        result['x_axis_title']=''
    if c['key']=='scope':result['page_length']=0
    return result

def query_context(c,form,filters=None):
    columns=([c['x']] if c.get('x') else [])+c.get('groupby',[])
    q={'filters':filters or [],'extras':{'having':'','where':''},'applied_time_extras':{},'columns':columns,'metrics':[metric(k) for k in c['metrics']],'orderby':[], 'annotation_layers':[],'row_limit':10000,'series_limit':0,'order_desc':False,'url_params':{},'custom_params':{},'custom_form_data':{}}
    if c.get('x'):q['orderby']=[[c['x'],True]]
    return {'datasource':{'id':c['dataset'],'type':'table'},'force':True,'queries':[q],'form_data':form,'result_format':'json','result_type':'full'}
