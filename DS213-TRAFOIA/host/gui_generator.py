"""gui_generator.py - the browser scope's signal generator panel."""
import json

import ds213ctl
import gui_response

ONE_SHOT = ("PULSE", "BURST", "UART", "IR")


class Fake:
    """Scope.generator() without a scope. OFF at start, like the firmware."""
    _gen_reply = "GEN OFF 0 0 0 0 0 0"
    _gen_once = False

    def generator(self, mode=None, params=None, text=None, confirm=False, timeout=3.0):
        if mode is not None:
            command = ds213ctl.gen_command(mode, params, text, confirm)
            mode = command.split()[1]
            if mode == "FIRE":
                if not self._gen_once:
                    raise ValueError("ERR gen mode")
            elif mode in ("ON", "OFF"):
                self._gen_reply, self._gen_once = f"GEN {mode} 0 0 0 0 0 0", False
            else:
                p = dict(zip(ds213ctl.GEN_MODES[mode], command.split()[2:]))
                self._gen_once = mode in ONE_SHOT and p.get("gap", "0") == "0" and p.get("repeat", "0") == "0"
                self._gen_reply = _gen_fake_reply(mode, p)
        return ds213ctl.parse_gen_response(self._gen_reply)


def _gen_fake_reply(mode, p):
    n = {k: int(v) for k, v in p.items() if k in ds213ctl.GEN_PARAMS}
    freq, duty, low, high = n.get("freq", 0) * 100, n.get("duty", 0) * 10, 0, 3000
    if "offset" in n:
        half = n.get("amplitude", 0) // 2
        low, high = max(0, n["offset"] - half), min(3000, n["offset"] + half)
    extra = {"SERVO": n.get("pulse", 0), "PULSE": n.get("width", 0) * 1000, "BURST": n.get("count", 0),
             "UART": n.get("baud", 0), "IR": n.get("address", 0) << 16 | n.get("command", 0),
             "SWEEP": n.get("stop", 0) * 100}.get(mode, n.get("mod", 0) * 100)
    if mode == "SERVO":
        freq, duty = 5000, n["pulse"] // 20
    return f"GEN {mode} {freq} {duty} {low} {high} {extra} 0"


def _gen_run(backend, fn, change):
    def run(scope):
        try:
            return {"ok": True, **fn(scope)}
        except ds213ctl.UnsupportedCommand:
            return {"ok": False, "unsupported": True, "error":
                    "This firmware has no generator modes (GEN). Flash a newer build. OUT and FRQ still work."}
    default = {"ok": False, "error": "generator unavailable"}
    result = backend._action_io(run, default) if change else backend._io(run, default, wait=1.5)
    if "msg" in result:     # a caught failure: gui puts its text in "msg"
        result = {"ok": False, "error": result["msg"]}
    return result


def _gen_state(backend, req):
    return _gen_run(backend, lambda s: s.generator(), False)


def _gen_set(backend, req):
    mode, params, text = req.get("mode"), req.get("params") or {}, req.get("text")
    if (not isinstance(mode, str) or not isinstance(params, dict) or not isinstance(text, (str, type(None)))
            or not all(isinstance(v, (int, float, str)) and v not in (float("inf"), float("-inf"))
                       for v in params.values())):
        return {"ok": False, "error": "bad generator request"}
    confirm = req.get("confirmed") is True
    if mode.upper() == "OFF":
        gui_response.end_sweep(backend)      # its restore may switch OUT on again, so OFF comes after it
    return _gen_run(backend, lambda s: s.generator(mode, params, text, confirm), True)


ROUTES = {"/api/gen/state": _gen_state, "/api/gen/set": _gen_set}
BUILD = "buildGeneratorPanel"
# The mode table comes from ds213ctl; only the labels live here.
_GEN_TABLE = {
    "modes": ds213ctl.GEN_MODES, "params": ds213ctl.GEN_PARAMS, "oneShot": ONE_SHOT,
    "freqMax": {m: ds213ctl.GEN_FREQ_MAX.get(m, 50000) for m in ds213ctl.GEN_MODES},
    "notice": ds213ctl.GEN_NOTICE,
    "names": {"SQR": "square", "SINE": "sine", "TRI": "triangle", "SAW": "sawtooth", "USER": "WAVE file",
              "NOISE": "noise", "DC": "DC level", "SERVO": "servo / ESC", "PULSE": "single pulse",
              "BURST": "burst of cycles", "SWEEP": "frequency sweep", "AM": "amplitude modulation",
              "FM": "frequency modulation", "TRACE": "replay a trace", "UART": "serial text",
              "IR": "NEC infrared code"},
    "labels": {"freq": "Frequency, Hz", "duty": "Duty, %", "amplitude": "Amplitude, mV p-p",
               "offset": "Offset, mV", "pulse": "Pulse, us", "width": "Width, us", "count": "Cycles",
               "stop": "Stop, Hz", "time": "Sweep time, ms", "log": "Log sweep", "mod": "Modulation, Hz",
               "depth": "Depth, %", "deviation": "Deviation, Hz", "channel": "Channel",
               "rate": "Repeats, Hz (0 = as captured)", "baud": "Baud", "gap": "Repeat gap, ms (0 = once)",
               "address": "Address", "command": "Command", "repeat": "Keep repeating"},
}

