"""The public page of a certificate, /c/<code> (logic/certs.py): valid and whose, revoked, or none."""
from __future__ import annotations

import base64
import hashlib
import html
import re

from .. import texts
from ..config import BRAND_NAME
from . import ako, core
from .core import one

REVOKED_KEEP = 90 * 86400   # a revoked certificate's page says so this long, then it is gone
_CODE = re.compile(r"(?:[0-9A-F]{32}|[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{10})")  # printed legacy links still work


def lang_of(accept: str) -> str:
    """The public page's language from the browser's Accept-Language: the first of ours it names, else Russian."""
    for part in accept.split(","):
        tag = part.split(";")[0].strip().lower()[:2]
        if tag in ako.LANGS:
            return tag
    return "ru"


def page(con, code: str, lang: str) -> tuple[int, str]:
    """(status, html) of /c/<code>: valid with its verification details; revoked with status only; or none (404)."""
    code = code.upper()
    c = (one(con, "SELECT * FROM certs WHERE code = ? AND (revoked_at IS NULL OR revoked_at > ?)",
             code, core.now() - REVOKED_KEEP) if _CODE.fullmatch(code) else None)
    t, e = texts.CERT_PAGE[lang], html.escape

    def status(kind, words, sub=""):  # one row in a group: the tinted seal, the verdict, a hint under it
        line = f'<span class="sub">{e(sub)}</span>' if sub else ""
        return f'<div class="grp st {kind}"><span class="li">{_icon(_SEAL[kind])}</span><span class="txt"><span>{e(words)}</span>{line}</span></div>'
    if not c:
        body = f'<h1 class="ttl">{e(t["title"])}</h1>' + status("none", t["none"], t["noneLine"])
    elif c["revoked_at"] is not None:
        body = f'<h1 class="ttl">{e(t["title"])}</h1>' + status("bad", t["revoked"])
    else:
        org = ako._org(con, c["org_id"])["name"]
        kv = [*((k, c[k]) for k in ("program", "date", "number")), ("by", org.get(lang) or org["ru"])]
        body = (f'<header><p class="cap">{e(t["name"])}</p><h1 class="nm">{e(c["name"])}</h1></header>' + status("ok", t["valid"])
                + '<dl class="grp">' + "".join(f'<div><span class="li">{_icon(_ICON[k])}</span><dt>{e(t[k])}</dt><dd>{e(v)}</dd></div>'
                                              for k, v in kv) + "</dl>")
    return (200 if c else 404), _HTML.replace("__LANG__", lang).replace("__TITLE__", e(t["title"])).replace("__BODY__", body)


# The app's own look without its bundle (this page loads nothing): ui/tokens.css's values by hand, dark as the app
# opens, light by the phone's setting. Laid out as the Event sheet and About me are: a large title, then Rows in
# Groups (24 round, a hair rim, 50 px rows, a plain 24 icon in text-2, the value in text-3, the line inset to the
# title), the group's footnote under them. Colour only in the verdict's seal. No style attributes: the CSP allows
# this one sheet by hash.
def _icon(d: str) -> str:
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true"><path d="{d}"/></svg>')


_BADGE = ("M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 "
          "4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76Z")
_SEAL = {"ok": _BADGE + "M9 12l2 2 4-4", "bad": _BADGE + "M15 9l-6 6M9 9l6 6",
         "none": _BADGE + "M9.1 9a3 3 0 0 1 5.8 1c0 2-2.9 2.6-2.9 3.6M12 17h.01"}
_ICON = {  # lucide, as the app's rows draw them: book-open, calendar, hash, landmark
    "program": "M12 7v14M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z",
    "date": "M8 2v4M16 2v4M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM3 10h18",
    "number": "M4 9h16M4 15h16M10 3 8 21M16 3l-2 18",
    "by": "M3 22h18M6 18v-7M10 18v-7M14 18v-7M18 18v-7M12 2l8 5H4z",
}
_CSS = """:root{color-scheme:dark;--bg:#000;--surface:#131314;--rim:inset 0 0 0 1px rgba(255,255,255,.075);--sep:rgba(255,255,255,.1);--text:#FFF;--t2:rgba(235,235,245,.74);--t3:rgba(235,235,245,.54);--ok:#5FD99A;--bad:#FF8A80}
@media(prefers-color-scheme:light){:root{color-scheme:light;--bg:#F2F2F7;--surface:#FFF;--rim:inset 0 0 0 .5px rgba(0,0,0,.06),0 1px 2px rgba(0,0,0,.03),0 10px 24px -14px rgba(0,0,0,.12);--sep:rgba(60,60,67,.16);--text:#0A0A0C;--t2:rgba(60,60,67,.86);--t3:rgba(60,60,67,.72);--ok:#117640;--bad:#BA342E}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);font:450 17px/1.25 'Inter Variable',Inter,-apple-system,BlinkMacSystemFont,system-ui,'Segoe UI',Roboto,sans-serif;-webkit-font-smoothing:antialiased}
main{display:flex;flex-direction:column;gap:22px;max-width:560px;margin:0 auto;padding:max(28px,6vh) 16px 40px}h1,p,dl,dd{margin:0}
header{padding:0 4px}.cap{margin-bottom:6px;color:var(--t3);font-size:15px;font-weight:600}
h1{font-weight:780;letter-spacing:-.025em;overflow-wrap:anywhere;text-wrap:balance}.nm{font-size:28px;line-height:1.12}.ttl{padding:0 4px;font-size:34px;line-height:1.1}
.grp{display:flex;flex-direction:column;overflow:hidden;border-radius:24px;background:var(--surface);box-shadow:var(--rim)}
.grp>div,.st{position:relative;display:flex;flex-direction:row;align-items:center;gap:12px;min-height:50px;padding-left:16px}
.li{flex:none;display:grid;place-items:center;width:24px;color:var(--t2)}svg{display:block;width:22px;height:22px}
dt,dd,.txt{padding:13px 0}dt{flex:none}dd{flex:1;min-width:0;padding-right:16px;color:var(--t3);text-align:right;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.grp>div+div::before{content:'';position:absolute;top:0;left:52px;right:0;border-top:.5px solid var(--sep)}
.st .txt{display:flex;flex-direction:column;gap:2px;flex:1;min-width:0;padding-right:16px;font-weight:600}
.st .sub{color:var(--t3);font-size:15px;font-weight:450;line-height:1.3}
.ok .li{color:var(--ok)}.bad .li{color:var(--bad)}.none .li{color:var(--t3)}
.foot{margin-top:-14px;padding:0 16px;color:var(--t3);font-size:13px;line-height:1.4}"""
CSP = (f"default-src 'none'; style-src 'sha256-{base64.b64encode(hashlib.sha256(_CSS.encode()).digest()).decode()}'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
_HTML = ('<!doctype html><html lang="__LANG__"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
         '<meta name="theme-color" media="(prefers-color-scheme: light)" content="#F2F2F7">'
         '<meta name="theme-color" media="(prefers-color-scheme: dark)" content="#000000">'
         f'<meta name="robots" content="noindex"><title>__TITLE__</title><style>{_CSS}</style></head>'
         f'<body><main>__BODY__<p class="foot">__TITLE__ · {html.escape(BRAND_NAME)}</p></main></body></html>')
