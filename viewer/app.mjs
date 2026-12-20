// SPDX-License-Identifier: MIT
// Copyright 2026 Tim Welch
// Arborama viewer: streams one scene (manifest.json, arborama.scene-manifest/1) from static files.
//
// Ground: the terrain tiles with the orthophoto drape. Buildings: one mesh, vertex colours from the photo.
// Trees, three levels: every tree as an instanced crown shape (its height, crown base and spread, in its photo
// colour) and a trunk; the nearest trees replace that with their LOD1 model, the very nearest with LOD0 (wood and
// instanced leaf cards, each card bowed as in the Cycles scene). Click a tree for what each part rests on.
import * as T from 'three'
import {GLTFLoader} from './vendor/three/addons/loaders/GLTFLoader.js'
import {MapControls} from './vendor/three/addons/controls/MapControls.js'

const DATA = new URLSearchParams(location.search).get('data') || 'data/'
const LOD0_M = 45, LOD1_M = 500, MAX_LOD0 = 24, MAX_LOD1 = 1200, LOADS = 8
const EV_COLOUR = {measured: 0x0072b2, estimated: 0xe69f00, guessed: 0x8c8c8c}   // Okabe-Ito blue, orange; grey
const $ = id => document.getElementById(id)
const status = t => { $('status').textContent = t }

// local frame (x east, y north, z up) to three.js (y up), as the GLB files: (x, z, -y)
const v3 = (x, y, z) => new T.Vector3(x, z, -y)

const renderer = new T.WebGLRenderer({canvas: $('view'), antialias: true})
renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
renderer.toneMapping = T.AgXToneMapping
renderer.toneMappingExposure = 1.0
renderer.shadowMap.enabled = true
renderer.shadowMap.type = T.PCFShadowMap
const scene = new T.Scene()
scene.background = new T.Color(0xa9c2d8)
scene.fog = new T.Fog(0xb8cbdb, 600, 4000)
const camera = new T.PerspectiveCamera(45, 1, 0.5, 20000)
const controls = new MapControls(camera, renderer.domElement)
controls.maxPolarAngle = Math.PI * 0.495
controls.enableDamping = true
const hemi = new T.HemisphereLight(0xdfe9f3, 0x4a4a3a, 1.1)
scene.add(hemi)
const sun = new T.DirectionalLight(0xfff4e5, 2.6)
sun.castShadow = true
sun.shadow.mapSize.set(4096, 4096)
sun.shadow.bias = -0.0005
scene.add(sun, sun.target)
const loader = new GLTFLoader()

function resize() {
  const w = innerWidth, h = innerHeight
  renderer.setSize(w, h, false)
  camera.aspect = w / h
  camera.updateProjectionMatrix()
}
addEventListener('resize', resize)
resize()

// ------------------------------------------------------------------ sun (NOAA / Meeus, as the Blender side)
function solar(dateUTC, lat, lon) {
  const rad = Math.PI / 180, jd = dateUTC.getTime() / 86400000 + 2440587.5, t = (jd - 2451545) / 36525
  const l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
  const m = 357.52911 + t * (35999.05029 - 0.0001537 * t), e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
  const c = Math.sin(m * rad) * (1.914602 - t * (0.004817 + 0.000014 * t)) + Math.sin(2 * m * rad) * (0.019993 - 0.000101 * t) + Math.sin(3 * m * rad) * 0.000289
  const om = 125.04 - 1934.136 * t, app = l0 + c - 0.00569 - 0.00478 * Math.sin(om * rad)
  const eps = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60 + 0.00256 * Math.cos(om * rad)
  const dec = Math.asin(Math.sin(eps * rad) * Math.sin(app * rad))
  const y = Math.tan(eps * rad / 2) ** 2
  const eot = 4 / rad * (y * Math.sin(2 * l0 * rad) - 2 * e * Math.sin(m * rad) + 4 * e * y * Math.sin(m * rad) * Math.cos(2 * l0 * rad) - 0.5 * y * y * Math.sin(4 * l0 * rad) - 1.25 * e * e * Math.sin(2 * m * rad))
  const mins = dateUTC.getUTCHours() * 60 + dateUTC.getUTCMinutes()
  const tst = ((mins + eot + 4 * lon) % 1440 + 1440) % 1440, ha = (tst / 4 < 0 ? tst / 4 + 180 : tst / 4 - 180) * rad
  const la = lat * rad, cz = Math.sin(la) * Math.sin(dec) + Math.cos(la) * Math.cos(dec) * Math.cos(ha)
  const zen = Math.acos(Math.max(-1, Math.min(1, cz)))
  const az = (Math.atan2(Math.sin(ha), Math.cos(ha) * Math.sin(la) - Math.tan(dec) * Math.cos(la)) / rad + 180) % 360
  return {azimuth: az, elevation: 90 - zen / rad}
}

