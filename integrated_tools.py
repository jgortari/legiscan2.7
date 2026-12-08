import json,io,hashlib

def collect(state,bid,year):
    out=[]
    def add(kind,data):out.append({'id':f'E{len(out)+1}','kind':kind,**data})
    d=state.get('detail_report')
    if d and d[0]['bill_id']==bid:add('Bill text analysis',{'document':d[1],'cached_fallback':d[2],'findings':d[3]})
    a=state.get('amend_result')
    if a and str(a[0][0])==bid and a[5]:
        r=a[5];add('Amendment analysis',{'earlier':a[1],'later':a[2],'cached_fallback':a[4],'coverage':r.get('coverage'),'findings':r.get('consolidated_findings',r.get('batch_findings'))})
    c=state.get('comparison')
    if c and c[0]['bill_id']==bid:add('Historical comparison',{'prior_bill':c[1],'documents':[c[2],c[3]],'cached_fallback':c[4],'findings':c[5]})
    for h in state.get('integrated_hearings',{}).values():
        if h['bill_id']==bid and h['session']==str(year):add('Hearing testimony',h)
    return out

COVERAGE = {'Bill text analysis':'statutory_provisions','Amendment analysis':'amendment_changes','Hearing testimony':'hearing_discussion','Historical comparison':'historical_context'}
MISSING = 'Not included in selected evidence; no conclusion can be drawn.'
def coverage(selected):
    return {k: 'Included' if any(e['kind']==k for e in selected) else 'Not included' for k in COVERAGE}
def prepare(report,selected):
    report=dict(report)
    for kind,field in COVERAGE.items():
        if coverage(selected)[kind]=='Not included':report[field]=MISSING
    if coverage(selected)['Hearing testimony']=='Not included':report['stakeholder_positions']='No hearing evidence selected. Stakeholder positions are not established unless explicitly documented in another selected source; consult original sources.'
    return report

def word_report(b,year,report,selected):
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    d=Document(); sec=d.sections[0];sec.top_margin=sec.bottom_margin=Inches(.75)
    sec.header.paragraphs[0].text='RENO LEGISLATIVE INTELLIGENCE  |  RESEARCH BRIEFING'
    normal=d.styles['Normal'];normal.font.name='Calibri';normal.font.size=Pt(11)
    d.add_heading(str(b['number'])+' — Integrated legislative briefing',0)
    d.add_paragraph(str(year)+' legislative session | '+str(b.get('title','')))
    d.add_paragraph('Preliminary AI research; not an official City position. Verify against original sources. LegiScan CC BY 4.0.')
    d.add_paragraph('Inventory last action (may be stale): '+str(b.get('last_action') or 'Unavailable'))
    d.add_heading('Evidence coverage',1)
    t=d.add_table(rows=0,cols=2);t.style='Light Shading Accent 1'
    for k,v in coverage(selected).items():
        cells=t.add_row().cells;cells[0].text=k;cells[1].text=v
    def write(v,depth=0):
        if isinstance(v,dict):
            if not v:d.add_paragraph('Not established in selected evidence.')
            for k,x in v.items():
                d.add_paragraph().add_run(str(k).replace('_',' ').capitalize()).bold=True;write(x,depth+1)
        elif isinstance(v,list):
            if not v:d.add_paragraph('Not established in selected evidence.')
            for x in v:
                if isinstance(x,(dict,list)):write(x,depth+1)
                else:d.add_paragraph(str(x),style='List Bullet')
        else:d.add_paragraph(str(v) if v is not None else 'Not established.')
    for k,v in report.items():d.add_heading(k.replace('_',' ').title(),1);write(v)
    d.add_heading('Selected source references',1)
    for e in selected:
        d.add_paragraph(e['id']+' — '+e['kind'],style='Heading 2')
        write({k:v for k,v in e.items() if k in ('document','earlier','later','documents','coverage','cached_fallback','url','video_url','session','prior_bill')})
    if b.get('url'):d.add_paragraph('LegiScan bill source: '+str(b['url']))
    d.add_paragraph('Full selected findings and briefing are available in the companion JSON export. Evidence IDs refer to selected analyses, not independently verified primary sources.')
    buf=io.BytesIO();d.save(buf);return buf.getvalue()

