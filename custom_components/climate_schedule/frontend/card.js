const paths = {
  sun: 'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0',
  moon:'M21 14A9 9 0 0 1 10 3a9.2 9.2 0 1 0 11 11Z',
  rise:'M2 17h20M4 21h16M6 17a6 6 0 0 1 12 0M12 4v4M5 9 3 7m16 2 2-2',
  lamp:'M4 15 8 4h8l4 11ZM12 15v6m-4 0h8',
  leaf:'M21 3C18 6 3 1 4 14c1 9 19 10 17-11ZM3 21l12-11',
  snow:'M12 2v20M3 7l18 10M3 17 21 7M9 4l3 3 3-3M9 20l3-3 3 3M3 11l4-2-1-4M18 19l-1-4 4-2M6 19l1-4-4-2M21 11l-4-2 1-4',
  next:'M9 5l7 7-7 7', check:'M5 12l5 5L20 7', add:'M12 4v16M4 12h16',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2',
  home:'M3 10l9-7 9 7v11h-7v-7h-4v7H3Z',
  temp:'M9 13V5a3 3 0 0 1 6 0v8a5 5 0 1 1-6 0ZM12 9v9m5-11h4m-4 4h3',
  sliders:'M3 7h3m4 0h11M3 17h11m4 0h3M6 5h4v4H6ZM14 15h4v4h-4Z',
  cloud:'M6 18a4 4 0 0 1 0-8 6 6 0 0 1 12 0 4 4 0 0 1 0 8Z',
}
const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const pad = n => String(n).padStart(2,'0')
const time = m => `${pad(Math.floor(m/60))}:${pad(m%60)}`
const display = m => `${Math.floor(m/60)%12 || 12}:${pad(m%60)} ${m<720?'AM':'PM'}`
const minutes = t => Number(t.slice(0,2))*60 + Number(t.slice(3,5))
const floors = {down:'Downstairs',up:'Upstairs'}
const modes = {heat_cool:'Heat/Cool', heat:'Heat', cool:'Cool'}
const seasons = {heat:'snow',cool:'sun',heat_cool:'leaf'}
const presetMode = p => {
  const unique = new Set([...p.down,...p.up].map(row=>row.mode))
  return unique.size===1 ? p.down[0].mode : 'mixed'
}
const modeLabel = p => modes[presetMode(p)] ?? 'Mixed modes'
const periods = ['rise','sun','lamp','moon','clock']
// Use the same inherited color pair for each segment and its window icon.
// Leave token resolution to CSS so palette updates never rebuild an open form.
const tone = i => 'tone-'+(i%6)
const targets = (r,mode=r.mode) => `<span class="heat">${mode==='cool'?'—':r.heat+'°'}</span><span class="cool">${mode==='heat'?'—':r.cool+'°'}</span>`
const tabs = (group,values,selected) => `<div class="tabs">${Object.entries(values).map(([key,label])=>`<button data-action="${group}" data-key="${key}" aria-pressed="${key===selected}">${label}</button>`).join('')}</div>`
const toggle = (key,label,value) => `<button class="switch" role="switch" aria-label="${label}" aria-checked="${value}" data-action="${key}"></button>`
const options = (obj, selected) => Object.entries(obj).map(([k,v])=>`<option value="${k}" ${selected===k?'selected':''}>${v}</option>`).join('')
const tempFields = r => `<div class="fields">${['heat','cool'].map(k=>`<label>${modes[k]} to (°F)<input type="number" name="${k}" min="40" max="95" step="0.5" required value="${r[k]}"></label>`).join('')}</div>`
const modeFields = r => `<label>Mode<select name="mode">${options(modes,r.mode)}</select></label>${tempFields(r)}`
const targetText = r => [r.mode!=='cool' && `Heat to ${r.heat}°`,r.mode!=='heat' && `Cool to ${r.cool}°`].filter(Boolean).join(' · ')
function showTargets(form,mode){
  for(const k of ['heat','cool']){
    const field = form.elements[k]
    field.disabled = mode!=='heat_cool' && k!==mode
    field.closest('label').hidden = field.disabled
  }
}
const titleField = v => `<label>Name<input name="name" maxlength="36" required value="${esc(v)}"></label>`
const removal = text => `<button type="button" class="danger" data-remove>${text}</button>`
const head = first => `<div class="caption"><span>${first}</span><span>Heat</span><span>Cool</span></div>`

