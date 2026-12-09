"""Official Superset API over the accepted localhost SSH tunnel. Never log secrets."""
import http.cookiejar,json,urllib.request,urllib.error
from urllib.parse import urlsplit
from pathlib import Path
BASE='http://127.0.0.1:18088'

class SupersetAPI:
    def __init__(self,checkpoint=None,*,base_url=BASE,login_file=None):
        parsed=urlsplit(base_url)
        if parsed.hostname not in ('127.0.0.1','localhost') or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('','/'):
            raise ValueError('Use a localhost SSH-tunnel URL without embedded credentials')
        if parsed.scheme not in ('http','https'):raise ValueError('Expected HTTP(S) tunnel URL')
        self.base=base_url.rstrip('/')
        if login_file is None:
            accepted=json.loads(Path(checkpoint).read_bytes())
            assert accepted['status']=='G62_PASS'
            login_file=accepted['login_file']
        login=json.loads(Path(login_file).read_bytes())
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.token=None;self.csrf=None
        self.token=self.call('POST','/api/v1/security/login',{'username':login['username'],'password':login['password'],'provider':'db','refresh':False})['access_token']
        self.csrf=self.call('GET','/api/v1/security/csrf_token/')['result']
    def call(self,method,path,data=None,binary=False):
        headers={'Accept':'application/json','Referer':self.base+'/'}
        if self.token:headers['Authorization']='Bearer '+self.token
        if self.csrf:headers['X-CSRFToken']=self.csrf
        if data is not None:headers['Content-Type']='application/json'
        request=urllib.request.Request(self.base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
        try:
            with self.opener.open(request,timeout=90) as response:raw=response.read()
        except urllib.error.HTTPError as e:
            # API error bodies contain schema details, not request credentials; login is never echoed.
            body=e.read()
            if 'security/login' in path:raise RuntimeError('Superset authentication failed; values suppressed') from None
            raise RuntimeError('API '+method+' '+path.split('?')[0]+' HTTP '+str(e.code)+': '+body.decode(errors='replace')[:2000]) from None
        return raw if binary else json.loads(raw)
    def list(self,kind):
        from urllib.parse import quote
        return self.call('GET','/api/v1/'+kind+'/?q='+quote(json.dumps({'page_size':100})))['result']

CHECKPOINT=None