JS = r"""
const GEN_TABLE=__GEN_TABLE__;
let GEN_SEQ=0, GEN_EL={};
function genEl(tag,props){ return Object.assign(document.createElement(tag),props||{}); }
function genWide(el){ el.style.gridColumn='1 / -1'; return el; }
function genSleep(ms){ return new Promise(done=>setTimeout(done,ms)); }
function genDescribe(s){
  if(!s.output_on)return 'OUTPUT OFF';
  if(s.mode==='NORMAL')return 'OUTPUT ON: normal wave, set by OUT and FRQ';
  const p=['OUTPUT ON: '+s.mode+(GEN_TABLE.names[s.mode]?' ('+GEN_TABLE.names[s.mode]+')':'')];
  if(s.frequency_hz!=null)p.push(s.frequency_hz+' Hz');
  if(s.duty_percent!=null)p.push('duty '+s.duty_percent+' %');
  if(s.low_mv!=null)p.push(s.low_mv===s.high_mv?s.low_mv+' mV':s.low_mv+' to '+s.high_mv+' mV');
  if(s.pulse_us!=null)p.push('pulse '+s.pulse_us+' us');
  if(s.width_ns!=null)p.push('width '+s.width_ns/1000+' us');
  if(s.cycles!=null)p.push(s.cycles+' cycles');
  if(s.baud!=null)p.push(s.baud+' baud');
  if(s.nec_code!=null)p.push('code 0x'+s.nec_code.toString(16).toUpperCase().padStart(8,'0'));
  if(s.stop_hz!=null)p.push('up to '+s.stop_hz+' Hz');
  if(s.modulation_hz!=null)p.push('modulated at '+s.modulation_hz+' Hz');
  if(s.busy)p.push('sending...');
  return p.join(', ');
}
function genShow(s){
  const box=GEN_EL.state, on=!s.error&&s.output_on;
  box.textContent=s.error?(s.unsupported?s.error:/busy/.test(s.error)?'Waiting: the scope is busy':'State unknown: '+s.error):genDescribe(s);
  box.style.color=s.error?'var(--warn)':on?'var(--ok)':'var(--dim)';
  box.style.borderColor=on?'var(--ok)':'var(--line)';
  GEN_EL.fire.style.display=!s.error&&GEN_TABLE.oneShot.includes(s.mode)?'':'none';
  GEN_EL.fire.disabled=!!s.busy;
}
async function genRead(){
  const seq=++GEN_SEQ;
  let s;
  for(let i=0;i<4;i++){
    try{ s=await postJSON('/api/gen/state',{}); }catch(e){ s={error:String(e)}; }
    if(!/busy/.test(s.error||''))break;
    await genSleep(300);
  }
  if(seq!==GEN_SEQ)return;
  genShow(s);
  if(s.busy)setTimeout(()=>{ if(seq===GEN_SEQ)genRead(); },700);
}
async function genSend(body,done){
  const seq=++GEN_SEQ, r=await actionPost('/api/gen/set',body);
  if(r.error){ setStatus('generator: '+r.error,'err'); await genRead(); return; }
  if(seq===GEN_SEQ)genShow(r);
  setStatus(done,'live');
  if(r.busy)setTimeout(genRead,700);
}
async function genOff(){
  // wait for this page's running action, then send; the server ends a sweep first
  for(let i=0;i<600&&ACTION_BUSY;i++)await genSleep(100);
  setStatus('switching the output off','busy');
  await genSend({mode:'OFF'},'output off');
}
function genFields(){
  const mode=GEN_EL.mode.value, box=GEN_EL.fields; box.textContent='';
  const add=(name,label,input)=>{
    const row=genEl('div',{className:'row'}); input.id='gen_p_'+name;
    row.append(genEl('label',{textContent:label,htmlFor:input.id}),input); box.appendChild(row); return row;
  };
  const style='width:96px;background:#0a0e14;color:var(--ink);border:1px solid var(--line);border-radius:5px;padding:3px 5px;';
  GEN_TABLE.modes[mode].forEach(name=>{
    const [low,top,dflt]=GEN_TABLE.params[name], high=name==='freq'?GEN_TABLE.freqMax[mode]:top;
    let input;
    if(name==='channel'){
      input=genEl('select'); input.append(genEl('option',{value:0,textContent:'A'}),genEl('option',{value:1,textContent:'B'}));
    } else if(low===0&&high===1){
      input=genEl('input',{type:'checkbox',checked:dflt===1});
    } else {
      input=genEl('input',{type:'number',min:low,max:high,value:dflt==null?'':dflt,
        placeholder:dflt==null?'needed':String(dflt),title:low+' to '+high});
      input.style.cssText=style;
    }
    add(name,GEN_TABLE.labels[name]||name,input);
  });
  if(mode==='UART'){
    const input=genEl('input',{type:'text',maxLength:40,placeholder:'1 to 40 bytes'});
    input.style.cssText=style+'width:100%;';
    genWide(add('text','Text',input));
  }
}
async function genStart(){
  const mode=GEN_EL.mode.value, body={mode,params:{}};
  for(const name of GEN_TABLE.modes[mode]){
    const el=$('#gen_p_'+name);
    if(el.validity.badInput){ setStatus('generator: '+name+' is not a number','err'); return; }
    if(el.type==='checkbox')body.params[name]=el.checked?1:0;
    else if(el.value!=='')body.params[name]=Number(el.value);
  }
  if(mode==='UART')body.text=$('#gen_p_text').value;
  if(mode==='SERVO'){
    if(!confirm('SERVO can move a motor. Check the wiring. Start?'))return;
    body.confirmed=true;
  }
  await genSend(body,mode+' started');
}
function buildGeneratorPanel(){
  const gen=section('Generator','wide');
  const add=el=>{ gen.body.appendChild(genWide(el)); return el; };
  const button=(id,text,cls,click)=>genEl('button',{id,textContent:text,className:cls,onclick:click});
  const buttons=(...list)=>{ const row=genEl('div',{className:'btnrow'}); row.append(...list); return add(row); };
  const hint=text=>add(genEl('div',{className:'hint',textContent:text}));

  GEN_EL.state=add(genEl('div',{id:'gen_state',textContent:'reading generator state...'}));
  GEN_EL.state.setAttribute('role','status');
  GEN_EL.state.style.cssText+=';border:2px solid var(--line);border-radius:6px;padding:7px 9px;font-weight:600;';
  const off=button('gen_off','Output off','',genOff);
  off.style.cssText='background:#3b1d1d;border-color:#7a3838;color:#ffc4c4;font-weight:600;';
  buttons(button('gen_on','Output on','primary',()=>genSend({mode:'ON'},'output on')),off);

  ['OUT','FRQ'].forEach(id=>{
    const row=menuRow(id); if(!row)return;
    const control=row.querySelector('#c_'+id), set=control.onchange;
    control.onchange=async()=>{ await set(); await genRead(); };
    gen.body.appendChild(row);
  });
  hint('Output on plays the OUT / FRQ wave. Changing OUT or FRQ also switches the output on.');

  const modeRow=add(genEl('div',{className:'row'}));
  GEN_EL.mode=genEl('select',{id:'gen_mode',onchange:genFields});
  GEN_EL.mode.style.maxWidth='260px';
  Object.keys(GEN_TABLE.modes).forEach(m=>GEN_EL.mode.appendChild(
    genEl('option',{value:m,textContent:m+(GEN_TABLE.names[m]?' - '+GEN_TABLE.names[m]:'')})));
  modeRow.style.marginTop='10px';
  modeRow.append(genEl('label',{textContent:'Other mode',htmlFor:'gen_mode'}),GEN_EL.mode);
  GEN_EL.fields=add(genEl('div',{id:'gen_fields'}));
  GEN_EL.fields.style.cssText+=';display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 18px;';
  GEN_EL.fire=button('gen_fire','Fire again','',()=>genSend({mode:'FIRE'},'fired'));
  GEN_EL.fire.style.display='none';
  buttons(button('gen_start','Start','primary',genStart),GEN_EL.fire);
  genFields();

  const wave=numberRow('wave_number','WAVE file 0-9',0,0,9); wave.style.marginTop='10px';
  gen.body.appendChild(wave);
  const load=button('wave_load','Load WAVE file','full',async()=>{
    const r=await actionPost('/api/user-wave',{number:+$('#wave_number').value});
    setStatus(r.error||(r.file+': '+r.points+' points. Set OUT to USER to play it'),r.error?'err':'live');
    await genRead();
  });
  load.style.alignSelf='end'; load.style.marginTop='10px';
  gen.body.appendChild(load);
  hint(GEN_TABLE.notice);
  PANEL_LOAD.push(genRead);
  // the scope's own keys can switch the output too
  setInterval(()=>{ if(!ACTION_BUSY&&!USB_RELEASED&&!document.hidden)genRead(); },5000);
  return gen;
}
""".replace("__GEN_TABLE__", json.dumps(_GEN_TABLE))
