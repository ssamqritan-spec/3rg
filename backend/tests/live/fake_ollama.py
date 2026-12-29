import json, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s): s.send_response(200); s.end_headers(); s.wfile.write(b'{}')
    def do_POST(s):
        b=json.loads(s.rfile.read(int(s.headers['content-length']))); last=b['messages'][-1]['content']
        s.send_response(200); s.end_headers()
        n=10 if "slow" in last else 2
        for i in range(n):
            s.wfile.write((json.dumps({"message":{"content":f"[re:{last[:20]}:{i}]"},"done":i==n-1})+"\n").encode()); s.wfile.flush()
            if 'slow' in last: time.sleep(0.3)
ThreadingHTTPServer(('127.0.0.1',11999),H).serve_forever()
