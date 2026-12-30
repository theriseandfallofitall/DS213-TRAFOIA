"""gui_backup.py - the browser scope's backup and restore panel.

BACKUP.BIN stays on the scope's own USB disk: nothing is downloaded and no firmware is flashed here.
"""
import time

from ds213ctl import BACKUP_CODES

RELINK_S = 5.0        # the firmware reconnects its disk 1.5 s after answering; then the PC has to find it
MESSAGES = tuple(text[0].upper() + text[1:] + "." for text in BACKUP_CODES)
MESSAGES = (MESSAGES[0], "BACKUP.BIN is already on the scope's disk. Nothing was changed.") + MESSAGES[2:]
POWER = "Switch the scope off and on to use the restored settings."


def _message(code):
    return MESSAGES[code] if 0 <= code < len(MESSAGES) else f"Failed (code {code})."


def _result(code, done):
    if code:
        return {"ok": False, "code": code, "error": _message(code)}
    return {"ok": True, "code": 0, "msg": done}


def _settle(backend):
    """Let go of the disk while it reconnects, so the page never reads a vanishing device."""
    if backend.synthetic:
        return
    with backend.action_lock:
        _link(backend, True)
        try:
            time.sleep(RELINK_S)
        finally:
            _link(backend, False)      # if the disk is not back yet, the page's polling finds it


def _link(backend, release):
    """link() gives up when a read is under way; a link left released would stay so."""
    for _ in range(50):
        r = backend.link(release)
        if "busy" not in str(r.get("error", "")):
            return
        time.sleep(0.1)


def backup(backend, req):
    replace = req.get("replace") is True
    if replace and req.get("confirmed") is not True:
        return {"ok": False, "error": "Confirm replacing the old backup first."}
    r = backend._action_io(lambda s: _result(s.backup_to_disk(replace),
                                             "BACKUP.BIN is saved on the scope's disk. To copy it to the PC, press release USB at the top first."),
                           {"ok": False, "error": "scope not connected"})
    if "code" in r and r["code"] != 1:        # 1: nothing was written, so the disk stays
        _settle(backend)
    return r


def _restart(backend):
    for _ in range(10):
        r = backend.reboot()
        if r.get("ok") or "not sent" not in r.get("msg", ""):   # only retry what never left the PC
            break
        time.sleep(0.3)
    return r


def restore(backend, req):
    if req.get("confirmed") is not True:
        return {"ok": False, "error": "Confirm restoring the settings first."}
    r = backend._action_io(lambda s: _result(s.restore_settings(), "Settings restored. The scope is restarting."),
                           {"ok": False, "error": "scope not connected"})
    if r.get("ok"):
        boot = _restart(backend)          # outside _action_io: reboot() takes the same lock
        if not boot.get("ok"):
            return {"ok": False, "code": 0,
                    "error": f"Settings restored, but the restart failed ({boot.get('msg', 'no answer')}). {POWER}"}
    elif "code" not in r and "response" in r.get("error", ""):   # no answer: it may have been done
        r["error"] += f". If the settings were restored: {POWER}"
    return r


class Fake:
    _backup_file = False

    def backup_to_disk(self, replace=False):
        if self._backup_file and not replace:
            return 1
        self._backup_file = True
        return 0

    def restore_settings(self):
        return 0 if self._backup_file else 6


ROUTES = {"/api/backup": backup, "/api/backup/restore": restore}
BUILD = "buildBackupPanel"
JS = r"""
function buildBackupPanel(){
  const s=section('Backup','wide'); s.body.style.display='block';
  const row=document.createElement('div');
  const button=(id,text)=>{const b=document.createElement('button'); b.id=id; b.textContent=text; b.className='full'; row.appendChild(b); return b;};
  const save=button('backup_save',"Back up to the scope's USB disk");
  const restore=button('backup_restore','Restore settings from the backup');
  const msg=document.createElement('div'); msg.id='backup_msg'; msg.className='hint'; msg.setAttribute('role','status');
  const say=(text,cls)=>{msg.textContent=text; msg.style.color=cls==='err'?'var(--err)':cls==='busy'?'var(--warn)':'var(--ok)'; setStatus(text,cls);};
  const run=async(btn,busy,url,body)=>{
    const old=btn.textContent; save.disabled=restore.disabled=true; btn.textContent=busy;
    say(busy+' This can take a few minutes. Leave the scope on and plugged in.','busy');
    try{return await actionPost(url,body);}
    finally{save.disabled=restore.disabled=false; btn.textContent=old;}
  };
  const show=r=>say(r.error||r.msg,r.error?'err':'live');
  save.onclick=async()=>{
    let r=await run(save,'Backing up…','/api/backup',{});
    if(r.code===1 && confirm("The scope's disk already has a BACKUP.BIN. Replace it? To keep the old one, cancel, press release USB at the top and copy it to the PC first."))
      r=await run(save,'Backing up…','/api/backup',{replace:true,confirmed:true});
    show(r);
  };
  restore.onclick=async()=>{
    if(!confirm('Put back the settings from BACKUP.BIN and restart the scope? The current settings are lost. Firmware is not changed.'))return;
    const r=await run(restore,'Restoring…','/api/backup/restore',{confirmed:true});
    show(r);
    if(r.ok)backupRefresh();
  };
  const hint=document.createElement('div'); hint.className='hint';
  hint.textContent="BACKUP.BIN holds the whole chip and the settings. Restore puts back the settings only, not the firmware. "+
    "The file contains this scope's licence number: keep a copy on the PC and never publish it. "+
    "After a backup the scope's disk disconnects and comes back by itself.";
  s.body.append(row,msg,hint);
  return s;
}
async function backupRefresh(){          // the knobs on the page, once the restarted scope answers again
  for(let i=0;i<40;i++){
    await new Promise(done=>setTimeout(done,1000));
    try{const m=await getJSON('/api/menu'); if(m.conn && (m.conn.state==='live'||m.conn.state==='synthetic')){await refreshMenu(); return;}}catch(e){}
  }
}
"""