class ClimateSchedule extends HTMLElement {
  constructor(){
    super()
    this.root = this.attachShadow({mode:'open'})
    this.root.innerHTML = `<link rel="stylesheet" href="${new URL('style.css',import.meta.url)}"><main>Loading schedule…</main><dialog></dialog><div class="toast" role="status"></div>`
    this.main = this.root.querySelector('main')
    this.dialog = this.root.querySelector('dialog')
    this.tab = 'daily'
    this.floor = 'down'
    this.main.addEventListener('click',e=>{
      const button = e.target.closest('button[data-action]')
      if(button && !this.busy) this.clickAction(button.dataset.action,button.dataset.key)
    })
    this.main.addEventListener('pointerdown',e=>this.drag(e))
    this.main.addEventListener('keydown',e=>this.moveKey(e))
  }
  setConfig(){}
  getCardSize(){return 13}
  set hass(hass){
    this._hass=hass
    this.toggleAttribute('dark',!!hass.themes?.darkMode)
    this.watchActions()
    if(this.isConnected && !this.data && !this.busy && !this.failed) this.load()
  }
  connectedCallback(){
    this.watchActions()
    if(this.hasAttribute('preview') || this._hass) this.load()
  }
  disconnectedCallback(){
    this.subscription?.then(stop=>stop()).catch(()=>{})
    this.subscription=null
  }
  watchActions(){
    const connection=this._hass?.connection
    if(!this.isConnected || this.subscription || !connection?.subscribeEvents)return
    this.subscription=connection.subscribeEvents(async()=>{
      try{
        const latest=await this.request()
        if(this.data && !this.busy && (latest.revision>this.data.revision || JSON.stringify(latest.status)!==JSON.stringify(this.data.status))){
          // Preserve open edits and let the server reject conflicting revisions.
          if(this.dialog.open && JSON.stringify(latest.config)!==JSON.stringify(this.config)){
            this.notice('Schedules changed. Reload before editing.')
            return
          }
          if(JSON.stringify(latest.config)!==JSON.stringify(this.config))this.selected=latest.config.active
          this.data=latest
          this.render()
        }
      }catch(e){this.notice(e.message)}
    },'climate_schedule_window_applied')
    this.subscription.catch(()=>this.notice('Reload to see automation updates.'))
  }
  async request(action){
    if(this._hass || !this.hasAttribute('preview')){
      return this._hass.callWS({type:'climate_schedule/preview',...(action?{action}:{})})
    }
    const res=await fetch('/api',action?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(action)}:{})
    const data=await res.json()
    if(!res.ok) throw Error(data.error)
    return data
  }
  async load(){
    this.busy=true
    try{
      this.data=await this.request()
      this.selected=this.config.active
      this.failed=false
      this.render()
    }catch(e){
      this.failed=true
      this.main.innerHTML=`<p>${esc(e.message)}</p><button data-action="reload">Retry</button>`
    }finally{this.busy=false}
  }
  get config(){return this.data.config}
  get preset(){return this.config.presets[this.selected]}
  get rows(){return this.preset[this.floor]}
  notice(message){
    const toast=this.root.querySelector('.toast')
    toast.textContent=message
    clearTimeout(this.timer)
    this.timer=setTimeout(()=>toast.textContent='',2600)
  }
  async commit(action,after){
    if(this.busy)return
    this.busy=true
    try{
      this.data=await this.request({...action,revision:this.data.revision})
      this.dialog.close()
      after?.()
      this.render()
    }catch(e){
      if(this.dialog.open) this.dialog.querySelector('.error').textContent=e.message
      else {this.render();this.notice(e.message)}
    }finally{this.busy=false}
  }
  save(config,after,enable_live=false){return this.commit({type:'save',config,client:2,enable_live},after)}
  status(){
    const status=this.data.status
    if(!status)return ''
    if(!status.configured)return '<p class="status">Preview only · Choose entities under Settings → Devices &amp; services → Climate Schedule → Configure.</p>'
    const label=this.config.on?(status.away?'Live · Away':'Live · Daily schedule'):'Schedule off · Only explicit Apply window calls can change a thermostat.'
    const errors=Object.entries(status.errors||{}).map(([f,msg])=>`<small class="error">${floors[f]} · ${esc(msg)}</small>`).join('')
    return `<p class="status">${label}${errors}</p>`
  }
  render(){
    this.main.innerHTML=`<header class="line spread"><h1>Climate schedule</h1>
      <button data-action="simulate">${icon('sliders')}Simulate</button></header>
      ${this.status()}
      ${tabs('tab',{daily:'Daily',presets:'Presets',away:'Away'},this.tab)}
      ${this[this.tab]()}
      ${this.data.sim.show_summary===false?'':this.summary()}`
    if(this.tab==='daily')this.paint(this.rows)
  }
  summary(){
    const {sim,result}=this.data
    return `<section class="panel sim">
      <div class="line spread"><b>Simulation · ${display(sim.time)}</b><button data-action="simulate">${result.empty?'Away':'Home'} · ${sim.outdoor===null?'Offline':sim.outdoor+'°F'} ${icon('next')}</button></div>
      ${Object.entries(floors).map(([f,name])=>{
        const r=result[f]
        return `<div class="line"><div>${name}<small>${esc(r.source)}${r.heat===null&&r.cool===null?'':' · '+modes[r.mode]}</small></div><b>${[r.heat,r.cool].filter(t=>t!==null).map(n=>n+'°').join(' / ')}</b><button data-action="manual" data-key="${f}" aria-label="Adjust ${name}" ${this.config.on?'':'disabled'}>${icon('sliders')}</button></div>`
      }).join('')}
      <button class="apply-window" data-action="applyWindow">${icon('clock')} Apply window</button>
      <small>Preview only · No thermostat commands</small></section>`
  }
  daily(){
    const p=this.preset, active=this.selected===this.config.active
    return `<div class="row schedule">
      <button class="line preset-editor" data-action="editPreset">${icon(seasons[presetMode(p)]??'leaf')}
        <span><span class="preset-name">${esc(p.name)}</span><small>${modeLabel(p)} · ${active?(this.config.on?'Active':'Off'):'Editing inactive preset'}</small></span>
      </button>
      ${active?toggle('on','Enable schedule',this.config.on):'<button data-action="return">Exit edit</button>'}</div>
      ${tabs('floor',floors,this.floor)}
      <div class="section line spread"><h2>Every day</h2><p id="hint">Drag or tap to edit</p></div>
      <div class="axis"><span>12a</span><span>6a</span><span>12p</span><span>6p</span><span>12a</span></div>
      <div class="track"><div class="bar"></div>${this.rows.map((r,i)=>`<button class="handle" data-index="${i}" data-action="window" data-key="${i}" aria-label="Edit ${esc(r.name)} at ${display(r.start)}"></button>`).join('')}</div>
      ${head('Start')}
      ${this.rows.map((r,i)=>`<button class="row gridrow" data-action="window" data-key="${i}">
        <span class="line"><span class="dot ${tone(i)}">${icon(r.name.toLowerCase()==='sleep'?'moon':periods[Math.min(i,4)])}</span>
        <div>${esc(r.name)}<small class="detail"><span class="start">${display(r.start)}</span><span>${modes[r.mode]}</span></small></div></span>
        ${targets(r)}${icon('next')}</button>`).join('')}
      <button class="add" data-action="window" data-key="-1">${icon('add')} Add window</button>`
  }
  paint(rows){
    const widths=[rows[0].start,...rows.map((r,i)=>(rows[i+1]?.start??1440)-r.start)]
    this.main.querySelector('.bar').innerHTML=widths.map((w,i)=>`<i class="${tone(i?i-1:rows.length-1)}" style="width:${w/14.4}%"></i>`).join('')
    this.main.querySelectorAll('.handle').forEach((node,i)=>node.style.left=rows[i].start/14.4+'%')
  }
  presets(){
    const c=this.config,p=this.preset
    return `<div class="section"><h2>Seasonal presets</h2><p>Each floor has its own windows and modes</p></div>
      ${c.presets.map((item,i)=>`<button class="row ${i===this.selected?'picked':''}" data-action="select" data-key="${i}">
        ${icon(seasons[presetMode(item)]??'leaf')}<div>${esc(item.name)}<small>${modeLabel(item)}</small></div>
        ${i===c.active?'<span>'+icon('check')+' Active</span>':icon('next')}</button>`).join('')}
      <button class="add" data-action="new">${icon('add')} New preset</button>
      <section class="panel info"><h3>${esc(p.name)} preview</h3>
      ${Object.entries(floors).map(([f,name])=>`<div class="line spread"><span>${name}</span><span>${p[f].length} windows</span></div>`).join('')}</section>
      <div class="actions"><button class="secondary" data-action="editPreset">Edit</button><button class="secondary" data-action="copy">Duplicate</button></div>
      ${this.selected!==c.active?`<button class="primary wide actions" style="display:block" data-action="activate">Activate ${esc(p.name)}</button><small>${esc(c.presets[c.active].name)} stays selected until you switch.</small>`:''}`
  }
  away(){
    const c=this.config,{sim,result}=this.data
    const index=sim.outdoor===null?null:result.band??c.ranges.filter(r=>r.start!==null&&r.start<=sim.outdoor).length
    const match=c.ranges[index]
    return `<div class="line section"><div><h2>Away settings</h2><p>Both floors · All presets</p></div>${toggle('away','Enable Away',c.away)}</div>
      <div class="row picked">${icon('cloud')}<div>${match?`Simulation · ${sim.outdoor}°F<small>${result.band===null?'Preview':'Away active'} · ${targetText(match)}</small>`:'Simulation · Station offline<small>Daily fallback</small>'}</div></div>
      ${head('Outside')}
      ${c.ranges.map((r,i)=>{
        const next=c.ranges[i+1]
        const range=r.start===null?(next?`Below ${next.start}°F`:'All temperatures'):next?`${r.start} to <${next.start}°F`:`${r.start}°F and up`
        return `<button data-action="range" data-key="${i}" class="row gridrow ${index===i?'picked':''}"><span class="range-label">${esc(range)}<small>${modes[r.mode]}</small></span>${targets(r)}${icon('next')}</button>`
      }).join('')}
      <button class="add" data-action="range" data-key="-1">${icon('add')} Add range</button>
      <div class="info"><h3>How it works</h3><p>${icon('home')}When everyone is away, the matching range sets both floors’ mode and targets. The first arrival restores each floor’s schedule.</p>
      <p>${icon('temp')}Switches ranges 1°F past a boundary.</p><p>${icon('clock')}Checks the station every minute and when it updates. Uses daily schedules if the station is offline.</p></div>`
  }
  clickAction(a,key){
    const c=structuredClone(this.config)
    const i=Number(key)
    if(a==='reload') return this.load()
    if(a==='tab'){
      if(key==='daily' && this.tab!=='daily') this.selected=c.active
      this.tab=key
    }else if(a==='select') this.selected=i
    else if(a==='floor') this.floor=key
    else if(a==='return') this.selected=c.active
    else if(a==='on'||a==='away'){
      c[a]=!c[a]
      if(a==='on' && c.on && this.data.status?.configured){
        return this.form('Turn on scheduling?',`<p>${esc(c.presets[c.active].name)} will control both thermostats immediately using the real time, people and weather station. Disable competing schedules first.</p><p>Simulated conditions never control thermostats.</p>`,
          ()=>this.save(c,null,true),'Turn on')
      }
      return this.save(c)
    }else if(a==='activate'){
      c.active=this.selected
      return this.save(c,()=>{this.tab='daily';this.notice(c.on?'Preset activated':'Preset selected · Schedule off')})
    }else if(a==='window') return this.editWindow(i,c)
    else if(a==='range') return this.editRange(i,c)
    else if(a==='simulate') return this.simulate()
    else if(a==='applyWindow') return this.applyWindow()
    else if(a==='manual') return this.manual(key)
    else return this.editPreset(a,c)
    this.render()
  }
  form(title,html,submit,save='Save',remove){
    this.dialog.innerHTML=`<form><h2>${esc(title)}</h2>${html}
      <p class="error" role="alert"></p>
      <div class="actions"><button type="button" class="secondary" data-cancel>Cancel</button><button class="primary" type="submit">${save}</button></div></form>`
    const f=this.dialog.querySelector('form')
    f.querySelector('[data-cancel]').onclick=()=>this.dialog.close()
    const del=f.querySelector('[data-remove]')
    if(del)del.onclick=()=>{
      if(del.dataset.confirm)remove()
      else{del.dataset.confirm='1';del.textContent='Confirm removal'}
    }
    if(f.elements.mode){
      f.elements.mode.onchange=()=>showTargets(f,f.elements.mode.value)
      f.elements.mode.onchange()
    }
    f.onsubmit=e=>{
      e.preventDefault()
      const values=Object.fromEntries(new FormData(f))
      if('name' in values) values.name=values.name.trim()
      for(const k of ['heat','cool','start','outdoor'])if(k in values)values[k]=Number(values[k])
      submit(values)
    }
    this.dialog.setAttribute('aria-label',title)
    this.dialog.showModal()
    return f
  }
  editWindow(i,c){
    const base=c.presets[this.selected][this.floor]
    // Suggest an unused time half way through the longest existing window.
    const gaps=base.map((r,n)=>(base[n+1]?.start??(1440+base[0].start))-r.start)
    const longest=gaps.indexOf(Math.max(...gaps))
    const suggested=(base[longest].start+Math.floor(gaps[longest]/2))%1440
    const row=base[i]??{...base[longest],name:'',start:suggested}
    this.form(i<0?'Add window':'Edit window',
      `<p>${floors[this.floor]} · ${esc(this.preset.name)}</p>
      ${titleField(row.name)}<label>Starts at<input type="time" required name="time" value="${time(row.start)}"></label>
      ${modeFields(row)}
      <p>Runs until the next window, including overnight.</p>
      ${i>=0&&base.length>1?removal('Remove window'):''}`,
      v=>{
        const copy=structuredClone(c)
        const rows=copy.presets[this.selected][this.floor]
        rows[i<0?rows.length:i]={name:v.name,start:minutes(v.time),mode:v.mode,heat:v.heat??row.heat,cool:v.cool??row.cool}
        rows.sort((a,b)=>a.start-b.start)
        this.save(copy)
      },'Save',()=>{base.splice(i,1);this.save(c)})
  }
  editRange(i,c){
    const r=c.ranges[i]??{mode:'heat_cool',start:'',heat:60,cool:80}
    this.form(i<0?'Add range':'Edit range',`<p>Shared by both floors and all presets.</p>
      ${i===0?'<p>This range covers everything below the first boundary.</p>':`<label>Starting at (°F outside)<input type="number" name="start" min="-100" max="150" step="0.5" value="${r.start}" required></label>`}
      ${modeFields(r)}<p>Each range ends where the next one begins.</p>${i>0?removal('Remove range'):''}`,
      v=>{
        const copy=structuredClone(c)
        copy.ranges[i<0?copy.ranges.length:i]={...r,...v}
        if(i<0)copy.ranges=[copy.ranges[0],...copy.ranges.slice(1).sort((a,b)=>a.start-b.start)]
        this.save(copy)
      },'Save',()=>{c.ranges.splice(i,1);this.save(c)})
  }
  editPreset(action,c){
    const p=this.preset,edit=action==='editPreset',fresh=action==='new'
    const name=edit?p.name:fresh?'':p.name.slice(0,31)+' copy'
    this.form(edit?'Edit preset':fresh?'New preset':'Duplicate preset',
      `${titleField(name)}
      <p>${fresh?'Each floor starts with one all-day Heat/Cool window. Tap a window to set its mode and times.':edit?'Save to edit each floor’s windows on the Daily tab.':'Copies both schedules. Activate separately when ready.'}</p>
      ${edit&&c.active!==this.selected?removal('Delete preset'):''}`,
      v=>{
        const copy=structuredClone(c)
        const blank=[{name:'All day',start:0,mode:'heat_cool',heat:68,cool:74}]
        const index=edit?this.selected:c.presets.length
        copy.presets[index]={...(fresh?{down:blank,up:structuredClone(blank)}:p),...v}
        this.save(copy,()=>{this.selected=index;this.tab='daily'})
      },'Save & edit',()=>{
        c.presets.splice(this.selected,1)
        if(c.active>this.selected)c.active--
        this.save(c,()=>{this.selected=c.active})
      })
  }
  simulate(){
    const s=this.data.sim
    const places={home:'Home',work:'Work',not_home:'Away',unknown:'Unknown',unavailable:'Unavailable'}
    const f=this.form('Simulate conditions',`<p>Simulation only. Set an earlier time to advance through midnight.</p>
      <label class="check"><input type="checkbox" name="show_summary" ${s.show_summary===false?'':'checked'}>Show simulation panel</label>
      <label>Time of day<input required type="time" name="time" value="${time(s.time)}"></label>
      <div class="fields">${s.people.map((p,i)=>`<label>Person ${i+1}<select name="p${i}">${options(places,p)}</select></label>`).join('')}</div>
      <label>Outdoor temperature (°F)<input type="number" name="outdoor" required step="any" min="-150" max="180" value="${s.outdoor??52}" ${s.outdoor===null?'disabled':''}></label>
      <label class="check"><input type="checkbox" name="offline" ${s.outdoor===null?'checked':''}>Weather station offline</label>`,
      v=>this.commit({type:'simulate',time:minutes(v.time),show_summary:!!v.show_summary,people:s.people.map((_,i)=>v['p'+i]),outdoor:v.offline?null:v.outdoor}),'Apply')
    f.elements.offline.onchange=()=>{f.elements.outdoor.disabled=f.elements.offline.checked}
  }
  applyWindow(){
    const c=this.config
    const f=this.form('Apply window',`
      <p>Simulation only. The automation YAML below controls a real thermostat after setup.</p>
      <label>Thermostat<select name="thermostat">${options({downstairs:'Downstairs',upstairs:'Upstairs'},floors[this.floor].toLowerCase())}</select></label>
      <label>Preset<select name="preset"></select></label>
      <label>Window<select name="window"></select></label>
      <div class="panel picked" aria-live="polite"><strong data-target></strong><small data-end></small></div>
      <details><summary>Automation YAML</summary><pre></pre></details>`,
      v=>this.commit({type:'apply_window',...v},()=>this.notice('Window applied in preview')),'Apply')
    const {thermostat,preset,window:choice}=f.elements
    c.presets.forEach(p=>preset.add(new Option(p.name,p.name)))
    preset.selectedIndex=this.selected
    const floor=()=>thermostat.value==='downstairs'?'down':'up'
    const preview=()=>{
      const row=c.presets[preset.selectedIndex][floor()][choice.selectedIndex]
      const active=c.presets[c.active][floor()]
      const next=active.find(r=>r.start>this.data.sim.time)??active[0]
      f.querySelector('[data-target]').textContent=targetText(row)
      f.querySelector('[data-end]').textContent=!c.on?'One-time command · Schedule stays off':`Until ${display(next.start)} · ${floors[floor()]} only, even during Away`
      f.querySelector('pre').textContent=`action: climate_schedule.apply_window\ndata:\n  thermostat: ${thermostat.value}\n  preset: ${JSON.stringify(preset.value)}\n  window: ${JSON.stringify(choice.value)}`
    }
    const refresh=()=>{
      const previous=choice.value
      const rows=c.presets[preset.selectedIndex][floor()]
      choice.replaceChildren(...rows.map(r=>new Option(`${r.name} · ${display(r.start)}`,r.name)))
      if(rows.some(row=>row.name===previous))choice.value=previous
      preview()
    }
    thermostat.onchange=preset.onchange=refresh
    choice.onchange=preview
    refresh()
  }
  manual(floor){
    const s=this.data.sim,p=this.config.presets[this.config.active]
    const row=s.holds[floor]?.applied?s.holds[floor]:this.data.result.band===null
      ? p[floor].find(r=>r.start===this.data.result[floor].start)
      : this.config.ranges[this.data.result.band]
    const r=this.data.result[floor]
    const f=this.form(floors[floor]+' thermostat',`<p>Simulate a manual adjustment in ${modes[r.mode]} mode.</p>
      ${tempFields({heat:r.heat??row.heat,cool:r.cool??row.cool})}
      <div class="actions"><button class="secondary" type="button" data-off>Turn off</button>
      ${s.holds[floor]?'<button type="button" class="secondary" data-resume>Resume</button>':''}</div>`,
      v=>this.commit({type:'hold',floor,heat:row.heat,cool:row.cool,...v}),'Apply hold')
    showTargets(f,r.mode)
    f.querySelector('[data-off]').onclick=()=>this.commit({type:'off',floor})
    const resume=f.querySelector('[data-resume]')
    if(resume)resume.onclick=()=>this.commit({type:'resume',floor})
  }
  moveKey(e){
    if(this.busy || !e.target.matches('.handle') || !['ArrowLeft','ArrowRight'].includes(e.key))return
    e.preventDefault()
    const i=Number(e.target.dataset.index),c=structuredClone(this.config)
    const rows=c.presets[this.selected][this.floor]
    const start=rows[i].start+(e.key==='ArrowRight'?5:-5)
    if(start>(rows[i-1]?.start??-1) && start<(rows[i+1]?.start??1440)){
      rows[i].start=start
      this.save(c).then(()=>this.main.querySelectorAll('.handle')[i].focus())
    }
  }
  drag(e){
    const handle=e.target.closest('.handle')
    if(!handle || this.busy || e.button!==0)return
    const i=Number(handle.dataset.index),c=structuredClone(this.config)
    const rows=c.presets[this.selected][this.floor]
    const width=handle.parentElement.getBoundingClientRect().width
    const start=rows[i].start
    let moved=false
    handle.setPointerCapture(e.pointerId)
    handle.onpointermove=ev=>{
      if(Math.abs(ev.clientX-e.clientX)<4 && !moved)return
      moved=true
      const raw=start+(ev.clientX-e.clientX)*1440/width
      rows[i].start=Math.max((rows[i-1]?.start??-1)+1,Math.min((rows[i+1]?.start??1440)-1,Math.round(raw/5)*5))
      this.paint(rows)
      this.main.querySelector('#hint').textContent=display(rows[i].start)
      this.main.querySelectorAll('.start')[i].textContent=display(rows[i].start)
    }
    handle.onpointerup=handle.onpointercancel=ev=>{
      handle.onpointermove=handle.onpointercancel=handle.onpointerup=null
      if(!moved)return
      handle.onclick=click=>{click.stopPropagation();handle.onclick=null}
      if(ev.type==='pointercancel')this.render()
      else this.save(c)
    }
  }
}
customElements.define('climate-schedule-card',ClimateSchedule)
window.customCards=window.customCards||[]
window.customCards.push({type:'climate-schedule-card',name:'Climate schedule',description:'Independent schedules for two thermostats'})
