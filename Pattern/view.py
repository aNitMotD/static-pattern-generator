import json, secrets, threading, webbrowser, zlib, base64, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from pat import ROOT,menu,render,frame,W,H,struct

token=secrets.token_urlsafe(24)
busy=threading.Lock()

def preview(item):
    data=frame(item)
    def chunk(name,body):
        return struct.pack('>I',len(body))+name+body+struct.pack('>I',zlib.crc32(name+body))
    def scan(y):
        line=struct.unpack_from('<3840H',data,2*y*W)
        return b'\0'+bytes(round((v-64)*255/876) for v in line[4::8])
    raw=b''.join(scan(y) for y in range(4,H,8))
    png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',480,270,8,0,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
    return base64.b64encode(png).decode()

def revision(items):
    import hashlib
    return hashlib.sha256(repr(items).encode()).hexdigest()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,body,code=200,mime='application/json'):
        if not isinstance(body,bytes):
            body=json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.headers.get('Host')!=host or self.path!='/':
            return self.send({},404)
        self.send((ROOT/'menu.html').read_bytes().replace(b'__TOKEN__',token.encode()),200,'text/html')
    def do_POST(self):
        if (self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host
                or self.headers.get('X-Key')!=token):
            return self.send({},403)
        if not busy.acquire(False):
            return self.send({'error':'다른 작업이 진행 중입니다.'},409)
        try:
            if self.path=='/folder':
                dest=ROOT/'output'
                dest.mkdir(exist_ok=True)
                os.startfile(str(dest))
                return self.send({})
            items=menu()
            rev=revision(items)
            if self.path=='/list':
                return self.send(dict(rev=rev,items=[[n,*v,preview(v)] for n,v in items.items()]))
            if self.path!='/make' or self.headers.get('X-Rev')!=rev:
                raise ValueError('목록이 변경됐습니다. 새로고침 후 다시 선택하세요.')
            n=int(self.headers.get('X-Number','0'))
            if n not in items:
                raise ValueError('등록되지 않은 번호입니다.')
            out=render(n,items[n],int(self.headers.get('X-Seconds','3600')),self.headers.get('X-Verify')=='1')
            self.send(dict(file=out.name))
        except Exception as e:
            self.send({'error':str(e)[:500]},400)
        finally:
            busy.release()

if __name__=='__main__':
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        host='127.0.0.1:'+str(server.server_port)
        print('브라우저에서 열기   http://'+host+'   |   종료하려면 이 창을 닫으세요.',flush=True)
        webbrowser.open('http://'+host)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