def integrated_tab(st,bills,year,saved_ai,secret,render,context):
    st.header('Integrated bill briefing')
    st.caption('Preliminary research. Uses explicitly selected existing analyses, not a comprehensive legislative record. Session-only evidence library.')
    if not bills:return
    b=st.selectbox('Bill for integrated briefing',bills,format_func=lambda x:str(x['number'])+' — '+str(x['title']),key='integrated_bill')
    bid=str(b['bill_id']); evidence=collect(st.session_state,bid,year)
    if not evidence:st.info('Run individual bill analysis, amendment analysis or historical comparison first. Save relevant hearings from the hearing tab.');return
    selected=[]
    for e in evidence:
        key=hashlib.sha256(json.dumps(e,sort_keys=True).encode()).hexdigest()
        if st.checkbox(e['id']+' — '+e['kind'],value=True,key='integrated_'+bid+key):selected.append(e)
        with st.expander('Inspect '+e['id']+' source findings'):render(e)
    payload={'bill':{'id':bid,'number':b['number'],'title':b['title'],'session':str(year),'inventory_status':b.get('status'),'last_action':b.get('last_action'),'source':b.get('url')},'evidence':selected,'coverage':coverage(selected)}
    sig=hashlib.sha256(json.dumps([payload,context],sort_keys=True).encode()).hexdigest()
    st.table([{'Source':k,'Coverage':v} for k,v in coverage(selected).items()]);st.caption('Inventory last action: '+str(b.get('last_action') or 'Unavailable'));size=len(json.dumps(payload,ensure_ascii=False));st.caption(f'{len(selected)} selected sources • {size:,} characters')
    if size>100000:st.warning('Selected findings exceed the briefing limit. Deselect sources; nothing is silently truncated.')
    if st.button('Generate integrated briefing',disabled=not selected or size>100000 or not secret('OPENAI_API_KEY')):
        try:
            report=saved_ai(context+" Produce a preliminary integrated legislative briefing using only selected evidence and supplied inventory metadata. Cite E IDs for each substantive finding and section or transcript IDs when supplied. Report legislative status separately, with conflicts and freshness caveats; enrollment is not enactment. If vetoed or failed, explicitly state no current legal or fiscal effects attributable to the proposal if that status remains effective; describe all proposed duties, costs, savings and grants conditionally, never as current obligations. If status unknown, do not assume enactment. Separate existing law from proposed changes and actual impacts from hypothetical ones. Distinguish City duties from county duties; do not infer local responsibility. Distinguish documented stakeholder positions from stakeholder responsibilities; no inferred support or opposition. Do not invent historical context, hearing discussion, or amendments when sources are missing. Identify uncertainty and missing coverage. Return JSON with executive_summary, legislative_status, statutory_provisions, amendment_changes, hearing_discussion, historical_context, municipal_impacts, regional_impacts, fiscal_considerations, stakeholder_positions, stakeholder_impacts, follow_up, uncertainties. Use readable strings, lists or labeled objects.",payload)
            report=prepare(report,selected)
            st.session_state.integrated_report=(sig,report)
        except Exception as e:st.error('Briefing failed: '+type(e).__name__)
    r=st.session_state.get('integrated_report')
    if r and r[0]==sig:
        render(r[1]); bundle={'inputs':payload,'briefing':r[1]}
        st.download_button('Download integrated evidence and briefing (JSON)',json.dumps(bundle,ensure_ascii=False,indent=2),b['number']+'-integrated.json')
        st.download_button('Download integrated briefing (Word)',word_report(b,year,r[1],selected),b['number']+'-integrated.docx')
