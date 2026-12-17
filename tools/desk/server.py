"""只在回环地址提供工作台。个人文件只能通过已认证的业务调用访问。"""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import re
import secrets
import threading
from urllib.parse import unquote, urlsplit
import webbrowser

import quality
import valuation
import supply
import events
import structure
import macro
import allocation
import monitor
import journal
import compare
from tools import source_archive
from . import archive, automation, library, pools, research, lab
from .preferences import Preferences
from casebook import VERSION
from portfolio import unique

# 工作台协议名仍用于旧链接和已保存的研究请求。只允许导入固定服务。
SERVICES = {
    "prospect216": "prospective_study",
    "blind216": "blind_study",
    "sectors216": "sector_research",
    "records216": "research_records",
    "factor216": "selection_timing",
    "global215": "company_research",
    "memory215": "memory_research",
    "sim215": "simulation_account",
    "universe215": "historical_universe",
}

LIMIT=16*1024*1024
PAGES={"prospective-study.js","blind-study.js","sectors.js","selection-timing.js","research-records.js","research-panels.css","company.js","company.css","memory.js","simulation.js","historical-universe.js","lab.js","lab.css","app.js","app.css","home.js","chart.js","reports.js","options.js",
       "macro.js","macro.css","report-tools.js","allocation.js","allocation.css","monitor.js","monitor.css","journal.js","journal.css","compare.js","compare.css",
       "structure.js","structure.css","events.js","events.css","supply.js","supply.css","valuation.js","valuation.css","automation.js","automation.css","quality.js","quality.css","pools.js","library.js","research.js","library.css","research.css","pools.css"}


