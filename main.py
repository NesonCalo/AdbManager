"""程序入口：创建窗口并挂载前端。"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

import webview

from api import Api, APP_NAME


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def set_dark_titlebar(window) -> None:
    """让系统标题栏跟随深色主题。"""
    try:
        hwnd = int(window.native.Handle.ToInt64())
        value = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:
        pass


def selftest(window) -> None:
    """开发自检：把关键元素的布局尺寸写入 json，便于定位界面问题。"""
    js = """JSON.stringify((function(){
      function box(sel){
        var e = typeof sel === 'string' ? document.querySelector(sel) : sel;
        if(!e) return null;
        var b = e.getBoundingClientRect(), s = getComputedStyle(e);
        return {x:Math.round(b.x), y:Math.round(b.y), w:Math.round(b.width), h:Math.round(b.height),
                display:s.display, vis:s.visibility, opacity:s.opacity, color:s.color, overflow:s.overflow};
      }
      return {
        vw: innerWidth, vh: innerHeight, dpr: devicePixelRatio,
        app: box('#app'),
        workspace: box('.workspace'),
        listPane: box('.list-pane'),
        rows: box('#rows'),
        rowsScroll: document.getElementById('rows').scrollHeight,
        detail: box('#detail'),
        detailEmpty: box('#detailEmpty'),
        detailBody: box('#detailBody'),
        status: box('.statusbar'),
        rowCount: document.querySelectorAll('.row').length
      };
    })())"""
    out_path = Path("tools/selftest.json")
    for _ in range(3):
        time.sleep(4)
        try:
            res = window.evaluate_js(js)
            out_path.parent.mkdir(exist_ok=True)
            out_path.write_text(str(res), "utf-8")
            break
        except Exception as e:
            out_path.write_text("error: %s" % e, "utf-8")


def uitest(window) -> None:
    """开发联调：按脚本触发界面状态，并记录内部状态，便于定位问题。"""
    report: list = []

    def ev(js: str):
        try:
            return window.evaluate_js(js)
        except Exception as e:
            return "ERR: %s" % e

    probe = (
        "JSON.stringify({rows:document.querySelectorAll('.row').length,"
        "batch:state.batch===true, sel:state.sel.size, kind:state.filter.kind,"
        "bar:document.getElementById('batchBar').hidden,"
        "barRect:(function(){var b=document.getElementById('batchBar').getBoundingClientRect();return [Math.round(b.y),Math.round(b.height)];})(),"
        "modal:document.getElementById('modalMask').hidden,"
        "theme:document.documentElement.dataset.theme,"
        "lang:LANG, checked:document.querySelectorAll('.check-box.on').length,"
        "box:(function(){function r(sel){var e=document.querySelector(sel);if(!e)return null;var b=e.getBoundingClientRect();return [Math.round(b.y),Math.round(b.height),e.scrollHeight];}"
        "return {pane:r('.list-pane'),work:r('.workspace'),rows:r('#rows'),app:r('#app'),body:document.body.scrollHeight};})()})"
    )

    time.sleep(12)
    ev(
        "(function(){window.__trace=[];"
        "var d=Set.prototype.delete;Set.prototype.delete=function(v){try{window.__trace.push('del '+v)}catch(e){};return d.call(this,v)};"
        "var c=Set.prototype.clear;Set.prototype.clear=function(){try{window.__trace.push('clear @'+new Error().stack.split('\\n')[2])}catch(e){};return c.call(this)};"
        "var tb=window.toggleBatch;window.toggleBatch=function(f){try{window.__trace.push('toggleBatch('+f+') @'+new Error().stack.split('\\n')[2])}catch(e){};return tb.apply(this,arguments)};"
        "return 1})()"
    )
    report.append(("init", ev(probe)))

    steps = [
        ("selectRow1", "document.querySelectorAll('.row')[1] && document.querySelectorAll('.row')[1].click()"),
        ("batchOn", "document.getElementById('btnBatch').click()"),
        ("toggleRow2", "document.querySelectorAll('.row')[2] && document.querySelectorAll('.row')[2].click()"),
        ("toggleRow3", "document.querySelectorAll('.row')[3] && document.querySelectorAll('.row')[3].click()"),
        ("batchDisable", "document.getElementById('btnBatchDisable').click()"),
        ("cancelModal", "document.getElementById('modalCancel').click()"),
        ("themeLight", "document.getElementById('btnTheme').click()"),
        ("langTw", "document.getElementById('btnLang').click()"),
    ]
    for name, js in steps:
        time.sleep(1.6)
        ev(js)
        report.append((name, ev(probe)))

    report.append(("trace", ev("JSON.stringify(window.__trace || [])")))
    Path("tools/uitest.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")


def shot(window) -> None:
    """开发用：把界面切成固定状态，便于截一张干净的成品图。"""
    time.sleep(16)
    mode = os.environ.get("ADB_SHOT", "")
    try:
        window.evaluate_js(
            "LS.set('adb.lang','zh-CN'); LS.set('adb.theme','dark');"
            "LANG='zh-CN'; document.documentElement.dataset.theme='dark'; applyI18n();"
        )
        if mode == "procs":
            window.evaluate_js("switchView('procs')")
            time.sleep(4)
            window.evaluate_js(
                "(function(){var rows=document.querySelectorAll('.row.proc');"
                "var t=[...rows].find(r=>r.dataset.pkg==='com.android.systemui')||rows[0];"
                "if(t)t.click()})()"
            )
        else:
            window.evaluate_js("var r=document.querySelectorAll('.row'); if(r[4]) r[4].click();")
    except Exception:
        pass


def proctest(window) -> None:
    """开发用：切到运行中视图并选中第一行，核对进程表与详情。"""
    def ev(js: str):
        try:
            return window.evaluate_js(js)
        except Exception as e:
            return "ERR: %s" % e

    report = {}
    time.sleep(15)
    report["switch"] = ev("switchView('procs'), 'ok'")
    time.sleep(5)
    report["count"] = ev("state.procs.length")
    report["mem"] = ev("JSON.stringify(state.procMem)")
    report["stats"] = ev("JSON.stringify(state.procStats)")
    report["tab"] = ev("document.querySelector('#viewTabs button.on').dataset.view")
    report["heads"] = ev("[!document.getElementById('headApps').hidden, !document.getElementById('headProcs').hidden].join(',')")
    report["meter"] = ev("document.getElementById('memText').textContent")
    report["firstRow"] = ev("(document.querySelector('.row.proc .app-text strong')||{}).textContent || ''")
    ev("var r=document.querySelectorAll('.row.proc')[1]; if(r) r.click()")
    time.sleep(2)
    report["detail"] = ev("JSON.stringify({name:document.getElementById('pName').textContent, pss:document.getElementById('pPss').textContent, rss:document.getElementById('pRss').textContent, java:document.getElementById('pJava').textContent, pids:document.getElementById('pPids').textContent})")

    # 端到端验证「结束进程」：只挑一个低内存、非前台的系统进程，避免影响正在用的应用
    target = ev(
        "(function(){var p=state.procs.find(x=>x.kind==='system'&&!x.foreground&&x.rss_kb<100000&&x.count===1);"
        "return p?p.package:''})()"
    )
    report["target"] = target
    report["targetBefore"] = ev(
        "JSON.stringify((function(){var p=state.procs.find(x=>x.package==='%s');"
        "return p?{rss:p.rss_kb,count:p.count,pids:p.pids}:null})())" % target
    ) if target else "skip"
    if target:
        ev("(function(){var el=document.querySelector('.row.proc[data-pkg=\"%s\"]');if(el)el.click()})()" % target)
        time.sleep(1.5)
        report["selected"] = ev("state.procSel ? state.procSel.package : ''")
        ev("document.getElementById('btnStopProc').click()")
        time.sleep(1.2)
        report["modalTitle"] = ev("document.getElementById('modalTitle').textContent")
        ev("document.getElementById('modalOk').click()")
        time.sleep(5)
        report["targetAfter"] = ev(
            "JSON.stringify((function(){var p=state.procs.find(x=>x.package==='%s');return p?{rss:p.rss_kb,pids:p.pids}:null})())" % target
        )
        report["pidofNow"] = ev("1")
        report["logTail"] = ev("document.getElementById('logBox').textContent.trim().split('\\n').slice(-3).join(' | ')")

    Path("tools/proctest.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")


def main() -> None:
    api = Api()
    ui = base_dir() / "ui" / "index.html"

    window = webview.create_window(
        APP_NAME,
        url=ui.as_uri(),
        js_api=api,
        width=1480,
        height=940,
        min_size=(1180, 720),
        background_color="#0E1218",
        text_select=False,
    )
    api.attach(window)

    icon = base_dir() / "assets" / "app.ico"
    debug = "--dev" in sys.argv

    def on_start():
        def paint_titlebar():
            for _ in range(6):
                set_dark_titlebar(window)
                time.sleep(0.35)

        threading.Thread(target=paint_titlebar, daemon=True).start()
        if os.environ.get("ADB_SELFTEST"):
            threading.Thread(target=selftest, args=(window,), daemon=True).start()
        if os.environ.get("ADB_UITEST"):
            threading.Thread(target=uitest, args=(window,), daemon=True).start()
        if os.environ.get("ADB_SHOT"):
            threading.Thread(target=shot, args=(window,), daemon=True).start()
        if os.environ.get("ADB_PROCTEST"):
            threading.Thread(target=proctest, args=(window,), daemon=True).start()
        if icon.is_file():
            try:
                window.native.Icon = __import__("System.Drawing", fromlist=["Icon"]).Icon(str(icon))
            except Exception:
                pass

    try:
        webview.start(on_start, debug=debug)
    except Exception:
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()