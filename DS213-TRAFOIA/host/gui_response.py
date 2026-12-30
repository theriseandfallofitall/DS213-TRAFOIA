"""gui_response.py - the browser scope's frequency response panel (bode.py).

A sweep runs in its own thread inside backend._action_io, so it holds the USB link
from start to finish and goes on when the page is closed. Status and stop never
touch the device. In synthetic mode the sweep runs on a bode.SimScope.
"""
import threading
import time
import weakref

import bode

PROBES = {"set": None, "1": 1, "10": 10, "100": 100}
SIM_STEP = 0.03                     # s; long enough to see progress and to stop
BUSY_WAIT = 3.0                     # s to wait for a background read to let go of the link


class Fake:
    pass                            # SimScope's methods would clash with the other panels'


class Job:
    def __init__(self, simulated):
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.started = threading.Event()        # measuring, or already over
        self.simulated = simulated
        self.running = False
        self.restoring = False
        self.refused = False
        self.rows, self.messages, self.error = [], [], ""

    def status(self):
        with self.lock:
            return {"running": self.running, "restoring": self.restoring,
                    "stopping": self.running and self.stop.is_set(), "refused": self.refused,
                    "rows": list(self.rows), "total": len(bode.FREQS),
                    "messages": list(self.messages), "error": self.error,
                    "simulated": self.simulated}


class _Sweep(bode.Sweep):
    """bode.Sweep that hands out each row and can be stopped, but never while restoring."""

    def __init__(self, scope, job):
        super().__init__(scope, sleep=self.nap)
        self.job = job
        self.aborted = False

    def nap(self, seconds):
        if self.job.simulated:
            seconds = min(seconds, SIM_STEP)
        if self.job.restoring or self.aborted:      # restore() keeps all of its waits
            time.sleep(seconds)
            return
        # a server that is shutting down stops too, so that the settings come back
        if self.job.stop.wait(seconds) or not threading.main_thread().is_alive():
            self.job.stop.set()
            self.aborted = True                     # raise once
            raise bode.SweepError("stopped")

    def point(self, index, probe):
        row = super().point(index, probe)
        with self.job.lock:
            self.job.rows.append(row)
        return row

    def restore(self, saved):
        self.job.restoring = True
        return super().restore(saved)


_jobs = weakref.WeakKeyDictionary()         # backend -> its latest Job
_sims = weakref.WeakKeyDictionary()         # synthetic backend -> its SimScope
_start_lock = threading.Lock()


def sim_scope(backend):
    if backend not in _sims:
        _sims[backend] = bode.SimScope()
    return _sims[backend]


def _run(backend, job, probe):
    entered = []

    def report(line):
        if line.startswith("WARNING "):
            with job.lock:
                job.messages.append(line[8:])

    def measure(scope):
        entered.append(True)
        job.started.set()
        try:
            _Sweep(sim_scope(backend) if job.simulated else scope, job).run(probe, report)
        except (OSError, ValueError) as error:
            job.error = str(error) or type(error).__name__
            raise                                   # the backend drops a dead link
        except Exception as error:
            if not (job.stop.is_set() and str(error) == "stopped"):
                job.error = str(error) or type(error).__name__
        return {"ok": True}

    try:
        deadline = time.monotonic() + BUSY_WAIT
        while True:
            result = backend._action_io(measure, {"ok": False, "msg": ""})
            if entered:
                break
            reason = (result.get("error") or result.get("msg")
                      or backend.conn.get("msg") or "device not connected")
            # a trace read still had the link: nothing ran, so ask again
            if "I/O is busy" not in reason or time.monotonic() > deadline or job.stop.is_set():
                job.error, job.refused = reason, True
                break
            time.sleep(0.1)
    except Exception as error:
        job.error = job.error or str(error) or type(error).__name__
    finally:
        try:
            backend.invalidate_frame()
        finally:
            with job.lock:
                job.running = job.restoring = False
            job.started.set()


def start(backend, req):
    if req.get("confirmed") is not True:
        return {"ok": False, "error": "confirm the wiring first"}
    probe = [str(req.get(key, "set")) for key in ("probe_a", "probe_b")]
    if any(p not in PROBES for p in probe):
        return {"ok": False, "error": "probe must be set, 1, 10 or 100"}
    with _start_lock:
        old = _jobs.get(backend)
        if old and old.running:
            return {"ok": False, "error": "a sweep is already running"}
        job = _jobs[backend] = Job(bool(backend.synthetic))
        job.running = True
        # not a daemon: the interpreter waits for the settings to be put back
        threading.Thread(target=_run, args=(backend, job, tuple(PROBES[p] for p in probe)),
                         name="bode-sweep", daemon=False).start()
    job.started.wait(BUSY_WAIT + 2)
    if job.refused:
        return {"ok": False, "error": job.error}
    return {"ok": True}


def status(backend, req):
    job = _jobs.get(backend)
    return (job or Job(bool(backend.synthetic))).status()


