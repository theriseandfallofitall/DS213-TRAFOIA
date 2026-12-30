"""The scope's analysis views (spectrum, XY, meter...) in the browser scope (gui.py)."""
import json

from ds213ctl import VALUES, VIEWS, UnsupportedCommand

# What each view lets the PC set: its inputs, and whether it has its own Time/div.
# Mirrors ViewsRemote() in Program/APP/Views.c.
FIELDS = {"spectrum": ("AB", True), "xy": ("", False), "meter": ("AB", True),
          "persist": ("", False), "trend": ("AB", True), "limits": ("AB", True),
          "pulses": ("ABCD", True), "rc-time": ("", True)}
NAMES = {"spectrum": "Spectrum", "xy": "XY", "meter": "Meter", "persist": "Persist",
         "trend": "Trend", "limits": "Limits", "pulses": "Pulses", "rc-time": "RC time"}
REFUSED = ("The scope refused. A view on hold keeps its Time/div, "
           "and a trend with a log keeps its input.")


def _call(scope, *args, **kwargs):
    try:
        return {"ok": True, **scope.view(*args, **kwargs)}
    except UnsupportedCommand:
        return {"ok": False, "unsupported": True,
                "error": "This firmware has no analysis views over USB. Flash the current one."}
    except ValueError as e:
        if "ERR view" in str(e):
            return {"ok": False, "error": REFUSED}
        return {"ok": False, "error": str(e)}


def _read(backend, req):
    return backend._io(lambda s: _call(s), {"ok": False, "error": "view not read"}, wait=1.5)


def _open(backend, req):
    name, channel, time_div = (req.get(key) or None for key in ("view", "channel", "time_div"))
    if name is None:
        return {"ok": False, "error": "choose a view"}
    # wait=0: the page polls for the first result, so the link is not held meanwhile
    return backend._action_io(lambda s: _call(s, name, channel, time_div, wait=0),
                              {"ok": False, "error": "view not changed"})


ROUTES = {"/api/view/read": _read, "/api/view/open": _open}


class Fake:
    """Scope.view() without a scope."""
    _view_name, _view_input, _view_tim = "none", "A", "1mS"
    _VALUES = {
        "spectrum": {"Peak": "13.33kHz", "Level": "-6.0dB"},
        "xy": {"Across: A": "1V/div", "Up: CH B": "1V/div", "Traces": "12"},
        "meter": {"Mean": "1.000V", "RMS": "1.130V", "AC RMS": "566.0mV", "Vpp": "1.600V",
                  "Freq": "13.33kHz", "Duty": "50.0%"},
        "persist": {"Traces": "34"},
        "trend": {"Now": "1.000V", "Low": "980.0mV", "High": "1.020V", "Reading": "Mean",
                  "Points": "17", "Every_s": "1"},
        "limits": {"Mean": "1.000V", "Result": "PASS", "Passed": "41", "Failed": "0"},
        "pulses": {"High time": "1.500ms", "Period": "20.00ms", "Freq": "50.00Hz", "Duty": "7.5%",
                   "Shortest": "1.500ms", "Longest": "1.500ms", "Servo": "50%"},
        "rc-time": {"Time constant": "-----", "C (t/R)": "-----", "-3 dB at": "-----",
                    "R given": "10.00kohm"},
    }

    def view(self, name=None, channel=None, time_div=None, timeout=2.0, wait=3.0):
        if name is None and (channel is not None or time_div is not None):
            raise ValueError("give the view's name with a channel or time_div")
        if name is not None:
            key = str(name).lower()
            if key not in VIEWS:
                raise ValueError(f"view must be one of {VIEWS}")
            inputs, timed = FIELDS.get(key, ("", False))
            if channel is not None:
                if str(channel).upper() not in tuple("ABCD"):
                    raise ValueError("channel must be A, B, C or D")
                if str(channel).upper() not in inputs:
                    raise ValueError("rejected by device: 'ERR view'")
            if time_div is not None:
                if str(time_div).lower() not in [t.lower() for t in VALUES["TIM"]]:
                    raise ValueError(f"time_div must be one of {VALUES['TIM']}")
                if not timed:
                    raise ValueError("rejected by device: 'ERR view'")
                self._view_tim = str(time_div)
            self._view_name = key
            if channel is not None:
                self._view_input = str(channel).upper()
            elif self._view_input not in inputs:
                self._view_input = "A"
        key = self._view_name
        if key == "none":
            return {"view": "none"}
        out = {"view": key, "state": "LIVE", "ready": True, "rate": "100.0kS/s",
               "note": "Waiting for a step" if key == "rc-time" else "",
               "values": dict(self._VALUES[key])}
        if key not in ("xy", "persist"):
            out["input"] = "CH " + self._view_input
        return out


