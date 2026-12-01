import hashlib
import hmac
import json
import os
import re
import socket
import socketserver
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from agent import Refusal
from reme_handler import handle

credentials = Path(os.environ["CREDENTIALS_DIRECTORY"])
secret = (credentials / "mio-yuexi.key").read_bytes().strip()
credential = (credentials / "mcp-auth.key").read_text().strip()
database = Path(os.environ["STATE_DIRECTORY"]) / "tasks.db"
if not credential or len(secret) < 32:
    raise SystemExit("Yuexi authentication unavailable")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        sig = self.headers.get("x-mio-yuexi-signature", "")
        nonce = self.headers.get("x-mio-yuexi-nonce", "")
        if self.path != "/yuexi" or not re.fullmatch(r"[a-f0-9-]{36}",nonce):
            self.send_error(400)
            return
        try:
            length = int(self.headers.get("content-length", "0"))
            if not 1 <= length <= 8192 or self.headers.get("transfer-encoding"):
                raise ValueError()
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError()
            answer = handle(raw,sig,secret,database,credential)
        except Refusal as error:
            status = str(error)
            if status not in {"rate_limit","daily_limit","request_key_conflict","conversation_busy"}:
                self.send_error(403)
                return
            answer = {"state":status,"answer":None}
        except (ValueError, UnicodeError):
            self.send_error(400)
            return
        except Exception:
            self.send_error(503)
            return
        body=json.dumps(answer,ensure_ascii=False,separators=(",",":")).encode()
        signature=hmac.new(secret,("mio-yuexi-reply-v1\n"+nonce+"\n").encode()+body,hashlib.sha256).hexdigest()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("x-mio-yuexi-response",signature)
        self.end_headers()
        self.wfile.write(body)


class Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        connection,address=super().get_request()
        connection.settimeout(16)
        return connection,address


from idle_clock import start as start_idle_clock
start_idle_clock(secret)

if int(os.environ.get("LISTEN_FDS","0")) != 1:
    raise SystemExit("Yuexi systemd socket unavailable")
with Server("/run/mio-yuexi.sock",Handler,bind_and_activate=False) as server:
    server.socket.close()
    server.socket=socket.socket(fileno=3)
    if os.environ.get("MIO_YUEXI_DELEGATED_TASKS") == "1":
        from delegated_scheduler import start as start_delegated_scheduler
        start_delegated_scheduler(credential)
    server.serve_forever()