def stop(backend, req):
    job = _jobs.get(backend)
    if job and job.running:
        job.stop.set()
    return {"ok": True}


def end_sweep(backend, timeout=90.0):
    """Stop a running sweep and wait until its settings are back. False if none was running."""
    job = _jobs.get(backend)
    if not job or not job.running:
        return False
    job.stop.set()
    deadline = time.monotonic() + timeout
    while job.running and time.monotonic() < deadline:
        time.sleep(0.05)
    return True


ROUTES = {"/api/response/start": start, "/api/response/status": status,
          "/api/response/stop": stop}
BUILD = "buildResponsePanel"
JS = r"""
const RESP_SIM='simulated RC low-pass 1 kHz';
let RESP={running:false,rows:[],simulated:false}, RESP_TIMER=null, RESP_SEQ=0;
function respEl(tag,text,cls){ const e=document.createElement(tag);
  if(text!=null)e.textContent=text; if(cls)e.className=cls; return e; }
function buildResponsePanel(){
  const s=section('Frequency response','wide'); s.id='resp_panel'; s.body.style.display='block';
  const hint=respEl('div','Wiring: OUT into the circuit, CH A on the circuit’s input, CH B on its output. '
    +'10 Hz to 20 kHz, up to a minute. Settings are put back afterwards.','hint');
  hint.style.margin='0 0 6px';
  const sim=respEl('div','','hint'); sim.id='resp_sim'; sim.style.color='var(--warn)';
  s.body.append(hint,sim);
  for(const ch of ['a','b']){
    const row=respEl('div',null,'row'), sel=respEl('select'); sel.id='resp_probe_'+ch;
    [['set','from scope'],['1','x1'],['10','x10'],['100','x100']].forEach(([v,t])=>{
      const o=respEl('option',t); o.value=v; sel.appendChild(o); });
    row.append(respEl('label','Probe on CH '+ch.toUpperCase()),sel); s.body.appendChild(row);
  }
  const br=respEl('div',null,'btnrow');
  for(const [id,text,fn] of [['resp_start','Start sweep',respStart],['resp_stop','Stop',respStop],
                             ['resp_save','Save CSV',respSave]]){
    const b=respEl('button',text,id==='resp_start'?'primary':''); b.id=id; b.onclick=fn;
    b.disabled=id!=='resp_start'; br.appendChild(b); }
  const st=respEl('div','idle','hint'); st.id='resp_status';
  const msg=respEl('div','','hint'); msg.id='resp_msg'; msg.style.cssText='color:var(--warn);margin-top:2px';
  const c=respEl('canvas'); c.id='resp_plot'; c.width=1000; c.height=600;
  c.style.cssText='aspect-ratio:1000/600;margin-top:8px';
  const tab=respEl('table'); tab.id='resp_table';
  tab.style.cssText='width:100%;border-collapse:collapse;font-size:11px;margin-top:6px';
  s.body.append(br,st,msg,c,tab);
  respShow(s);
  PANEL_LOAD.push(respPoll);        // picks up a sweep that is already running
  return s;
}
function respShow(root){
  const q=id=>root?root.querySelector('#'+id):$('#'+id), r=RESP, n=r.rows.length;
  q('resp_start').disabled=r.running;
  q('resp_stop').disabled=!r.running||!!r.stopping||!!r.restoring;
  q('resp_save').disabled=r.running||!n;
  q('resp_sim').textContent=r.simulated?'Synthetic mode: '+RESP_SIM+', not a measurement.':'';
  let text='idle';
  if(r.running) text=r.restoring?'putting your settings back…'
    :r.stopping?'stopping…':`measuring ${n+1>r.total?r.total:n+1} of ${r.total}…`;
  else if(r.error) text=(r.refused?'not started: ':'failed: ')+r.error;
  else if(n) text=n<r.total?`stopped after ${n} of ${r.total} points`:`done, ${n} points`;
  q('resp_status').textContent=text;
  q('resp_status').style.color=!r.running&&r.error?'var(--err)':'';
  q('resp_msg').textContent=(r.messages||[]).join(' · ');
  const tab=q('resp_table'); tab.textContent='';
  if(n){
    const line=(cells,tag)=>{ const tr=respEl('tr');
      cells.forEach((v,i)=>{const td=respEl(tag,v);
        td.style.cssText='padding:1px 4px;border-bottom:1px solid var(--line);text-align:'+(i<4?'right':'left')
          +(i===4&&tag==='td'?';color:var(--warn)':'');
        tr.appendChild(td);}); tab.appendChild(tr); };
    line(['Hz','Gain dB','In Vpk','Out Vpk','Note'],'th');
    r.rows.forEach(p=>line([String(p.freq_hz),p.gain_db==null?'--':p.gain_db.toFixed(2),
      p.vin_peak_v.toFixed(3),p.vout_peak_v.toFixed(3),p.note],'td'));
  }
  respPlot(q('resp_plot'));
}
function respPlot(c){
  const g=c.getContext('2d'), W=c.width, H=c.height, L=84, T=44, R=30, B=72;
  const pts=RESP.rows.filter(p=>p.gain_db!=null), gains=pts.map(p=>p.gain_db);
  const hi=pts.length?10*Math.ceil((Math.max(...gains)+3)/10):10;
  const lo=pts.length?10*Math.floor((Math.min(...gains)-3)/10):-40;
  const x=f=>L+(W-L-R)*Math.log10(f/10)/Math.log10(2000), y=v=>T+(H-T-B)*(hi-v)/(hi-lo);
  const line=(a,b,cc,d)=>{g.beginPath();g.moveTo(a,b);g.lineTo(cc,d);g.stroke();};
  g.fillStyle='#04060a'; g.fillRect(0,0,W,H);
  g.font='21px ui-monospace,monospace'; g.lineWidth=1.5; g.strokeStyle='#1b2530'; g.fillStyle='#9fb0c0';
  g.textAlign='center'; g.textBaseline='top';
  [10,20,50,100,200,500,1000,2000,5000,10000,20000].forEach(f=>{
    line(x(f),T,x(f),H-B); g.fillText(f>=1000?f/1000+'k':String(f),x(f),H-B+10); });
  g.fillText('frequency (Hz)',(L+W-R)/2,H-30);
  g.textAlign='right'; g.textBaseline='middle';
  const step=hi-lo>80?20:10;
  for(let v=lo;v<=hi;v+=step){ line(L,y(v),W-R,y(v)); g.fillText(String(v),L-10,y(v)); }
  g.textAlign='left'; g.fillText('gain B/A (dB)'+(RESP.simulated?' - '+RESP_SIM:''),12,20);
  g.strokeStyle='#50a0ff'; g.lineWidth=4; g.beginPath();
  pts.forEach((p,i)=>g[i?'lineTo':'moveTo'](x(p.freq_hz),y(p.gain_db))); g.stroke();
  g.strokeStyle=g.fillStyle='#ffdc3c'; g.lineWidth=2.5;
  pts.forEach(p=>{g.beginPath();g.arc(x(p.freq_hz),y(p.gain_db),7,0,2*Math.PI);
    if(p.note){g.fillStyle='#04060a';g.fill();g.stroke();g.fillStyle='#ffdc3c';}else g.fill();});
}
async function respPoll(){
  clearTimeout(RESP_TIMER); RESP_TIMER=null;
  const seq=++RESP_SEQ, was=RESP.running;
  let r; try{ r=await postJSON('/api/response/status',{}); }catch(e){ r=null; }
  if(seq!==RESP_SEQ)return;           // a newer poll owns the timer
  if(r&&r.rows){
    RESP=r; respShow();
    if(r.running) setStatus(`frequency sweep ${r.rows.length}/${r.total}`,'busy');
    else if(was){
      setStatus(r.error?'sweep: '+r.error:(r.messages.length?'sweep ended with warnings':'sweep ended, settings restored'),
                r.error?'err':(r.messages.length?'busy':'live'));
      refreshMenu();
    }
  }
  if(RESP.running) RESP_TIMER=setTimeout(respPoll,700);
}
async function respStart(){
  if(!confirm('Wiring: OUT into the circuit, CH A on its input, CH B on its output.\n\n'
    +'OUT switches on (0-3 V). Connect OUT to inputs only and do not short it.\n\nStart the sweep?'))return;
  $('#resp_start').disabled=true;
  const r=await actionPost('/api/response/start',
    {confirmed:true,probe_a:$('#resp_probe_a').value,probe_b:$('#resp_probe_b').value});
  if(r.error){ setStatus('sweep: '+r.error,'err'); $('#resp_start').disabled=RESP.running;
    $('#resp_status').textContent='not started: '+r.error; return; }
  RESP.running=true; respPoll();
}
async function respStop(){          // postJSON: Stop must get through while another action is busy
  $('#resp_stop').disabled=true;
  try{ const r=await postJSON('/api/response/stop',{}); if(r.error)setStatus('stop: '+r.error,'err'); }
  catch(e){ setStatus('stop: '+e,'err'); }
  respPoll();
}
function respCSV(){
  let t='# DS213 frequency response, '+(RESP.simulated?'SIMULATED RC low-pass 1000 Hz':'measured')+'\n'
    +'freq_hz,gain_db,vin_peak_v,vout_peak_v,vdiv_a,vdiv_b,note\n';
  RESP.rows.forEach(p=>{ t+=[p.freq_hz,p.gain_db==null?'':p.gain_db.toFixed(2),p.vin_peak_v.toFixed(5),
    p.vout_peak_v.toFixed(5),p.vdiv_a,p.vdiv_b,'"'+p.note+'"'].join(',')+'\n'; });
  return t;
}
function respSave(){
  const a=document.createElement('a'), u=URL.createObjectURL(new Blob([respCSV()],{type:'text/csv'}));
  a.href=u; a.download='bode.csv'; a.click(); setTimeout(()=>URL.revokeObjectURL(u),1000);
}
"""
