"""Version comparisons using source documents; no inference from metadata alone."""
import difflib, re, io, json, time

def versions(data):
    return sorted({str(x['doc_id']):x for x in data['bill'].get('texts',[]) if x.get('doc_id')}.values(),key=lambda x:(x.get('date') or '',int(x['doc_id'])))

def label(x):
    return f"{x.get('type') or 'Version'} | {x.get('date') if x.get('date') not in (None,'','0000-00-00') else 'Date unavailable'} | document {x['doc_id']}"

def differences(a,b):
    # Preserve punctuation and case; ignore whitespace-only PDF extraction differences.
    a,b=a.split(),b.split()
    return [{'id':i+1,'operation':op,'earlier':' '.join(a[max(0,j-12):min(len(a),k+12)]),'later':' '.join(b[max(0,l-12):min(len(b),m+12)]),'removed':' '.join(a[j:k]),'added':' '.join(b[l:m])} for i,(op,j,k,l,m) in enumerate(x for x in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if x[0]!='equal')]

def evidence_batches(changes, limit=18000):
    batch=[]; size=0
    for x in changes:
        # Split very large replacement spans without dropping either side.
        fields=('earlier','later')
        step=1000
        n=max(1,max((len(x[k])+step-1)//step for k in fields))
        for i in range(n):
            item={'id':x['id'],'operation':x['operation'],'part':i+1,'parts':n,'section':x.get('section'),'nrs':x.get('nrs'),**{k:x[k][i*step:(i+1)*step] for k in fields}}
            cost=len(json.dumps(item,ensure_ascii=True))+2
            if batch and size+cost>limit:
                yield batch;batch=[];size=0
            batch.append(item);size+=cost
    if batch:yield batch

def amendment_tab(st,bills,cached,detail,ai,secret,render,context):
    st.header('Amendment and version tracking')
    st.caption('Compares published bill documents, not pending amendment proposals. Extracted text may omit formatting or strikeouts. Verify against original PDFs.')
    if not bills:return
    bill=st.selectbox('Bill for amendment analysis',bills,format_func=lambda x:f"{x['number']} — {x['title']}",key='amend_bill')
    bid=str(bill['bill_id'])
    if st.button('Refresh bill version history',disabled=not secret('LEGISCAN_API_KEY')):
        try:
            data,t,stale=cached('getBill',{'id':int(bid)},0,force=True,hash_value=bill.get('change_hash'))
            st.session_state.amend_versions=(bid,versions(data),stale)
        except Exception:st.error('Version history retrieval failed.')
    saved=st.session_state.get('amend_versions')
    if not saved or saved[0]!=bid:return
    docs=saved[1]
    if saved[2]:st.warning('Using cached version history after refresh failure.')
    st.dataframe([{'Version':label(x),'Source':x.get('state_link') or x.get('url','')} for x in docs],hide_index=True)
    if len(docs)<2:st.info('Fewer than two published versions available.');return
    st.caption('Default ordering uses document date and ID; confirm the intended earlier and later versions.')
    c,d=st.columns(2)
    a=c.selectbox('Earlier version',docs,format_func=label,key='amend_a_'+bid)
    b=d.selectbox('Later version',docs,index=len(docs)-1,format_func=label,key='amend_b_'+bid)
    sig=(bid,a['doc_id'],b['doc_id'])
    if st.button('Compare selected versions',disabled=a==b):
        st.session_state.pop('amend_result',None)
        st.session_state.pop('amend_batch_state',None)
        try:
            _,at,ad,old=detail(bill,a['doc_id']);_,bt,bd,old2=detail(bill,b['doc_id'])
            if not at.strip() or not bt.strip():raise ValueError('Missing extractable text')
            from statutory_tools import compare
            changes,audit=compare(at,bt)
            st.session_state.amend_audit=(sig,audit,at,bt)
            st.session_state.amend_result=(sig,ad,bd,changes,old or old2,None)
        except Exception as e:st.error('Comparison failed: '+(str(e) if isinstance(e,ValueError) else type(e).__name__))
    result=st.session_state.get('amend_result')
    if not result or result[0]!=sig:return
    _,ad,bd,changes,old,report=result
    st.caption(ad+' → '+bd)
    if old:st.warning('Cached source fallback used.')
    st.metric('Candidate section changes',len(changes))
    audit=st.session_state.get('amend_audit')
    if audit and audit[0]==sig:
        st.caption(f"Parsed blocks: {audit[1]['earlier_sections']} earlier / {audit[1]['later_sections']} later. Alignment is heuristic.")
        st.download_button('Download original extracted text and normalization audit (JSON)',json.dumps({'audit':audit[1],'earlier':audit[2],'later':audit[3]},ensure_ascii=False,indent=2),f"{bill['number']}-source-audit.json")
    if not changes:st.info('No differences in extracted words; formatting changes may still exist.');return
    include_preamble=st.checkbox('Include preamble changes in AI analysis',value=False,key='amend_preamble')
    selected=[x for x in changes if include_preamble or x.get('category')!='preamble_review']
    batches=list(evidence_batches(selected))
    st.caption(f'{len(changes)-len(selected)} preamble groups excluded from AI only; retained in evidence.')
    st.caption(f'{len(batches)} AI evidence batches; all extracted changes remain available below.')
    state=st.session_state.get('amend_batch_state')
    if not state or state['sig']!=sig or state['changes']!=selected:
        report=None
        state={'sig':sig,'changes':selected,'done':{},'errors':{}}
        st.session_state.amend_batch_state=state
    if st.button('Analyze Reno implications / retry incomplete analysis',disabled=not batches or not secret('OPENAI_API_KEY')):
        bar=st.progress(len(state['done'])/len(batches))
        for i,batch in enumerate(batches):
            if i in state['done']:continue
            try:
                out=ai(context+' Analyze these paired section fragments; earlier and later are full candidate section text, not necessarily wholly removed or added. Identify actual differences. Unmatched sections may reflect alignment uncertainty. Cite change IDs and part numbers. Distinguish extraction artifacts, conditional authority, mandates and unknown fiscal effects. Return JSON with summary, statutory_changes, Reno_impacts, revenue, expenditure, mandates, departments, fiscal_note_reassessment, follow_up, uncertainties. Do not invent amounts or section numbers.',{'bill':bill['number'],'earlier':ad,'later':bd,'changes':batch})
                if not isinstance(out,dict) or not out:raise ValueError('Empty batch report')
                state['done'][i]=out;state['errors'].pop(i,None)
            except Exception as e:
                state['errors'][i]=type(e).__name__
                if getattr(e,'status_code',None) in (400,401,403,429):break
            bar.progress(len(state['done'])/len(batches))
        report={'coverage':f"{len(state['done'])}/{len(batches)} batches completed",'batch_findings':[{'batch':i+1,**v} for i,v in sorted(state['done'].items())]}
        if len(state['done'])==len(batches):
            try:
                # Hierarchical synthesis keeps requests bounded even for large bills.
                nodes=[{'batch':i+1,'findings':v} for i,v in sorted(state['done'].items())]
                while len(nodes)>1:
                    next_nodes=[]
                    for j in range(0,len(nodes),2):
                        group=nodes[j:j+2]
                        if len(group)==1:next_nodes.extend(group);continue
                        next_nodes.append(ai(context+' Consolidate these amendment findings, preserve change IDs, conflicting findings and uncertainties. Return concise JSON (under 3000 words) with summary, statutory_changes, Reno_impacts, revenue, expenditure, mandates, departments, fiscal_note_reassessment, follow_up, uncertainties.',{'findings':group}))
                    nodes=next_nodes
                report['consolidated_findings']=nodes[0].get('findings',nodes[0])
            except Exception as e:report['synthesis_error']=type(e).__name__
        st.session_state.amend_result=(sig,ad,bd,changes,old,report)
    st.caption(f"AI batches completed: {len(state['done'])}/{len(batches)}")
    if state['errors']:st.warning('Incomplete analysis. Failed batches: '+', '.join(str(i+1) for i in sorted(state['errors'])))
    if report and state['done']:render(report)
    with st.expander('Side-by-side extracted text changes',expanded=False):
        page=st.number_input('Evidence page',min_value=1,max_value=max(1,(len(changes)+19)//20),value=1,step=1,key='amend_page_'+str(sig))
        for x in changes[(page-1)*20:page*20]:
            st.write(f"Change {x['id']} — {x['operation']} — {x.get('section','')}")
            c,d=st.columns(2);c.text(x['earlier']);d.text(x['later'])
            c.caption('Earlier section text');d.caption('Later section text')
    st.download_button('Download change evidence (JSON)',json.dumps(changes,ensure_ascii=False,indent=2),f"{bill['number']}-changes.json")
    from docx import Document
    doc=Document();doc.add_heading(bill['number']+' — Amendment comparison',0);doc.add_paragraph(ad+' → '+bd);doc.add_paragraph('Preliminary research. Verify original documents. LegiScan CC BY 4.0. '+('Cached fallback used.' if old else ''))
    if report:
        for k,v in report.items():doc.add_heading(k.replace('_',' ').title(),1);doc.add_paragraph(v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,indent=2))
    for x in changes:
        doc.add_heading(f"Change {x['id']}",2);doc.add_paragraph('Earlier: '+x['earlier']);doc.add_paragraph('Later: '+x['later']);doc.add_paragraph('Section alignment: '+x.get('section',''))
    buf=io.BytesIO();doc.save(buf);st.download_button('Download amendment report (Word)',buf.getvalue(),f"{bill['number']}-amendments.docx")

def watch_panel(st,watched,cached,db):
    st.subheader('Watched bill version changes')
    st.caption('Manual check across watched sessions. First successful check establishes a baseline; new document IDs are not necessarily amendments.')
    if not watched:return
    if st.button('Check watched bills for new versions'):
        rows=[]
        for bid,session,number,title in watched:
            try:
                data,_,stale=cached('getBill',{'id':int(bid)},0,force=True)
                if stale:raise RuntimeError('Cached fallback')
                docs=versions(data); ids=[str(x['doc_id']) for x in docs];key='version-watch:'+str(bid)
                with db() as c:
                    prev=c.execute('SELECT v FROM cache WHERE k=?',(key,)).fetchone()
                    prior=set(json.loads(prev[0])) if prev else set()
                    new=[label(x) for x in docs if str(x['doc_id']) not in prior] if prev else []
                    c.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',(key,time.time(),json.dumps(sorted(prior|set(ids)))))
                rows.append({'Session':session,'Bill':number,'Status':'New documents' if new else ('No new documents' if prev else 'Baseline established'),'Documents':'\n'.join(new)})
            except Exception:rows.append({'Session':session,'Bill':number,'Status':'Check failed; baseline unchanged','Documents':''})
        st.session_state.version_watch_results=rows
    if st.session_state.get('version_watch_results'):st.dataframe(st.session_state.version_watch_results,hide_index=True)
