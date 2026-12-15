'use strict'
// Atlas packaging only. Bake 8px hidden RGB padding without recomposing the portrait.
// node atlas.cjs <prepared-directory> <new-build-directory> [--locked <layout.json>] [--check <Character-dir>]
const fs = require('node:fs'),
  path = require('node:path'),
  assert = require('node:assert/strict')
const sharp = require('sharp'),
  {
    MaxRectsPacker
  } = require('maxrects-packer'),
  crypto = require('node:crypto')
const N = 4096,
  border = 8

function extend(bytes, w, h) {
  // Manhattan-distance dilation of hidden RGB. Alpha and every visible texel are retained.
  const distance = new Uint8Array(w * h).fill(255)
  let shell = []
  for (let id = 0; id < w * h; id++)
    if (bytes[id * 4 + 3] >= 18) distance[id] = 0
  for (let id = 0; id < w * h; id++) {
    if (distance[id]) continue
    const x = id % w
    if ((x > 0 && distance[id - 1]) || (x + 1 < w && distance[id + 1]) || (id >= w && distance[id - w]) || (id + w < w * h && distance[id + w])) shell.push(id)
  }
  for (let step = 1; step <= border && shell.length; step++) {
    let outer = []
    for (const id of shell) {
      const x = id % w
      const neighbors = [x ? id - 1 : -1, x < w - 1 ? id + 1 : -1, id - w, id + w]
      for (const pos of neighbors) {
        if (pos < 0 || pos >= distance.length || distance[pos] !== 255) continue
        distance[pos] = step
        if (bytes[4 * pos + 3] < 6)
          for (let channel = 0; channel < 3; channel++) bytes[pos * 4 + channel] = bytes[4 * id + channel]
        outer.push(pos)
      }
    }
    shell = outer
  }
}

function read(f) {
  return JSON.parse(fs.readFileSync(f, 'utf8').replace(/^\uFEFF/, ''))
}

function save(f, x) {
  fs.writeFileSync(f, JSON.stringify(x, null, 2) + '\n', {
    flag: 'wx'
  })
}

function hash(d) {
  return crypto.createHash('sha256').update(d).digest('hex')
}

function contained(file, base) {
  let s = path.relative(fs.realpathSync(base), fs.realpathSync(file))
  assert(s !== '' && !s.startsWith('..') && !path.isAbsolute(s), 'file outside folder')
}

function checkDestination(dst, src) {
  let probe = dst
  while (!fs.existsSync(probe)) {
    assert.notEqual(path.dirname(probe), probe, 'cannot locate destination parent')
    probe = path.dirname(probe)
  }
  const resolved = path.join(fs.realpathSync(probe), path.relative(probe, dst))
  assert(!resolved.toLowerCase().split(path.sep).includes('live2dmodels'), 'avoid live folders')
  for (const base of [fs.realpathSync(path.resolve(__dirname, '..')), fs.realpathSync(src)]) {
    let key = path.relative(base, resolved)
    assert(path.isAbsolute(key) || key === '..' || key.startsWith('..' + path.sep), 'write outside source and skill')
  }
}

