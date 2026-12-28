"""The bookmarklet that hands a snapshot from the browser to the listener.

Claude and Perplexity supply a snapshot endpoint. Google AI Mode
and Elicit supply their own page capture functions.
"""

import json
from importlib.resources import files

from convolvger.capture.rules import CaptureRule
from convolvger.capture.server import DEFAULT_PORT
from convolvger.providers.claude._urls import CAPTURE as CLAUDE
from convolvger.providers.elicit import SHARE as ELICIT_SHARE
from convolvger.providers.perplexity._urls import CAPTURE as PERPLEXITY

RULES: tuple[CaptureRule, ...] = (CLAUDE, PERPLEXITY)
AIMODE_CAPTURE = files("convolvger.providers.aimode").joinpath("capture.js")
ELICIT_CAPTURE = files("convolvger.providers.elicit").joinpath("capture.js")

TEMPLATE = """\
javascript:(async()=>{{const R={rules};let r,m;\
for(const x of R){{if(x.h.includes(location.hostname)){{m=location.pathname.match(new RegExp(x.p));if(m){{r=x;break;}}}}}}\
let data;if(r){{\
const api=r.a.replace('{{share_id}}',m[1]);let t;\
try{{const q=await fetch(api,{{credentials:'include'}});\
if(!q.ok){{alert('Convolvger: the page would not give up its snapshot ('+q.status+').');return;}}\
t=await q.text();}}catch(e){{alert('Convolvger: could not read the snapshot. '+e);return;}}\
data={{url:location.href,content:t}};\
}}else{{\
if(new RegExp({elicit_share}).test(location.href))data=await ({elicit})();\
else data=({aimode})();\
if(!data){{alert('Convolvger: open a share page first, then click this.');return;}}\
if(data.error){{alert('Convolvger: '+data.error);return;}}}}\
try{{const p=await fetch('http://127.0.0.1:{port}/',{{method:'POST',\
headers:{{'Content-Type':'application/json'}},\
body:JSON.stringify(data)}});\
alert(p.ok?'Convolvger: snapshot sent.':'Convolvger: the listener would not take it.');}}\
catch(e){{alert('Convolvger: nothing is listening on port {port}. Start the command first.');}}}})()\
"""


def bookmarklet(port: int = DEFAULT_PORT) -> str:
    """Return a ``javascript:`` link that captures the page it is clicked on.

    One line, and free of percent signs, because a browser decodes a
    ``javascript:`` URL before running it: an encoded sequence would be
    mangled and a newline would truncate the link when pasted. The rules
    are written as JSON, which is also JavaScript.
    """
    rules = json.dumps(
        [{"h": sorted(rule.hosts), "p": rule.path, "a": rule.api} for rule in RULES],
        separators=(",", ":"),
    )
    aimode = AIMODE_CAPTURE.read_text(encoding="utf-8")
    elicit = ELICIT_CAPTURE.read_text(encoding="utf-8")
    link = TEMPLATE.format(
        rules=rules,
        port=port,
        aimode=" ".join(aimode.splitlines()),
        elicit_share=json.dumps(ELICIT_SHARE.pattern),
        elicit=" ".join(elicit.splitlines()),
    )
    assert "\n" not in link, "a bookmarklet must be one line"
    assert "%" not in link, "a percent sign would be decoded before running"
    return link
