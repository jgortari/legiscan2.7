"""Conservative extraction from public NELIS committee meeting pages."""
import re
from datetime import datetime
from urllib.parse import urljoin,urlparse
import requests
from bs4 import BeautifulSoup
BASE='https://www.leg.state.nv.us/App/NELIS/REL/'
DATE=re.compile(r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+([A-Za-z]+ \d{1,2}, \d{4})')
BILL=re.compile(r'\b(?:AB|SB|ACR|SCR|AJR|SJR|AR|SR)\s*\d+\b',re.I)
def fetch(url):
    p=urlparse(url)
    if p.scheme!='https' or p.hostname!='www.leg.state.nv.us' or not re.fullmatch(r'/App/NELIS/REL/[^/]+/Committee/\d+/Meetings/?',p.path,re.I):raise ValueError('Use an official NELIS committee Meetings URL.')
    r=requests.get(url,timeout=25,allow_redirects=False);r.raise_for_status()
    if r.status_code!=200:raise RuntimeError('NELIS page unavailable')
    return parse(r.text,url)
def parse(html,url):
    soup=BeautifulSoup(html,'html.parser'); rows=[]; day=None; in_bills=False
    for line in soup.stripped_strings:
        m=DATE.search(line)
        if m:
            day=datetime.strptime(m.group(1),'%B %d, %Y').date().isoformat();in_bills=False;continue
        if re.fullmatch(r'Bills\s*\(\d+\)',line,re.I):in_bills=True;continue
        if re.match(r'^(Budgets|Work Session Documents|Exhibits|Discussion Items)',line,re.I):in_bills=False
        if day and in_bills and BILL.match(line):
            num=BILL.match(line).group().replace(' ','').upper();rows.append({'date':day,'bill':num,'record':line,'source':url})
    return rows

def panel(st,bills,session_label):
    st.subheader('Official NELIS meeting records')
    st.caption('Pilot: retrieve a public committee meeting listing. Only explicit bill entries are treated as official records. Coverage is limited to the supplied committee page.')
    default=BASE+'83rd2025/Committee/448/Meetings' if '2025' in session_label and 'special' not in session_label.lower() else ''
    url=st.text_input('Official committee Meetings URL',value=default,key='nelis_url_'+session_label)
    nums=sorted({str(b['number']) for b in bills}); num=st.selectbox('Filter official records by bill',['All bills']+nums,key='nelis_bill_'+session_label)
    if st.button('Retrieve official meeting records',disabled=not url):
        st.session_state.pop('nelis_records',None)
        try:st.session_state.nelis_records=(url,fetch(url))
        except Exception as e:st.warning('NELIS retrieval failed: '+type(e).__name__+'. Open the official page manually.')
    saved=st.session_state.get('nelis_records')
    if not saved or saved[0]!=url:return
    rows=[r for r in saved[1] if num=='All bills' or r['bill']==num]
    if not rows:st.warning('No parsed matching entries. This does not establish absence of hearings.');return
    st.dataframe(rows,hide_index=True)
    st.markdown(f'[Open official committee record]({url})')
    st.caption('Use the meeting date and committee name below to locate its recording; verify the match before analysis.')
