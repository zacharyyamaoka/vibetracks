// PEP 0031 §3: the quick switch's matcher bench on Zach's real boxes. catalog.json (tracks, dashboard tabs, files,
// headings) comes from build_corpus.py beside this file. Each library gets the same haystack (a track's title and id, a
// file's title and path, a heading's text), the same 30 queries with a known target, typed one character at a time (every
// prefix is a timed search, as the palette searches per keystroke). From an empty scratch folder:
//
//   npm install @leeoniya/ufuzzy@1.0.19 minisearch@7.2.0 flexsearch@0.8.212 fuse.js@7.5.0 @orama/orama@3.1.18
//   python3 /home/bam/vibetracks/tools/search_bench/build_corpus.py
//   node /home/bam/vibetracks/tools/search_bench/bench.mjs > results.json
//
// The libraries resolve from the folder it runs in (never vendored for this: the page vendors MiniSearch alone).
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { performance } from 'node:perf_hooks'
const require = createRequire(`${process.cwd()}/package.json`)
const uFuzzy = require('@leeoniya/ufuzzy')
const Fuse = require('fuse.js')
const MiniSearch = require('minisearch')
const FlexSearch = require('flexsearch')
const orama = require('@orama/orama')

const items = JSON.parse(readFileSync('catalog.json', 'utf8'))
const hay = items.map((it) => (it.kind === 'track' ? `${it.title} ${it.track}` : it.kind === 'file' ? `${it.title} ${it.file}` : it.title))
const T = (id) => (it) => it.id === `track:${id}`
const H = (track, re) => (it) => it.track === track && it.kind !== 'track' && it.kind !== 'tab' && re.test(it.title)
const Q = [
  ['vibe', T('vibetracks_agent')], ['vibetracks agent', T('vibetracks_agent')],
  ['kinematic cal', T('kinematic_calibration_agent')], ['kinematc calibration', T('kinematic_calibration_agent')],
  ['kincal', T('kinematic_calibration_agent')], ['robot reach', T('robot_reach_agent')],
  ['claude party', T('claude_party_agent')], ['lk dora', T('lk_dora_rs_agent')],
  ['trajetory tracking', T('trajectory_tracking_agent')], ['keyword search', T('keyword_search_agent')],
  ['sppm', T('sppm_agent')], ['hyperspectral', T('hyperspectral_oracle_agent')], ['waste facility', T('waste_facility_agent')],
  ['datasheet extractor', T('datasheet_extractor_agent')], ['bt flow', T('bt_flow_agent')], ['gpu activity', T('gpu_activity_agent')],
  ['aruco', T('aruco_studio_agent')], ['pyblocks', T('pyblocks_agent')], ['bernini', T('bernini3d_agent')],
  ['robot hand sw', T('robot_hand_sw_agent')], ['tycoon crm', T('tycoon_crm_agent')],
  ['S2.11', H('vibetracks_agent', /^S2\.11\b/)], ['search palette', H('vibetracks_agent', /^S2\.11\b/)],
  ['pause and resume', H('vibetracks_agent', /^S2\.10\b/)], ['screens load too slowly', (it) => it.track === 'vibetracks_agent' && it.kind === 'file' && /screens-load/.test(it.file)],
  ['copy claudes sidebar', H('vibetracks_agent', /copy claude/i)], ['row menu', H('vibetracks_agent', /row menu/i)],
  ['drag to reorder', H('vibetracks_agent', /drag to reorder/i)], ['open speed', (it) => it.track === 'vibetracks_agent' && (/open-speed/.test(it.file || '') || /^S1\.6\b/.test(it.title))],
  ['pick and place', T('pick_and_place_pipeline_agent')],
]
for (const [q, want] of Q) if (!items.some(want)) console.error('no target for', q)

const libs = {
  uFuzzy: () => {
    const uf = new uFuzzy({ intraMode: 1, intraIns: 1 })
    return (q) => {
      const [idxs, info, order] = uf.search(hay, q, 1, 1e3)
      if (!idxs) return []
      if (!order) return idxs.slice(0, 50)
      return order.slice(0, 50).map((o) => info.idx[o])
    }
  },
  'fuse.js': () => {
    const f = new Fuse(hay, { threshold: 0.4, ignoreLocation: true })
    return (q) => f.search(q, { limit: 50 }).map((r) => r.refIndex)
  },
  MiniSearch: () => {
    const ms = new MiniSearch({ fields: ['t'], idField: 'i' })
    ms.addAll(hay.map((t, i) => ({ i, t })))
    return (q) => ms.search(q, { prefix: true, fuzzy: 0.2, combineWith: 'AND' }).slice(0, 50).map((r) => r.id)
  },
  FlexSearch: () => {
    const ix = new FlexSearch.Index({ tokenize: 'forward' })
    hay.forEach((t, i) => ix.add(i, t))
    return (q) => ix.search(q, { limit: 50, suggest: true })
  },
  Orama: () => {
    const db = orama.create({ schema: { t: 'string', i: 'number' } })
    orama.insertMultiple(db, hay.map((t, i) => ({ t, i })))
    return (q) => {
      const r = orama.search(db, { term: q, tolerance: 1, limit: 50 })
      return (r.hits || []).map((h) => h.document.i)
    }
  },
}
const pct = (xs, p) => { const s = [...xs].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(p * s.length))] }
const out = {}
for (const [name, make] of Object.entries(libs)) {
  const t0 = performance.now()
  const search = make()
  const build = performance.now() - t0
  // warm once
  for (const [q] of Q) search(q)
  const lat = []
  let h1 = 0, h5 = 0, mrr = 0
  const misses = []
  for (const [q, want] of Q) {
    for (let n = 1; n <= q.length; n++) {
      const a = performance.now(); const r = search(q.slice(0, n)); const ms = performance.now() - a
      if (r && typeof r.then === 'function') throw new Error(`${name} is async`)
      lat.push(ms)
    }
    const r = search(q)
    const rank = r.findIndex((i) => want(items[i])) + 1
    if (rank === 1) h1++
    if (rank && rank <= 5) h5++
    if (rank) mrr += 1 / rank
    else misses.push(q)
  }
  out[name] = { build_ms: +build.toFixed(1), p50_ms: +pct(lat, 0.5).toFixed(3), p95_ms: +pct(lat, 0.95).toFixed(3), max_ms: +Math.max(...lat).toFixed(2),
    hit1: h1, hit5: h5, mrr: +(mrr / Q.length).toFixed(3), searches: lat.length, misses }
}
console.log(JSON.stringify({ items: items.length, queries: Q.length, results: out }, null, 1))
