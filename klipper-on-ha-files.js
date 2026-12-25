// Klipper on HA – native Lovelace card for the signed-in HA administrator.
// No external libraries or endpoints. Read-only refresh, no queue or POST retry.
const TAG = "klipper-on-ha-files";
const LIST = "server/files/list?root=gcodes";
const QUERY = "printer/objects/query?webhooks=state&print_stats=state&pause_resume=is_paused&virtual_sdcard=is_active&idle_timeout=state&gcode_macro%20MP_SENSOR_BEREIT=aktiv&configfile=save_config_pending&manual_probe=is_active&extruder=temperature,target&heater_bed=temperature,target&motion_report=live_velocity";
const fmt = new Intl.DateTimeFormat("de-DE", {dateStyle:"short",timeStyle:"short"});

function jobs(rows) {
  if (!Array.isArray(rows)) throw Error();
  return rows.filter(f => typeof f?.path === "string" && /\.(gcode|gco|g)$/i.test(f.path)
    && !/[\x00-\x1f\x7f"\\;\u202a-\u202e\u2066-\u2069]/.test(f.path)
    && f.path.trim() === f.path && f.path.split("/").every(p => p && !p.startsWith("."))
    && Number.isSafeInteger(f.size) && f.size > 0 && Number.isFinite(f.modified))
    .sort((a,b) => b.modified-a.modified || a.path.localeCompare(b.path, "de"));
}
function same(a,b) { return a && b && a.path===b.path && a.size===b.size && a.modified===b.modified; }
function locked(q) {
  if (q?.webhooks?.state!=="ready") return "Drucker nicht bereit.";
  if (q["gcode_macro MP_SENSOR_BEREIT"]?.aktiv!==0 || q.manual_probe?.is_active!==false)
    return "Kalibrierung oder Sensor aktiv. Start gesperrt.";
  if (q.configfile?.save_config_pending!==false) return "Konfiguration noch nicht gespeichert.";
  if (q.virtual_sdcard?.is_active!==false || q.pause_resume?.is_paused!==false ||
      !["standby","complete","cancelled"].includes(q.print_stats?.state) ||
      !["Idle","Ready"].includes(q.idle_timeout?.state) || q.motion_report?.live_velocity!==0)
    return "Drucker beschäftigt. Kein weiterer Start möglich.";
  // The printer's start macro controls heating and the permitted temperature range.
  if (![q.extruder,q.heater_bed].every(h => Number.isFinite(h?.temperature) && h.temperature>0 &&
      Number.isFinite(h.target) && h.target>=0))
    return "Temperatur oder Sollwert von Düse oder Bett fehlt oder ist ungültig.";
  return "";
}

class KlipperFiles extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.shadowRoot.innerHTML = `
    <ha-card>
      <style>
        ha-card{padding:18px 16px 16px;color:var(--primary-text-color);font-size:14px}
        header,.line{display:flex;align-items:center;gap:10px}
        header{justify-content:space-between}
        h2{margin:0;line-height:1.35;font-size:19px;font-weight:500}
        button{font:inherit;font-weight:500;cursor:pointer;background:var(--secondary-background-color);border:0;
          color:var(--primary-text-color);border-radius:14px;min-height:44px;padding:8px 14px}
        button:focus-visible,input:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
        button:disabled{opacity:.52;cursor:default}
        button:hover:enabled{box-shadow:inset 0 0 0 1px var(--primary-color)}
        #refresh{width:44px;padding:0;border-radius:50%;background:none;color:var(--primary-color)}
        #list{max-height:274px;overflow:auto;overscroll-behavior:contain}
        .file{display:flex;box-sizing:border-box;gap:10px;align-items:center;text-align:left;width:100%;margin:4px 0;padding:12px}
        .file[aria-pressed=true]{box-shadow:inset 0 0 0 2px var(--primary-color);color:var(--primary-color)}
        .file span{min-width:0;flex:1}
        small,#info,#result,.sub{display:block;color:var(--secondary-text-color);font-size:13px;font-weight:400;line-height:1.55}
        #info,#result:not(:empty),#warn:not(:empty){margin-top:8px}
        #warn{color:var(--primary-text-color);font-size:13px;line-height:1.5}
        #confirm{border-top:1px solid var(--divider-color);padding-top:12px;margin-top:12px}
        bdi,strong{overflow-wrap:anywhere;white-space:pre-wrap}
        input{width:20px;height:20px;flex-shrink:0;accent-color:var(--primary-color)}
        label{line-height:1.45;cursor:pointer;margin:14px 0}
        #go{flex:auto;background:var(--primary-color);color:var(--text-primary-color,#fff)}
        [hidden]{display:none!important}
      </style>
      <header><h2>Druckdateien</h2><button id="refresh" title="Aktualisieren" aria-label="Dateiliste aktualisieren"><ha-icon icon="mdi:refresh"></ha-icon></button></header>
      <div id="list"></div>
      <div id="info" role="status">Dateien werden geladen …</div>
      <div id="warn"></div>
      <div id="confirm" hidden>
        <div class="sub">Ausgewählt</div><strong id="filename" dir="auto"></strong>
        <label class="line"><input type="checkbox" id="safe">Ich bin am Drucker und beaufsichtige den Druck. Datei und Material passen, Sensor ist ab, Glas ist leer und fest, Düse und Fahrweg sind frei.</label>
        <div class="line"><button id="cancel">Abbrechen</button><button id="go" disabled>Druck starten</button></div>
      </div>
      <div id="result" role="status"></div>
    </ha-card>`;
    this.el=id=>this.shadowRoot.getElementById(id);
    this.el("refresh").onclick=()=>this.read();
    this.el("cancel").onclick=()=>this.choose(null);
    this.el("safe").onchange=()=>this.update();
    this.el("go").onclick=()=>this.start();
    this.visibility=()=>{ if (document.hidden) this.choose(null); else this.read(); };
    this.files=[];
    this.block="Status wird geprüft.";
  }
  setConfig(config) {
    const slug=config.slug || "local_mp_delta_pro";
    if (!/^(local|[0-9a-f]{8})_mp_delta_pro$/.test(slug)) throw Error("App-Slug für Klipper on HA prüfen.");
    if (slug!==this.slug) { this.slug=slug; this.reset(); this.read(); }
  }
  getCardSize() { return 5; }
  set hass(v) {
    const changed=this.ha?.user?.id!==v?.user?.id || this.ha?.user?.is_admin!==v?.user?.is_admin;
    this.ha=v;
    if (changed) { this.reset(); this.read(); }
  }
  connectedCallback() {
    document.addEventListener("visibilitychange",this.visibility);
    clearInterval(this.interval);
    this.interval=setInterval(()=>this.read(),15000);
    this.read();
  }
  disconnectedCallback() {
    document.removeEventListener("visibilitychange",this.visibility);
    clearInterval(this.interval);
    this.reset();
  }
  reset() {
    this.rev=(this.rev||0)+1;
    this.base=null;
    this.busy=false;
    this.files=[];
    this.block="Status wird geprüft.";
    this.el("list").replaceChildren();
    this.el("info").textContent="Dateien werden geladen …";
    this.el("result").textContent="";
    this.choose(null);
  }
  allowed(id) {
    return this.isConnected && this.ha?.user?.is_admin===true && this.slug && !document.hidden && id===this.rev;
  }
  async app(id) {
    if (!this.allowed(id)) throw Error();
    if (this.base) return this.base;
    const slug=this.slug;
    const info=await this.ha.callWS({type:"supervisor/ingress/info",slug});
    if (info.slug!==slug || info.state!=="started" || !/^\/api\/hassio_ingress\/[a-zA-Z0-9_-]+\/?$/.test(info.ingress_url) || !this.allowed(id)) throw Error();
    // Request the current user's normal HA ingress access, like the app panel.
    const {session}=await this.ha.callWS({type:"supervisor/ingress/session",slug});
    if (!this.allowed(id) || typeof session!=="string" || !/^[a-zA-Z0-9._~=-]+$/.test(session)) throw Error();
    document.cookie="ingress_session="+session+";path=/api/hassio_ingress/;SameSite=Strict"+(location.protocol==="https:"?";Secure":"");
    return this.base=info.ingress_url.replace(/\/?$/,"/");
  }
  async api(id,base,path,post=false) {
    if (!this.allowed(id)) throw Error();
    const res=await fetch(base+path,{method:post?"POST":"GET",credentials:"same-origin",mode:"same-origin",
      cache:"no-store",redirect:"error",referrerPolicy:"no-referrer",signal:AbortSignal.timeout(post?30000:8000)});
    if (!res.ok) throw Error();
    const data=await res.json();
    if (data.error || data.result==null) throw Error();
    return data.result;
  }
  async snapshot(id) {
    const base=await this.app(id);
    const [list,query]=await Promise.all([this.api(id,base,LIST),this.api(id,base,QUERY).catch(()=>null)]);
    return {base,files:jobs(list),block:locked(query?.status)};
  }
  async read() {
    if (!this.isConnected || !this.ha || !this.slug || this.busy || this.sending || document.hidden) return;
    if (!this.ha.user?.is_admin) { this.el("info").textContent="Nur für Administratoren verfügbar."; return; }
    const id=this.rev;
    this.busy=true;
    this.update();
    try {
      const {files,block}=await this.snapshot(id);
      if (!this.allowed(id)) return;
      this.block=block;
      if (this.sel && (block || !files.some(f=>same(f,this.sel)))) this.choose(null);
      if (files.length!==this.files.length || files.some((f,i)=>!same(f,this.files[i]))) this.draw(files);
      this.el("info").textContent=files.length ? files.length+(files.length===1?" Datei":" Dateien")+" · Neueste zuerst" :
        "Noch keine Druckdateien. Lade den geslicten G-Code in Mainsail unter „Dateien“ hoch.";
    } catch {
      if (this.rev!==id) return;
      this.base=null;
      this.block="Start gesperrt.";
      this.choose(null);
      this.draw([]);
      this.el("info").textContent="Dateiliste nicht erreichbar. App und Berechtigung in Home Assistant prüfen.";
    } finally { if (id===this.rev) { this.busy=false; this.update(); } }
  }
  draw(files) {
    this.files=files;
    this.el("list").replaceChildren(...files.map(f=>{
      const btn=document.createElement("button"), icon=document.createElement("ha-icon");
      btn.className="file"; icon.setAttribute("icon","mdi:file-cog-outline");
      const span=document.createElement("span"), name=document.createElement("bdi"), meta=document.createElement("small");
      name.textContent=f.path;
      const size=f.size<1048576 ? Math.ceil(f.size/1024)+" KB" : (f.size/1048576).toFixed(1).replace(".",",")+" MB";
      meta.textContent=size+" · "+fmt.format(new Date(f.modified*1000));
      span.append(name,meta); btn.append(icon,span);
      btn.onclick=()=>this.choose(same(f,this.sel)?null:f);
      return btn;
    }));
  }
  choose(f) {
    clearTimeout(this.expires);
    this.sel=f;
    this.deadline=0;
    this.el("safe").checked=false;
    this.el("confirm").hidden=!f;
    this.el("filename").textContent=f?.path || "";
    if (f) {
      this.el("result").textContent="";
      this.deadline=Date.now()+60000;
      this.expires=setTimeout(()=>this.choose(null),60000);
    }
    this.update();
  }
  update() {
    const stop=this.sending || this.busy;
    this.el("warn").textContent=this.block;
    this.el("refresh").disabled=!!stop;
    Array.from(this.el("list").children).forEach((btn,i)=>{
      btn.disabled=!!(stop || this.block);
      btn.setAttribute("aria-pressed",same(this.files[i],this.sel)?"true":"false");
    });
    this.el("go").disabled=!!(stop || this.block || !this.sel || !this.el("safe").checked);
    this.el("safe").disabled=this.el("cancel").disabled=!!this.sending;
  }
  async start() {
    const id=this.rev, file=this.sel;
    if (!file || this.sending || this.busy || this.block || !this.el("safe").checked || !this.allowed(id) || Date.now()>this.deadline) return;
    this.sending=true;
    this.update();
    let posted=false;
    try {
      const {files,base,block}=await this.snapshot(id);
      if (block || !this.allowed(id) || this.sel!==file || !this.el("safe").checked || Date.now()>this.deadline ||
          !files.some(f=>same(f,file))) throw Error();
      posted=true;
      const ok=await this.api(id,base,"printer/print/start?filename="+encodeURIComponent(file.path),true);
      if (ok!=="ok" || id!==this.rev) throw Error();
      this.el("result").textContent="Druckauftrag übergeben · "+file.path;
    } catch {
      if (this.rev===id) this.el("result").textContent=posted
        ? "Start nicht bestätigt. Bitte erst in Mainsail den Status prüfen."
        : "Kein Start. Datei, Verbindung oder Druckerstatus hat sich geändert.";
    } finally {
      this.sending=false;
      if (this.rev===id) { this.choose(null); this.read(); }
    }
  }
}
if (!customElements.get(TAG)) customElements.define(TAG,KlipperFiles);
