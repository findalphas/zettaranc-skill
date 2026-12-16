"""本机偏好与本次启动期间的收盘复盘计划。"""
from datetime import datetime, date
import json
import os
import re
import tempfile
from pathlib import Path

from casebook import check
from quotes import available
import schedule_review
import trading_calendar
from tools import local_backup
from . import archive, pools


def calendar(region, when):
    check(region in trading_calendar.MARKETS,"市场不受支持")
    d=date.fromisoformat(archive.day(when))
    session=trading_calendar.session(region,d)
    instant=None if session=="unverified" else available(region,d)
    return dict(day=when,session=session,
                ready=instant.astimezone(archive.BEIJING).strftime("%Y-%m-%d %H:%M") if instant else None)


class Preferences:
    def __init__(self, root):
        self.root=root
        self.active=None
        self.preview=None
        self.last=None
        self.path=archive.safe(root,root/"local/workbench/preferences.json")

    def config(self,data):
        check(isinstance(data,dict),"无效的偏好配置。")
        mode=data.get("mode","csv")
        clock=data.get("time","16:45")
        pool=data.get("pool","")
        check(mode in ("csv","cache","live"), "请选择行情来源")
        check(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",clock),"时刻应为 HH:MM")
        check(isinstance(pool,str) and len(pool)<100,"股票池编号无效")
        return dict(mode=mode,time=clock,pool=pool)

    def saved(self):
        if self.path.is_file():
            return self.config(json.loads(self.path.read_bytes()))
        return self.config({})

    def task(self,cfg,now):
        selected=next((p for p in pools.handle("pool.list",dict(demo=False),self.root)["pools"]
                       if p["id"]==cfg["pool"]),None)
        check(selected, "请先选择已保存的股票池。")
        check(selected["market"] != "KR" or cfg["mode"]=="csv", "韩国仅使用已导入的 CSV。")
        check(cfg["mode"]=="csv" or selected["basis"]!="raw","原始价股票池仅支持 CSV。")
        job=dict(name=selected["name"],market=selected["market"],task="close",
                 time=cfg["time"],live=cfg["mode"]=="live")
        symbols=dict.fromkeys(code for r in selected["rows"]
                              for code in (r["symbol"],r["benchmark"],r.get("sector")) if code)
        return dict(slot=schedule_review.slot(job,now),revision=selected["revision"],symbols=list(symbols))

    def tick(self,now):
        if self.active is None:
            return
        try:
            cfg=self.active["config"]
            preview=self.task(cfg,now)
            check(preview["revision"]==self.active["revision"],"股票池或行情有变化，请重新预览并启用。")
            item=preview["slot"]
            if item["status"]=="calendar_unknown":
                raise ValueError(item["warning"])
            if item["status"]!="due" or self.active.get("done")==item["as_of"]:
                return
            self.active["done"]=item["as_of"]
            result=archive.generate(self.root,dict(cfg,demo=False,confirmed=True,day=item["as_of"],
                                                   revision=self.active["revision"]))
            self.last=f'{item["as_of"]} 有效 {result["count"]} 项，失败 {len(result["failures"])} 项。'
        except Exception as exc:
            self.last="任务已暂停　"+str(exc)
            self.active=None

    def handle(self,action,data):
        now=datetime.now(archive.BEIJING)
        if action=="settings.calendar":
            return calendar(data["region"],data["day"])
        if action=="settings.get":
            result=dict(calendar=trading_calendar.identity(), now=now.strftime("%Y-%m-%d %H:%M"))
            if not data["demo"]:
                try:
                    result.update(config=self.saved())
                except (ValueError,KeyError,TypeError,OSError):
                    result.update(config=self.config({}),warning="偏好文件无效，请核对后重新保存。")
                result.update(active=self.active,last=self.last)
            return result
        check(not data["demo"],"请切换到个人研究。")
        if action=="settings.stop":
            self.active=None
            return dict(message="本次任务已停用。")
        if action in ("settings.backup","settings.verify"):
            check(data.get("confirmed") is True,"请确认本地备份操作。")
            if action=="settings.backup":
                bundle=local_backup.backup(root=self.root)
                check(bundle,"本地暂无资料。")
            else:
                bundle=local_backup.latest(self.root)
                local_backup.recover(bundle,root=self.root,verify=True)
            return dict(path=bundle.relative_to(self.root).as_posix())
        cfg=self.config(data)
        if action=="settings.save":
            archive.safe(self.root,self.path)
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.path.parent) as tmp:
                draft=Path(tmp)/"preferences"
                draft.write_text(json.dumps(cfg),"utf8")
                os.replace(draft,self.path)
            return cfg
        check(action in ("settings.preview","settings.start"),"未知设置。")
        preview=self.task(cfg,now)
        if action=="settings.preview":
            self.preview=(cfg,preview["revision"])
        if action=="settings.start":
            check(self.active is None and self.preview==(cfg,preview["revision"]),
                  "请暂停已有任务并重新预览，核对股票池、来源与时间。")
            check(data.get("confirmed") is True and data["revision"]==preview["revision"],
                  "请先核对任务和股票池版本。")
            check(preview["slot"]["status"]!="calendar_unknown","日历缺失，请核定日历。")
            self.active=dict(config=cfg,revision=preview["revision"],name=preview["slot"]["name"])
            self.preview=None
            self.last=None
        return preview
