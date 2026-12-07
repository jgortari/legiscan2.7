"""Search official-channel YouTube metadata; never infer confirmed agenda membership."""
import re, html
from datetime import datetime, timezone
import requests

BASE='https://www.googleapis.com/youtube/v3/'
def get(resource,key,**params):
    r=requests.get(BASE+resource,params={'key':key,**params},timeout=30)
    if r.status_code!=200: raise RuntimeError(f'YouTube API HTTP {r.status_code}')
    return r.json()

def channel_id(key,handle):
    if re.fullmatch(r'UC[A-Za-z0-9_-]{22}',handle): return handle
    if not re.fullmatch(r'@[A-Za-z0-9_.-]+',handle): raise ValueError('Enter an official channel handle or channel ID.')
    rows=get('channels',key,part='id,snippet',forHandle=handle).get('items',[])
    if len(rows)!=1: raise ValueError('Channel not found.')
    return rows[0]['id']

def discover(key,cid,queries,year):
    results={}
    for q in queries:
        data=get('search',key,part='snippet',channelId=cid,type='video',q=q,maxResults=50,order='relevance',publishedAfter=f'{year}-01-01T00:00:00Z',publishedBefore=f'{year+1}-01-01T00:00:00Z')
        for item in data.get('items',[]):
            s=item['snippet']; v=item['id']['videoId']
            if s.get('channelId')!=cid: continue
            row=results.setdefault(v,{'video_id':v,'title':html.unescape(s['title']),'published':s.get('publishedAt',''),'description':html.unescape(s.get('description','')),'matches':[]})
            row['matches'].append(q)
    return sorted(results.values(),key=lambda x:x['published'],reverse=True)

def discovery_tab(st,bills,year,secret,watch,session_label=''):
    st.header('Legislative hearing discovery')
    from nelis_tools import panel
    panel(st,bills,session_label)
    st.divider()
    st.caption('Candidate recordings from channel metadata, not confirmed bill hearings. Publication date may differ from meeting date. Verify against NELIS agendas.')
    st.markdown('[Official Nevada legislative information (NELIS)](https://www.leg.state.nv.us/App/NELIS/REL/)')
    key=secret('YOUTUBE_API_KEY')
    if not key: st.info('Configure YOUTUBE_API_KEY in Streamlit Secrets to enable automatic search. Manual hearing URLs remain available.')
    handle=st.text_input('Official Nevada Legislature YouTube channel handle or ID',value=secret('YOUTUBE_CHANNEL_ID','@NVLeg'))
    y=st.number_input('Recording publication year',min_value=2000,max_value=2100,value=year if isinstance(year,int) else datetime.now(timezone.utc).year,key=f'discovery_year_{year}')
    mode=st.radio('Search method',['Bill number','Committee','Policy topic','Watchlist'],horizontal=True)
    queries=[]
    if mode=='Bill number':
        nums=[str(b['number']) for b in bills]; num=st.selectbox('Bill',nums) if nums else st.text_input('Bill number')
        if num:
            m=re.fullmatch(r'(AB|SB)\s*(\d+)',num,re.I)
            queries=[f'{m[1]}{m[2]}',f'{m[1]} {m[2]}'] if m else [num]
    elif mode=='Watchlist':
        queries=st.multiselect('Watched bills in selected session',watch,max_selections=5)
    else:
        q=st.text_input('Committee name or policy topic'); queries=[q.strip()] if q.strip() else []
    sig=(str(year),int(y),handle,tuple(queries))
    if st.button('Discover hearings',disabled=not key or not queries):
        st.session_state.pop('discovery_results',None)
        try:
            cid=channel_id(key,handle.strip()); rows=discover(key,cid,queries,int(y)); st.session_state.discovery_results=(sig,rows,cid)
        except Exception as e: st.error(str(e) if isinstance(e,(RuntimeError,ValueError)) else 'Discovery request failed.')
    saved=st.session_state.get('discovery_results')
    if not saved or saved[0]!=sig:return
    rows=saved[1]; st.caption(f'{len(rows)} candidates • channel {saved[2]} • up to 50 results per search term; not exhaustive')
    if not rows:st.info('No metadata matches. Try the committee name or check NELIS.');return
    for r in rows:
        with st.expander(r['title']+' — '+r['published'][:10]):
            st.write(r['description']); st.caption('Search terms: '+', '.join(r['matches']))
            url='https://www.youtube.com/watch?v='+r['video_id']; st.markdown(f'[Open recording]({url})')
            if st.button('Send to hearing analysis',key='send_'+r['video_id']):
                st.session_state['hearing_discovery_pending']=(url,r['title']);st.rerun()