function repack(list) {
  let best
  for (let logic of [0, 1])
    for (let f of [a => Math.max(a.width, a.height), a => a.width * a.height, a => a.height, a => a.width, a => a.height + a.width]) {
      const pack = new MaxRectsPacker(N, N, 0, {
        smart: false,
        pot: false,
        square: true,
        allowRotation: false,
        logic
      })
      const blocks = list.map(e => ({
        width: e.px[0] + 2 * border,
        height: e.px[1] + 2 * border,
        data: e
      }))
      for (let el of blocks.sort((x, y) => f(y) - f(x))) pack.add(el)
      const merit = pack.bins.length * 1e9 + pack.bins.at(-1).rects.reduce((s, e) => s + e.width * e.height, 0)
      if (!best || merit < best.merit) best = {
        merit,
        bins: pack.bins
      }
    }
  for (const [j, b] of best.bins.entries())
    for (const a of b.rects) {
      assert(!a.rot, 'unexpected rotation')
      a.data.uv = [a.x + border, a.y + border, ...a.data.px, j]
    }
  return best.bins.length
}
async function main() {
  const argv = process.argv.slice(2)
  assert(argv.length >= 2, 'node atlas.cjs MATERIALS NEW_BUILD [--locked LAYOUT_JSON] [--check CHARACTER_DIR]')
  let [src, dst] = argv.map(s => path.resolve(s))
  let frozen = null,
    check = null
  for (let j = 2; j < argv.length; j += 2) {
    assert(argv[j + 1])
    if (argv[j] === '--locked') frozen = read(argv[j + 1])
    else if (argv[j] === '--check') check = path.resolve(argv[j + 1])
    else throw Error('unknown argument ' + argv[j])
  }
  assert(!check || frozen, '--check needs --locked')
  assert(!fs.existsSync(dst) && !dst.toLowerCase().split(path.sep).includes('live2dmodels'), 'choose a new workspace directory')
  checkDestination(dst, src)
  contained(path.join(src, 'layers.json'), src)
  const list = read(path.join(src, 'layers.json')),
    original = structuredClone(list)
  assert(list.length > 0 && new Set(list.map(e => e.id.toLowerCase())).size === list.length)
  for (let e of list) {
    assert(/^[a-zA-Z][a-zA-Z0-9_]*$/.test(e.id), 'unsafe id')
    assert(e.px.length === 2 && e.px.every(w => Number.isInteger(w) && w > 0 && w <= N - 2 * border), e.id + ' oversize, review density')
    contained(path.join(src, 'parts', e.id + '.png'), src)
  }
  let count
  if (frozen) {
    count = frozen.pages.length
    assert.equal(frozen.list.length, list.length, 'locked rig must have exactly the supplied pieces')
    for (let e of list) {
      const l = frozen.list.find(t => t.id === e.id)
      assert(l, 'ID not in layout ' + e.id)
      assert.deepEqual(e.px, l.uv.slice(2, 4), e.id + ' size mismatch')
      e.uv = [...l.uv]
    }
    assert(frozen.pages.every((p, j) => p.size === N && p.border === border && p.file === 'Character.4096/Atlas_' + String(j).padStart(2, '0') + '.png'))
  } else count = repack(list)
  for (let e of list) {
    const [x, y, w, h, p] = e.uv
    assert(e.uv.length === 5 && e.uv.every(Number.isInteger) && x >= border && y >= border && x + w + border <= N && y + h + border <= N && p >= 0 && p < count, e.id + ' invalid rect')
    for (let o of list)
      if (o !== e && o.uv[4] === p) {
        const [a, b, c, d] = o.uv
        assert(x + w + 2 * border <= a || a + c + 2 * border <= x || y + h + 2 * border <= b || b + d + 2 * border <= y, e.id + ' hits ' + o.id)
      }
  }
  fs.mkdirSync(path.dirname(dst), {
    recursive: true
  })
  const real = path.join(fs.realpathSync(path.dirname(dst)), path.basename(dst))
  assert(!real.toLowerCase().split(path.sep).includes('live2dmodels'))
  fs.mkdirSync(dst)
  const base = path.join(dst, 'Character', 'Character.4096')
  fs.mkdirSync(base, {
    recursive: true
  });
  fs.mkdirSync(path.join(dst, 'parts'))
  let pages = [],
    report = {
      tiles: {},
      locked: !!frozen,
      referenceCompared: !!check
    }
  for (let j = 0; j < count; j++) {
    let out = Buffer.alloc(N * N * 4),
      file = 'Character.4096/Atlas_' + String(j).padStart(2, '0') + '.png',
      area = 0
    let entries = list.filter(e => e.uv[4] === j)
    for (let e of entries) {
      let [x, y, w, h] = e.uv, input = path.join(src, 'parts', e.id + '.png')
      fs.copyFileSync(input, path.join(dst, 'parts', e.id + '.png'), fs.constants.COPYFILE_EXCL)
      let {
        data: d,
        info
      } = await sharp(input).ensureAlpha().extend({
        left: border,
        right: border,
        top: border,
        bottom: border,
        extendWith: 'copy'
      }).raw().toBuffer({
        resolveWithObject: true
      })
      let rw = w + border * 2,
        rh = h + border * 2
      assert(info.width === rw && info.height === rh && info.channels === 4, e.id + ' PNG size/channels')
      extend(d, rw, rh)
      for (let n = 0; n < rh; n++) d.copy(out, 4 * ((y - border + n) * N + x - border), 4 * n * rw, 4 * (n + 1) * rw)
      report.tiles[e.id] = hash(d);
      area += w * h
    }
    let saveTo = path.join(dst, 'Character', file)
    await sharp(out, {
      raw: {
        width: N,
        height: N,
        channels: 4
      }
    }).png({
      compressionLevel: j === 0 ? 6 : 7
    }).toFile(saveTo)
    let baked = await sharp(saveTo).ensureAlpha().raw().toBuffer()
    assert(out.equals(baked), file + ' changed on write')
    if (check) {
      const ref = path.join(check, file);
      contained(ref, check)
      let before = await sharp(ref).ensureAlpha().raw().toBuffer()
      if (!before.equals(baked)) {
        const bad = []
        for (let e of entries) {
          const [x, y, w, h] = e.uv
          for (let n = -border; n < h + border; n++) {
            const k = 4 * ((y + n) * N + x - border),
              end = k + 4 * (w + 2 * border)
            if (!before.subarray(k, end).equals(baked.subarray(k, end))) {
              bad.push(e.id);
              break
            }
          }
        }
        throw Error(file + ' RGBA mismatch, tiles ' + bad.join(','))
      }
    }
    pages.push({
      file,
      size: N,
      border,
      area,
      count: entries.length
    })
    console.log(file, entries.length, 'RGBA verified')
  }
  save(path.join(dst, 'layers.json'), original)
  save(path.join(dst, 'layout.json'), {
    list,
    pages
  })
  save(path.join(dst, 'atlas-report.json'), report)
  if (fs.existsSync(path.join(src, 'provenance.json'))) {
    contained(path.join(src, 'provenance.json'), src);
    fs.copyFileSync(path.join(src, 'provenance.json'), path.join(dst, 'provenance.json'))
  }
  console.log('pack complete', list.length, 'layers', pages.length, 'pages')
}
main().catch(e => {
  console.error(e.message);
  process.exitCode = 1
})
