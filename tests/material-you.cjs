const assert = require('node:assert/strict')

// Representative Material 3 color roles, injected on a parent like HA's theme.
// No dependency on the user's installation, profile or current seed color.
const roles = {
  'surface':['#faf8ff','#121318'],
  'on-surface':['#1a1b21','#e3e1e9'],
  'on-surface-variant':['#45464f','#c6c6d0'],
  'surface-container':['#eeedf4','#1e1f25'],
  'surface-container-high':['#e9e7ef','#292a2f'],
  'surface-container-highest':['#e3e1e9','#34343a'],
  'primary':['#4c5c92','#b5c4ff'],
  'on-primary':['#ffffff','#1c2d61'],
  'primary-container':['#dce1ff','#344479'],
  'on-primary-container':['#344479','#dce1ff'],
  'secondary':['#595e72','#c1c5dd'],
  'on-secondary':['#ffffff','#2b3042'],
  'secondary-container':['#dee1f9','#414659'],
  'on-secondary-container':['#414659','#dee1f9'],
  'tertiary':['#745470','#e3badb'],
  'on-tertiary':['#ffffff','#432740'],
  'tertiary-container':['#ffd7f6','#5b3d57'],
  'on-tertiary-container':['#5b3d57','#ffd7f6'],
  'orange':['#ff9800','#ff9800'],
  'blue':['#2196f3','#2196f3'],
  'outline':['#767680','#8f909a'],
  'outline-variant':['#c6c6d0','#45464f'],
  'error':['#ba1a1a','#ffb4ab']
}

module.exports = async function testTheme(browser,url) {
  const page = await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true})
  page.setDefaultTimeout(4000)
  await page.goto(url)
  await page.getByText('Every day').waitFor()
  // Mount the production custom element without the standalone preview attribute.
  await page.evaluate(async () => {
    const snapshot = await (await fetch('/api')).json()
    const card = document.createElement('climate-schedule-card')
    card.setConfig({type:'custom:climate-schedule-card'})
    card.hass = {themes:{darkMode:false},callWS:async msg=>{
      if(msg.type!=='climate_schedule/preview' || msg.action) throw Error('Unexpected request')
      return snapshot
    }}
    document.body.replaceChildren(card)
  })
  await page.getByText('Every day').waitFor()
  const apply = async dark=>page.evaluate(({roles,dark})=>{
    const root=document.documentElement.style
    for(const [name,pair] of Object.entries(roles)){
      const token='--md-sys-color-'+name
      const variant=token+(dark?'-dark':'-light')
      root.setProperty(variant,pair[Number(dark)])
      root.setProperty(token,'var('+variant+')')
    }
    root.setProperty('--md-sys-shape-corner-large','16px')
    root.setProperty('--md-sys-shape-corner-medium','12px')
    root.setProperty('--md-sys-shape-corner-extra-large','28px')
    document.querySelector('climate-schedule-card').hass={themes:{darkMode:dark}}
  },{roles,dark})
  const css=(selector,prop='backgroundColor',pseudo=null)=>page.locator(selector).first().evaluate(
    (el,[prop,pseudo])=>getComputedStyle(el,pseudo)[prop],[prop,pseudo])
  const screenshot=name=>page.screenshot({path:'.preview/material-'+name+'.png',fullPage:true})
  const testTargets=async()=>{
    const dots=await page.locator('.dot').evaluateAll(nodes=>nodes.map(dot=>[
      getComputedStyle(dot).color,getComputedStyle(dot.querySelector('svg')).color
    ]))
    assert.equal(dots.length,4)
    for(const [expected,icon] of dots)assert.equal(icon,expected,'Icon must use its matching foreground')

    // Canvas resolves color-mix() and rgb() into the same sRGB byte format.
    const contrasts=await page.locator('.gridrow').first().evaluate(row=>{
      const ctx=document.createElement('canvas').getContext('2d')
      const luminance=color=>{
        ctx.fillStyle=color
        ctx.fillRect(0,0,1,1)
        return ctx.getImageData(0,0,1,1).data.slice(0,3).reduce((sum,channel,i)=>{
          const v=channel/255
          return sum+[.2126,.7152,.0722][i]*(v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
        },0)
      }
      const background=luminance(getComputedStyle(row).backgroundColor)
      return ['.heat','.cool'].map(key=>{
        const text=luminance(getComputedStyle(row.querySelector(key)).color)
        return (Math.max(background,text)+.05)/(Math.min(background,text)+.05)
      })
    })
    assert(contrasts.every(r=>r>=4.5),'Temperature contrast ratios '+contrasts)
  }
  await apply(false)
  assert.equal(await css('main'),'rgb(250, 248, 255)')
  assert.equal(await css('.row'),'rgb(238, 237, 244)')
  assert.equal(await css('.row','borderRadius'),'16px')
  assert.equal(await css('.tabs [aria-pressed=true]'),'rgb(222, 225, 249)')
  assert.equal(await css('.bar .tone-2'),await css('.dot.tone-2'))
  assert.equal(await css('.bar .tone-2'),'rgb(255, 215, 246)')
  await testTargets()
  await screenshot('light')
  await page.locator('.gridrow').first().click()
  const field=page.locator('dialog input[name=name]')
  await field.fill('Morning test')
  await apply(true)
  assert.equal(await field.inputValue(),'Morning test')
  assert.equal(await css('dialog'),'rgb(41, 42, 47)')
  assert.equal(await css('dialog select','colorScheme'),'dark')
  assert.equal(await css('dialog select'),'rgb(52, 52, 58)')
  assert.equal(await css('.primary'),'rgb(181, 196, 255)')
  assert.equal(await css('.primary','color'),'rgb(28, 45, 97)')
  await screenshot('editor')
  // Change only the underlying generated palette, without a new hass object.
  await page.evaluate(()=>{
    const root=document.documentElement.style
    root.setProperty('--md-sys-color-primary-dark','#86d4c7')
    root.setProperty('--md-sys-color-on-primary-dark','#003731')
    root.setProperty('--md-sys-color-tertiary-container-dark','#184955')
  })
  assert.equal(await css('.primary'),'rgb(134, 212, 199)')
  assert.equal(await css('.bar .tone-2'),'rgb(24, 73, 85)')
  assert.equal(await css('.dot.tone-2'),'rgb(24, 73, 85)')
  assert.equal(await field.inputValue(),'Morning test')
  await page.getByRole('button',{name:'Cancel'}).click()
  await apply(true)
  await testTargets()
  assert.equal(await css('.switch','backgroundColor','::after'),'rgb(28, 45, 97)')
  await screenshot('dark')
  for(const tab of ['Presets','Away']){
    await page.getByRole('button',{name:tab,exact:true}).click()
    assert.equal(await css('.row.picked'),'rgb(65, 70, 89)')
    assert.equal(await css('.row.picked small','color'),'rgb(222, 225, 249)')
  }
  await page.close()
  console.log('Material You light, dark and live palette checks passed')
}