// the local time typed in the box is the scene's own time zone: find the UTC instant that shows it there
function zonedToUTC(local, tz) {
  const guess = new Date(local + 'Z')
  const f = new Intl.DateTimeFormat('en-CA', {timeZone: tz, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit'})
  const p = Object.fromEntries(f.formatToParts(guess).map(x => [x.type, x.value]))
  const shown = new Date(`${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}Z`)
  return new Date(guess.getTime() - (shown - guess))
}

let M = null
function placeSun() {
  if (!M) return
  const [lon, lat] = M.centre_lonlat
  const s = solar(zonedToUTC($('when').value, M.timezone || 'UTC'), lat, lon)
  const az = (s.azimuth + (M.grid_convergence_deg || 0)) * Math.PI / 180, el = Math.max(s.elevation, 2) * Math.PI / 180
  const d = v3(Math.sin(az) * Math.cos(el), Math.cos(az) * Math.cos(el), Math.sin(el))
  const c = controls.target
  sun.position.copy(c).addScaledVector(d, 900)
  sun.target.position.copy(c)
  const sc = sun.shadow.camera
  sc.left = sc.bottom = -220; sc.right = sc.top = 220; sc.near = 10; sc.far = 2500
  sc.updateProjectionMatrix()
  sun.intensity = s.elevation > 0 ? 2.6 * Math.min(1, Math.sin(el) * 1.6) : 0.05
  status(`sun ${s.elevation.toFixed(1)} deg above the horizon, bearing ${s.azimuth.toFixed(0)} deg (true)`)
}

// ------------------------------------------------------------------ the scene
const crowns = {}   // instanced far trees
let treeIndex = []
const models = new Map()      // key -> {lod, object}
const loading = new Set()

// Textures shared by many trees (bark, leaf atlases: files in data/textures/) are kept once on the GPU.
const sharedTex = new Map()
function shareTextures(root) {
  root.traverse(o => {
    if (!o.isMesh) return
    for (const slot of ['map', 'normalMap']) {
      const t = o.material[slot]
      if (!t || !t.name) continue
      const have = sharedTex.get(t.name)
      if (have && have !== t) { o.material[slot] = have; t.dispose() }
      else if (!have) { t.userData.shared = true; sharedTex.set(t.name, t) }
    }
  })
}

function bowCards(root) {
  // Bow each leaf card into a shallow 3 x 3 dish, as the Cycles scene does (glb_io.bowed_card).
  root.traverse(o => {
    if (!o.isInstancedMesh || o.geometry.userData.bowed) return
    const g = o.geometry, uv = g.attributes.uv
    const u0 = uv.getX(0), u1 = uv.getX(1), w0 = uv.getY(0), w3 = uv.getY(3)
    const P = [], U = [], I = []
    for (let j = 0; j <= 2; j++) for (let i = 0; i <= 2; i++) {
      const x = i / 2 - 0.5, y = j / 2 - 0.5, k = j * 3 + i
      P.push(x, y, -0.32 * x * x - 0.21 * y * y + 0.16 * x * y)
      U.push(u0 + i / 2 * (u1 - u0), w0 + j / 2 * (w3 - w0))
      if (i && j) I.push(k - 4, k - 3, k, k - 4, k, k - 1)
    }
    const ng = new T.BufferGeometry()
    ng.setAttribute('position', new T.Float32BufferAttribute(P, 3))
    ng.setAttribute('uv', new T.Float32BufferAttribute(U, 2))
    ng.setIndex(I)
    ng.computeVertexNormals()
    ng.userData.bowed = true
    o.geometry.dispose()
    o.geometry = ng
  })
}

async function start() {
  M = await (await fetch(DATA + 'manifest.json')).json()
  document.title = `${M.title}: Arborama`
  $('title').textContent = M.title
  // the scene's [render] when (in the manifest), else early afternoon in midsummer for the hemisphere
  $('when').value = M.render_when || (M.centre_lonlat[1] < 0 ? '2027-01-20T13:00' : '2027-07-20T13:00')
  const [x0, y0, x1, y1] = M.bbox_local
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2
  const zc = M.trees.length ? M.trees.map(t => t.z).sort((a, b) => a - b)[M.trees.length >> 1] : 0
  controls.target.copy(v3(cx, cy, zc))
  const side = M.centre_lonlat[1] < 0 ? 1 : -1
  camera.position.copy(v3(cx, side > 0 ? y1 + 0.35 * (y1 - y0) : y0 - 0.35 * (y1 - y0), zc + 0.55 * (y1 - y0)))
  controls.update()
  placeSun()
  about()
  status('loading ground and buildings…')
  for (const t of M.terrain.tiles) loader.load(DATA + t.file, g => {
    g.scene.traverse(o => { if (o.isMesh) { o.receiveShadow = true; o.userData.part = 'terrain' } })
    scene.add(g.scene)
  })
  if (M.buildings && M.buildings.file) loader.load(DATA + M.buildings.file, g => {
    g.scene.traverse(o => { if (o.isMesh) { o.material.vertexColors = true; o.castShadow = o.receiveShadow = true; o.userData.part = 'buildings' } })
    scene.add(g.scene)
  })
  buildCrowns()
  if (location.protocol.startsWith('http') && (await fetch('api/ping').then(r => r.ok).catch(() => false))) $('cycles').hidden = false
  status(`${M.trees.length} trees`)
  loop()
}

function buildCrowns() {
  treeIndex = M.trees.map((t, i) => ({...t, i}))
  const n = treeIndex.length
  // a lumpy crown: an icosphere with its radius varied by a few smooth bumps (the same for every tree; each tree's
  // own height, crown base and spread scale it)
  const crownGeo = new T.IcosahedronGeometry(1, 3)
  const pa = crownGeo.attributes.position, q0 = new T.Vector3()
  for (let k = 0; k < pa.count; k++) {
    q0.fromBufferAttribute(pa, k)
    const b = 1 + 0.10 * Math.sin(5 * q0.x + 1.3) * Math.sin(4 * q0.y + 0.4) + 0.08 * Math.sin(6 * q0.z + 2.1) * Math.cos(3 * q0.x)
    q0.multiplyScalar(b)
    if (q0.y < -0.3) q0.y = -0.3 - 0.6 * (-0.3 - q0.y)            // flatter underside
    pa.setXYZ(k, q0.x, q0.y, q0.z)
  }
  crownGeo.computeVertexNormals()
  const crownMat = new T.MeshLambertMaterial({vertexColors: false})
  const trunkGeo = new T.CylinderGeometry(0.6, 1, 1, 6)
  trunkGeo.translate(0, 0.5, 0)
  const trunkMat = new T.MeshLambertMaterial({color: 0x5a4a3c})
  crowns.crown = new T.InstancedMesh(crownGeo, crownMat, n)
  crowns.trunk = new T.InstancedMesh(trunkGeo, trunkMat, n)
  crowns.crown.castShadow = crowns.crown.receiveShadow = true
  crowns.trunk.castShadow = true
  const m = new T.Matrix4(), q = new T.Quaternion(), s = new T.Vector3()
  for (const t of treeIndex) {
    const cb = Math.min(t.height * 0.35, 3 + t.height * 0.15)
    const h = Math.max(t.height - cb, 1)
    s.set(t.crown_radius, h / 2, t.crown_radius)
    m.compose(v3(t.x, t.y, t.z + cb + h / 2), q, s)
    crowns.crown.setMatrixAt(t.i, m)
    s.set(Math.max(0.12, t.height / 80), cb + h * 0.3, Math.max(0.12, t.height / 80))
    m.compose(v3(t.x, t.y, t.z), q, s)
    crowns.trunk.setMatrixAt(t.i, m)
  }
  colourCrowns()
  scene.add(crowns.crown, crowns.trunk)
}

function colourCrowns() {
  const part = $('evpart').value, c = new T.Color()
  for (const t of treeIndex) {
    if (part) c.setHex(EV_COLOUR[t.evidence[part]] ?? 0xffffff)
    else if (t.photo_colour) c.setRGB(...t.photo_colour, T.SRGBColorSpace)
    else c.setHex(0x4f6b3a)
    crowns.crown.setColorAt(t.i, c)
  }
  crowns.crown.instanceColor.needsUpdate = true
  legend(part)
}

function hideCrown(i, hide) {
  const m = new T.Matrix4()
  for (const im of [crowns.crown, crowns.trunk]) {
    im.getMatrixAt(i, m)
    const e = m.elements
    if (hide && !im.userData['h' + i]) { im.userData['h' + i] = m.clone(); m.makeScale(0, 0, 0); im.setMatrixAt(i, m) }
    else if (!hide && im.userData['h' + i]) { im.setMatrixAt(i, im.userData['h' + i]); delete im.userData['h' + i] }
    im.instanceMatrix.needsUpdate = true
  }
}

const frustum = new T.Frustum(), projView = new T.Matrix4(), sphere = new T.Sphere()
function want() {
  // the nearest trees in view (and any within 30 m, in view or not, so turning round is quick)
  const c = camera.position, out = new Map()
  camera.updateMatrixWorld()
  projView.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
  frustum.setFromProjectionMatrix(projView)
  const d = []
  for (const t of treeIndex) {
    const dist = Math.hypot(t.x - c.x, -t.y - c.z)                       // ground distance (x, -z is north)
    if (dist > LOD1_M) continue
    sphere.center.copy(v3(t.x, t.y, t.z + t.height / 2))
    sphere.radius = Math.max(t.crown_radius, t.height / 2)
    if (dist > 30 && !frustum.intersectsSphere(sphere)) continue
    d.push([t, dist])
  }
  d.sort((a, b) => a[1] - b[1])
  let n0 = 0, n1 = 0
  for (const [t, dist] of d) {
    if (dist <= LOD0_M && n0 < MAX_LOD0) { out.set(t.key, 0); n0++ }
    else if (dist <= LOD1_M && n1 < MAX_LOD1) { out.set(t.key, 1); n1++ }
    else if (dist > LOD1_M) break
  }
  return out
}

function update() {
  const w = want()
  for (const [key, m] of models) if (!w.has(key) || w.get(key) !== m.lod) {
    if (w.has(key) && loading.has(key)) continue
    scene.remove(m.object)
    m.object.traverse(o => { if (o.geometry) o.geometry.dispose(); if (o.material) { for (const k in o.material) { const t = o.material[k]; if (t?.isTexture && !t.userData.shared) t.dispose() } o.material.dispose() } })
    models.delete(key)
    if (!w.has(key)) hideCrown(m.i, false)
  }
  for (const [key, lod] of w) {
    if (models.has(key) || loading.has(key) || loading.size >= LOADS) continue
    const t = treeIndex.find(x => x.key === key)
    loading.add(key)
    const url = DATA + t.model.replace('lod0.glb', lod === 0 ? 'lod0.glb' : 'lod1.glb')
    loader.load(url, g => {
      loading.delete(key)
      if (want().get(key) !== lod) return
      const o = g.scene
      if (lod === 0) bowCards(o)
      shareTextures(o)
      o.position.copy(v3(t.x, t.y, t.z))
      o.traverse(x => { if (x.isMesh) { x.castShadow = true; x.receiveShadow = true; x.userData.tree = t.i } })
      scene.add(o)
      models.set(key, {lod, object: o, i: t.i})
      hideCrown(t.i, true)
    }, undefined, e => { loading.delete(key); console.warn('tree', key, e) })
  }
}

let last = 0
function loop(ts = 0) {
  requestAnimationFrame(loop)
  controls.update()
  if (ts - last > 400) { last = ts; update(); placeSun() }
  renderer.render(scene, camera)
}

// ------------------------------------------------------------------ panels
const PART_NAMES = {position: 'trunk position', height: 'height', spread: 'crown spread', crown_base: 'crown base',
  dbh: 'trunk size', envelope: 'crown outline', branching: 'branches', leaves: 'leaf texture',
  leaf_colour: 'leaf colour', foliage_density: 'leaf density', geometry: 'model as a whole'}
const tag = s => `<span class="tag ${s}">${s}</span>`

function showTree(t) {
  const rows = Object.entries(t.evidence).filter(([k]) => k !== 'how_we_know')
    .map(([k, v]) => `<tr><td>${PART_NAMES[k] || k}</td><td>${tag(v)}</td></tr>`).join('')
  $('tree').innerHTML = `<button class="close" data-close="tree">Close</button><h2>Tree ${t.key}</h2>
    <p>${t.height.toFixed(1)} m tall, crown ${(2 * t.crown_radius).toFixed(1)} m across (${t.form}, guessed from the crown's shape).</p>
    <p>${t.evidence.how_we_know}</p><table class="ev">${rows}</table>
    <p class="small">Checks passed: ${t.checks ? `${t.checks.passed} of ${t.checks.of}` : 'n/a'}. Checks compare the model with the same LiDAR returns it was grown in; they show it kept to its inputs, not that it looks real.</p>`
  $('tree').hidden = false
}

function legend(part) {
  if (!part) { $('legend').hidden = true; return }
  $('legend').innerHTML = `<strong>${PART_NAMES[part]}</strong> of each far tree:<br>${tag('measured')} ${tag('estimated')} ${tag('guessed')}<br><span class="small">Near trees show their own model; click any tree for every part.</span>`
  $('legend').hidden = false
}

function about() {
  const src = M.sources.map(s => `<li>${s.attribution} (<a href="${s.licence_url}">${s.licence}</a>)${s.captured ? `, captured ${s.captured}` : ''}</li>`).join('')
  const tex = (M.textures || []).map(t => `<li>${t.basis}${t.source ? ` (<a href="${t.source}">source</a>)` : ''}</li>`).join('')
  const ev = Object.entries(M.evidence_labels).map(([k, v]) => `<li>${tag(k)} ${v}</li>`).join('')
  $('about-body').innerHTML = `<h2>${M.title}</h2><p>${M.not_an_inventory}</p>
    <h3>Labels</h3><ul>${ev}</ul><h3>Data</h3><ul>${src}</ul>${tex ? `<h3>Textures</h3><ul>${tex}</ul>` : ''}
    <p class="small">Made with ${M.generator}. Arborama (MIT). Viewer: three.js (MIT).</p>`
}

const ray = new T.Raycaster(), ndc = new T.Vector2()
renderer.domElement.addEventListener('click', e => {
  ndc.set(e.clientX / innerWidth * 2 - 1, -e.clientY / innerHeight * 2 + 1)
  ray.setFromCamera(ndc, camera)
  const hit = ray.intersectObjects([crowns.crown, ...[...models.values()].map(m => m.object)], true)[0]
  if (!hit) return
  const i = hit.object === crowns.crown ? hit.instanceId : hit.object.userData.tree
  if (i !== undefined) showTree(treeIndex[i])
})
document.addEventListener('click', e => { const c = e.target.dataset?.close; if (c) $(c).hidden = true })
$('evpart').addEventListener('change', colourCrowns)
$('when').addEventListener('change', placeSun)
$('about-btn').addEventListener('click', () => { $('about').hidden = false })

// ------------------------------------------------------------------ Render in Cycles (local `arborama serve` only)
$('cycles').addEventListener('click', async () => {
  const p = camera.position, t = controls.target
  const job = {camera: {position: [p.x, -p.z, p.y], look_at: [t.x, -t.z, t.y],
               lens_mm: 0.5 * 36 / Math.tan(camera.fov * Math.PI / 360) * Math.min(1, camera.aspect / 1.5)},
               when: $('when').value, size: [1280, Math.round(1280 / camera.aspect)], samples: 64}
  $('render').hidden = false
  $('render-img').removeAttribute('src')
  $('render-status').textContent = 'Queued: Blender builds the scene, then Cycles renders (a few minutes)…'
  const r = await (await fetch('api/render', {method: 'POST', body: JSON.stringify(job)})).json()
  const poll = async () => {
    const s = await (await fetch(`api/render/${r.id}`)).json()
    if (s.state === 'done') { $('render-img').src = `api/render/${r.id}/png?${Date.now()}`; $('render-status').textContent = `Rendered in ${s.seconds} s. Evidence: api/render/${r.id}/evidence.csv` }
    else if (s.state === 'failed') $('render-status').textContent = 'Render failed: ' + s.error
    else { $('render-status').textContent = `Cycles: ${s.state}…`; setTimeout(poll, 3000) }
  }
  poll()
})

window.arborama = {scene, camera, controls, models, loading, want, update, renderNow: () => renderer.render(scene, camera), get trees() { return treeIndex }}   // for debugging and tests
start().catch(e => status('Could not load the scene: ' + e))
