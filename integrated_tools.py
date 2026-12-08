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
    payload={'bill':{'id':bid,'number':b['number'],'title':b['title'],'session':str(year)},'evidence':selected}
    sig=hashlib.sha256(json.dumps([payload,context],sort_keys=True).encode()).hexdigest()
    size=len(json.dumps(payload,ensure_ascii=False));st.caption(f'{len(selected)} selected sources • {size:,} characters')
    if size>100000:st.warning('Selected findings exceed the briefing limit. Deselect sources; nothing is silently truncated.')
    if st.button('Generate integrated briefing',disabled=not selected or size>100000 or not secret('OPENAI_API_KEY')):
        try:
            report=saved_ai(context+' Produce a preliminary integrated legislative briefing. Use only selected evidence. Cite E identifiers and underlying section or transcript IDs where supplied. Distinguish bill versions, proposed testimony, historical analogues, direct City impacts and county or regional impacts. Do not infer adoption from testimony or enrollment. Explicitly identify missing coverage, conflicting evidence and unverified claims. Return JSON with executive_summary, statutory_provisions, amendment_changes, hearing_discussion, historical_context, municipal_impacts, regional_impacts, fiscal_considerations, stakeholder_positions, follow_up, uncertainties.',payload)
            st.session_state.integrated_report=(sig,report)
        except Exception as e:st.error('Briefing failed: '+type(e).__name__)
    r=st.session_state.get('integrated_report')
    if r and r[0]==sig:
        render(r[1]); bundle={'inputs':payload,'briefing':r[1]}
        st.download_button('Download integrated evidence and briefing (JSON)',json.dumps(bundle,ensure_ascii=False,indent=2),b['number']+'-integrated.json')
        from docx import Document
        d=Document();d.add_heading(b['number']+' — Integrated legislative briefing',0);d.add_paragraph('Preliminary AI research; verify against original sources. LegiScan CC BY 4.0.')
        for k,v in r[1].items():d.add_heading(k.replace('_',' ').title(),1);d.add_paragraph(v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,indent=2))
        d.add_heading('Selected evidence register',1)
        for e in selected:d.add_paragraph(json.dumps(e,ensure_ascii=False,indent=2))
        buf=io.BytesIO();d.save(buf);st.download_button('Download integrated briefing (Word)',buf.getvalue(),b['number']+'-integrated.docx')