BUILD = "viewBuild"

JS = r"""
// ---- analysis views (gui_views.py) ----------------------------------------
const VIEW_FIELDS=__FIELDS__, VIEW_NAMES=__NAMES__, VIEW_TIMES=__TIMES__;
let viewOpen=null;                 // null = not known yet, then true or false
let viewShown='', viewReading=false, viewGrabbing=false, viewSeq=0, viewNoFirmware=false, viewUrl='';

function viewEl(tag,id,text){
  const e=document.createElement(tag); if(id)e.id=id; if(text!=null)e.textContent=text; return e;
}
function viewRow(label,control){
  const row=viewEl('div'); row.className='row'; row.appendChild(viewEl('label',null,label)); row.appendChild(control); return row;
}
function viewSelect(id,pairs){
  const s=viewEl('select',id); pairs.forEach(([v,t])=>{const o=viewEl('option',null,t);o.value=v;s.appendChild(o);}); return s;
}
function viewOptions(){
  const [inputs,timed]=VIEW_FIELDS[$('#view_sel').value], ch=$('#view_ch'), old=ch.value;
  ch.textContent='';
  ['',...inputs].forEach(v=>{const o=viewEl('option',null,v?'CH '+v:'as set');o.value=v;ch.appendChild(o);});
  ch.value=inputs.includes(old)?old:'';
  ch.parentNode.style.display=inputs?'':'none';
  $('#view_tim').parentNode.style.display=timed?'':'none';
}
function viewRender(r){
  const table=$('#view_table'), big=$('#view_big');
  table.textContent=''; big.textContent='';
  viewOpen=r.view!=='none';
  if(!viewOpen){
    viewShown=''; $('#view_state').textContent='No view open: the scope shows its normal screen.'; return;
  }
  if(viewShown!==r.view){ viewShown=r.view; $('#view_sel').value=r.view; viewOptions(); }
  const state=[VIEW_NAMES[r.view], r.state, r.input, r.rate].filter(Boolean);
  if(r.ready===false) state.push('no result yet');
  $('#view_state').textContent=state.join(' · ');
  if(r.note) big.appendChild(viewEl('div','view_note',r.note)).style.cssText='color:var(--warn)';
  const rows=Object.entries(r.values||{});
  if(rows.length && r.view!=='xy' && r.view!=='persist'){
    const [name,value]=rows.shift();
    const head=viewEl('div'); head.style.cssText='display:flex;align-items:baseline;gap:10px;flex-wrap:wrap';
    head.appendChild(viewEl('span','view_main',value)).style.cssText='font-size:28px;font-weight:700;color:#fff';
    head.appendChild(viewEl('span',null,name)).style.color='var(--dim)';
    big.prepend(head);
  }
  rows.forEach(([name,value])=>{
    const tr=table.insertRow();
    const n=tr.insertCell(); n.textContent=name==='Every_s'?'Every (s)':name; n.style.cssText='color:var(--dim);padding:1px 14px 1px 0';
    tr.insertCell().textContent=value;
  });
}
function viewFail(r){
  if(r.unsupported){ viewNoFirmware=true; viewOpen=false; $('#view_open').disabled=$('#view_close').disabled=true; }
  const text=r.msg||r.error||'view not read';
  $('#view_state').textContent=/I\/O is busy/.test(text)?'Waiting: the scope is busy.':text;
}
async function viewRead(){
  if(viewReading||viewGrabbing||viewNoFirmware||ACTION_BUSY||USB_RELEASED||document.hidden) return;
  viewReading=true; const seq=viewSeq;
  try{
    const r=await postJSON('/api/view/read',{});
    if(seq!==viewSeq) return;              // a button was pressed meanwhile
    if(r.error||r.ok===false) viewFail(r); else viewRender(r);
  }catch(e){ $('#view_state').textContent='view read: '+e; }
  finally{ viewReading=false; }
}
async function viewSet(body){
  viewSeq++;
  const r=await actionPost('/api/view/open',body);
  viewSeq++;
  if(r.error||r.ok===false){ setStatus(r.msg||r.error,'err'); viewFail(r); return; }
  viewRender(r);
  setStatus(viewOpen?VIEW_NAMES[r.view]+' open on the scope':'view closed','live');
}
async function viewShot(){
  const btn=$('#view_shot'), msg=$('#view_msg'), img=$('#view_img');
  viewGrabbing=true; btn.disabled=true; msg.textContent='Reading the screen, about 7 s…';
  try{
    const r=await fetch('/api/devscreen');
    if(!r.ok){ msg.textContent=(await r.json()).error||('HTTP '+r.status); img.style.display='none'; return; }
    const blob=await r.blob(); if(viewUrl)URL.revokeObjectURL(viewUrl);
    img.src=viewUrl=URL.createObjectURL(blob); img.style.display='block'; msg.textContent='';
  }catch(e){ msg.textContent='screen: '+e; }
  finally{ viewGrabbing=false; btn.disabled=false; }
}
function viewBuild(){
  const s=section('Analysis views','wide'), box=viewEl('div');
  box.style.cssText='grid-column:1/-1;min-width:0';
  box.appendChild(viewRow('View',viewSelect('view_sel',Object.entries(VIEW_NAMES))));
  box.appendChild(viewRow('Input',viewSelect('view_ch',[])));
  box.appendChild(viewRow('Time/div',viewSelect('view_tim',[['','as set'],...VIEW_TIMES.map(t=>[t,t])])));
  const buttons=viewEl('div'); buttons.className='btnrow';
  const open=viewEl('button','view_open','Open'), close=viewEl('button','view_close','Close view');
  open.className='primary'; buttons.append(open,close); box.appendChild(buttons);
  box.appendChild(viewEl('div','view_state','Not read yet.')).style.cssText='margin:9px 0 4px';
  box.appendChild(viewEl('div','view_big'));
  box.appendChild(viewEl('table','view_table')).style.cssText='border-collapse:collapse;margin-top:4px';
  const shot=viewEl('button','view_shot','Show the scope\'s screen'); shot.className='full'; shot.style.marginTop='9px';
  box.appendChild(shot);
  box.appendChild(viewEl('div','view_msg')).className='hint';
  const img=viewEl('img','view_img'); img.alt='The scope\'s screen';
  img.style.cssText='display:none;width:100%;image-rendering:pixelated;border-radius:4px;margin-top:6px';
  box.appendChild(img);
  box.appendChild(viewEl('div',null,'Plots such as the spectrum are only on the scope\'s screen. All views '+
    'except XY and Persist pause the trace on this page while open.')).className='hint';
  s.body.appendChild(box);
  // here, not at top level: the page declares PANEL_LOAD after the panels' script
  PANEL_LOAD.push(()=>{ viewNoFirmware=false; viewOpen=null; open.disabled=close.disabled=false; viewRead(); });
  // the section is not in the page yet, so $() cannot find these
  const sel=box.querySelector('#view_sel');
  sel.onchange=viewOptions;
  open.onclick=()=>viewSet({view:sel.value,channel:$('#view_ch').value,
    time_div:VIEW_FIELDS[sel.value][1]?$('#view_tim').value:''});
  close.onclick=()=>viewSet({view:'none'});
  shot.onclick=viewShot;
  setTimeout(viewOptions);
  let beat=0;                        // closed: look now and then, the scope's keys can open one
  setInterval(()=>{ if(viewOpen!==false||++beat%5===0) viewRead(); },1000);
  return s;
}
""".replace("__FIELDS__", json.dumps(FIELDS)).replace("__NAMES__", json.dumps(NAMES)) \
   .replace("__TIMES__", json.dumps(VALUES["TIM"]))