class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    request_queue_size=16

    def __init__(self,root):
        self.root=root.resolve()
        self.secret=secrets.token_urlsafe(32)
        self.mutex=threading.Lock()
        self.stopped=threading.Event()
        self.preferences=Preferences(self.root)
        self.task_error=""
        self.public={s.split("  ",1)[1] for s in (self.root/"SHA256SUMS").read_text("utf8").splitlines()}
        # 部分系统的临时端口范围包含浏览器保留端口。关闭后另选，避免启动到不可打开的地址。
        for _ in range(8):
            super().__init__(("127.0.0.1",0),Handler)
            if self.server_port not in BROWSER_RESERVED:
                break
            self.server_close()
        else:
            raise OSError("未得到可用的本机工作台端口，请重新启动")
        self.host="127.0.0.1:"+str(self.server_port)
        self.url="http://"+self.host
        self.entry=self.url+"/#start="+self.secret

    def dispatch(self,action,obj):
        if not isinstance(obj,dict) or type(obj.get("demo")) is not bool:
            raise ValueError("需要明确选择模拟或个人研究。")
        # 执行期间照常查看计划、读日志、停用后续任务，避免等待耗时的备份或来源检查。
        if action in ("automation.pause","automation.stop","automation.list","automation.preview"):
            result=automation.handle(action,obj,self.root)
            if action=="automation.list" and not obj["demo"] and self.task_error:
                result["warning"]=self.task_error
            return result
        if action=="desk.state":
            return archive.handle(action,obj,self.root)
        if action=="system.stop":
            if obj.get("confirmed") is not True:
                raise ValueError("请确认关闭工作台。")
            self.stopped.set()
            threading.Thread(target=self.shutdown,daemon=True).start()
            return dict(closed=True)
        with self.mutex:
            service = action.partition(".")[0]
            if action=="universe215.review":
                from tools import delisting_checks
                result=delisting_checks.published(self.root)
                return dict(document=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
            if service in SERVICES:
                from importlib import import_module
                return import_module(SERVICES[service]).dispatch(self.root, action, obj)
            if action.startswith("vault."):
                return source_archive.handle(action,obj,self.root)
            if action.startswith("automation."):
                return automation.handle(action,obj,self.root)
            if action in ("settings.start","settings.preview","settings.stop"):
                raise ValueError("请移步自动化中心，重新预览并确认计划。")
            if action.startswith("settings."):
                return self.preferences.handle(action,obj)
            module={"lab":lab,"desk":archive,"quality":quality,"valuation":valuation,"supply":supply,"events":events,
                    "structure":structure,"macro":macro,"allocation":allocation,"monitor":monitor,"journal":journal,"compare":compare,
                    "pool":pools,"research":research,"library":library}.get(action.partition(".")[0])
            if not module:
                raise ValueError("不支持的操作。")
            return module.handle(action,obj,self.root)

    def clock(self):
        while not self.stopped.is_set():
            with self.mutex:
                try:
                    automation.tick(self.root, stopped=self.stopped)
                    import company_tasks
                    company_tasks.tick(self.root, stopped=self.stopped)
                    if not self.stopped.is_set():
                        import prospective_study
                        prospective_study.tick(self.root)
                    self.task_error=""
                except Exception as exc:
                    self.task_error="本机计划检查异常，请核实配置或备份。错误类型 "+type(exc).__name__
            self.stopped.wait(30)

    def server_close(self):
        self.stopped.set()
        super().server_close()


BROWSER_RESERVED = {2049,3659,4045,5060,5061,6000,6566,6665,6666,6667,6668,6669,6697,10080}


class Handler(BaseHTTPRequestHandler):
    server_version="LocalDesk"
    sys_version=""
    timeout=30

    def log_message(self,*args):
        pass

    def reply(self,code,content,kind="text/plain",reader=False):
        if isinstance(content,dict):
            content=json.dumps(content,ensure_ascii=False,allow_nan=False).encode()
            kind="application/json"
        if isinstance(content,str):
            content=content.encode()
        self.send_response(code)
        text = kind.startswith("text/") or kind == "application/json"
        self.send_header("Content-Type",kind+("; charset=utf-8" if text else ""))
        self.send_header("Content-Length",str(len(content)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        inline=" 'unsafe-inline'" if reader else ""
        self.send_header("Content-Security-Policy","default-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
                         "img-src 'self' data:; connect-src 'self'; form-action 'none'; "
                         "script-src 'self'"+inline+"; style-src 'self'"+inline)
        self.end_headers()
        try:
            self.wfile.write(content)
        except (ConnectionError,TimeoutError):
            pass

    def allowed(self):
        return self.headers.get_all("Host")==[self.server.host]

    def do_GET(self):
        if not self.allowed():
            return self.reply(403,"仅支持本机入口。")
        root=self.server.root
        path=unquote(urlsplit(self.path).path)
        reader=False
        if path=="/":
            file=root/"tools/desk/index.html"
        elif path.startswith("/desk/") and path[6:] in PAGES:
            file=root/"tools/desk"/path[6:]
        elif re.fullmatch(r"/reader/(?:index|atlas|pages/(?:p\d+|originals|[0-9]{8}|[WCKR][0-9]{3}))\.html",path):
            file=root/"local/starter"/path[8:]
            reader=True
        elif path=="/reader/demo-"+VERSION+"/":
            return self.reply(200,"请在工作台的报告中心打开模拟日报、周报和月报。")
        elif path[1:] in self.server.public and path.startswith(("/docs/","/examples/","/zettaranc-research/")):
            file=root/path[1:]
        else:
            return self.reply(404,"此内容未开放。")
        if file.resolve()!=file or root not in file.parents or not file.is_file():
            return self.reply(404,"本地文件缺失，请重新启动工作台。")
        kind={".js":"text/javascript",".html":"text/html",".css":"text/css",".md":"text/plain",".gz":"application/gzip"}.get(
            file.suffix,mimetypes.guess_file_type(file)[0] or "application/octet-stream")
        if kind not in ("text/javascript","text/html","text/css","image/png","application/json","application/gzip"):
            kind="text/plain"
        self.reply(200,file.read_bytes(),kind,reader)

    def do_POST(self):
        origin=self.headers.get("Origin")
        secret=self.headers.get("X-Desk-Key","")
        if not (self.allowed() and origin==self.server.url and secret.isascii() and
                hmac.compare_digest(self.server.secret,secret)):
            return self.reply(403,{"error":"本次会话已失效。请从启动窗口重新打开工作台。"})
        if not re.fullmatch(r"/api/[a-z]+(?:215|216)?\.[a-z][a-z0-9_]*",self.path) or self.headers.get_content_type()!="application/json":
            return self.reply(400,{"error":"无效的本地请求。"})
        try:
            n=int(self.headers.get("Content-Length","-1"))
            if not 0<n<=LIMIT:
                return self.reply(413,{"error":"单次请求上限 16 MiB，请分次操作。"})
            obj=json.loads(self.rfile.read(n).decode("utf8"),object_pairs_hook=unique,
                           parse_constant=lambda value: (_ for _ in ()).throw(ValueError("数值无效")))
            self.reply(200,self.server.dispatch(self.path[5:],obj))
        except (OSError,KeyError,ValueError,TypeError,IndexError,ArithmeticError,UnicodeError) as exc:
            self.reply(400,{"error":str(exc) or "请检查输入文件、日期和格式。"})
        except Exception as exc:
            self.reply(500,{"error":"操作未完成，请检查本地归档和输入。"+type(exc).__name__})


def serve(root, auto_open=True):
    with LocalServer(root) as server:
        print("本机工作台已启动。请保留这个窗口，退出可按 Ctrl+C。",flush=True)
        print("以下入口仅供本人使用，请勿转发。",flush=True)
        print(server.entry,flush=True)
        if auto_open:
            webbrowser.open(server.entry)
        threading.Thread(target=server.clock,daemon=True).start()
        try:
            server.serve_forever(poll_interval=.2)
        except KeyboardInterrupt:
            print("已退出工作台。")
        finally:
            server.stopped.set()
            with server.mutex:
                pass
