"""Heartbeat in the existing bridge process; Sites alone issues owner permits."""
import hashlib, hmac, json, os, threading, time, urllib.request, uuid
from pathlib import Path

URL = 'https://mio-core-control.xuren-qib.chatgpt.site/api/control/poll'
_started = False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def start(shared_secret):
    global _started
    if os.environ.get('MIO_YUEXI_IDLE_CLOCK_ENABLED') != '1':
        return
    access = Path(os.environ.get('CREDENTIALS_DIRECTORY', '/nonexistent')) / 'site-clock-access'
    if _started or not access.is_file():
        return
    _started = True
    def clock():
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        while True:
            try:
                payload={'protocol':'yuexi-idle-clock-v1','timestamp':int(time.time()),'nonce':str(uuid.uuid4())}
                raw=json.dumps(payload,separators=(',',':')).encode()
                key=shared_secret.encode() if isinstance(shared_secret,str) else shared_secret
                signature=hmac.new(key,b'mio-yuexi-idle-clock-v1\n'+raw,hashlib.sha256).hexdigest()
                request=urllib.request.Request(URL,data=raw,method='POST',headers={
                    'Content-Type':'application/json','x-mio-yuexi-clock':signature,
                    'OAI-Sites-Authorization':'Bearer '+access.read_text().strip()})
                with opener.open(request,timeout=12) as response:
                    body=response.read(1025)
                    stamp=response.headers.get('x-mio-yuexi-clock-reply','')
                    if response.geturl()!=URL or len(body)>1024:raise ValueError('clock response')
                expected=hmac.new(key,b'mio-yuexi-idle-clock-reply-v1\n'+body,hashlib.sha256).hexdigest()
                reply=json.loads(body)
                if not hmac.compare_digest(expected,stamp) or reply!={'accepted':True,'nonce':payload['nonce']}:
                    raise ValueError('clock acknowledgement')
            except Exception as error:
                print('Yuexi idle clock: '+type(error).__name__+' '+str(getattr(error,'code',''))+' '+str(getattr(error,'headers',{}).get('server',''))+' '+str(getattr(error,'headers',{}).get('cf-mitigated','')),flush=True)
            # No model or task retries here; existing admission/budgets decide each tick.
            time.sleep(60)
    threading.Thread(target=clock,name='yuexi-idle-clock',daemon=True).start()
