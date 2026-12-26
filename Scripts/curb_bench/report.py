"""A run as one HTML page: what came of it, a map of it over any two of the crossings' conditions, and its worst crossings.

The page holds the rows itself and needs nothing else. Only the standard library.
"""

import html
import json
import re

import scenarios as S

FIELDS = ("verdict", "why", "seconds", "margin", "clearance", "tilt", "peak", "stops", "before")


def reasons(rows, verdict):
    """[(why, how many)], the commonest first; whys that differ in their numbers are one."""
    count = {}
    for row in rows:
        if row["verdict"] == verdict:
            why = re.sub(r"[-+]?\d+(\.\d+)?", "#", row.get("why") or "")
            first, n = count.get(why, (row.get("why") or "", 0))
            count[why] = (first, n + 1)
    return sorted(count.values(), key=lambda x: -x[1])


def write(path, rows, meta, said):
    keys = [k for k in S.KEYS if len({r[k] for r in rows if k in r}) > 1]
    slim = []
    for row in rows:
        one = {"id": row["id"]}
        for key in (*keys, *FIELDS):
            value = row.get(key)
            if value is not None and value != "":
                one[key] = round(value, 3) if isinstance(value, float) else value
        slim.append(one)
    about = ["%s: %s" % (k, v) for k, v in {"planner": meta["planner"], **meta.get("about", {}), "settings": meta.get("settings") or "its own",
                                            "seed": meta.get("seed"), "when": meta.get("when")}.items() if v]
    data = {"rows": slim, "keys": {k: [S.KEYS[k][0], S.KEYS[k][2]] for k in keys}}
    page = PAGE.replace("{{TITLE}}", html.escape("Curb bench: " + meta["planner"])).replace("{{SAID}}", html.escape(said))
    page = page.replace("{{ABOUT}}", html.escape("  ·  ".join(about))).replace("{{DATA}}", json.dumps(data).replace("<", "\\u003c"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{{TITLE}}</title>
<style>
:root { --page: #f9f9f7; --card: #fcfcfb; --ink: #0b0b0b; --soft: #52514e; --line: #e1e0d9; --none: #f0efec; --r: 42; --g: 120; --b: 214; --good: #0ca30c; --bad: #d03b3b; --no: #898781; }
@media (prefers-color-scheme: dark) { :root { --page: #0d0d0d; --card: #1a1a19; --ink: #fff; --soft: #c3c2b7; --line: #2c2c2a; --none: #262625; --r: 85; --g: 152; --b: 231; } }
* { box-sizing: border-box; }
body { margin: 0; padding: 24px; background: var(--page); color: var(--ink); font: 15px/1.5 system-ui, sans-serif; }
main { max-width: 980px; margin: 0 auto; } h1 { font-size: 22px; margin: 0 0 4px; } h2 { font-size: 16px; margin: 28px 0 8px; }
.about { color: var(--soft); font-size: 13px; } pre { white-space: pre-wrap; background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 12px; font: 13px/1.5 ui-monospace, monospace; }
.pick { display: flex; flex-wrap: wrap; gap: 12px; margin: 8px 0 12px; } label { color: var(--soft); font-size: 13px; } select { font: inherit; color: var(--ink); background: var(--card); border: 1px solid var(--line); border-radius: 6px; padding: 4px 6px; margin-left: 4px; }
.wide { overflow-x: auto; } svg { display: block; } svg text { fill: var(--soft); font-size: 12px; font-variant-numeric: tabular-nums; } .cell { cursor: pointer; } .cell.on rect { stroke: var(--ink); stroke-width: 2; }
table { border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; } th, td { text-align: right; padding: 4px 10px; border-bottom: 1px solid var(--line); white-space: nowrap; } th { color: var(--soft); font-weight: 500; } td.why { text-align: left; white-space: normal; min-width: 260px; }
.v { font-weight: 600; } .crossed { color: var(--good); } .failed, .error { color: var(--bad); } .refused { color: var(--no); }
</style></head><body><main>
<h1>{{TITLE}}</h1><div class="about">{{ABOUT}}</div><pre>{{SAID}}</pre>
<h2>Where</h2>
<div class="pick"><label>Across<select id="x"></select></label><label>Up<select id="y"></select></label><label>Shown<select id="z"></select></label></div>
<div class="wide" id="map"></div><div class="about" id="axes"></div>
<h2 id="which"></h2><div class="wide"><table id="table"></table></div>
</main><script>
const D = {{DATA}}, R = D.rows, K = D.keys, $ = id => document.getElementById(id);
const share = f => rows => 100 * rows.filter(f).length / rows.length, of = (k, how) => rows => { const v = rows.filter(r => r.verdict === 'crossed' && r[k] != null).map(r => r[k]); return v.length ? how(v) : null; };
const mean = v => v.reduce((a, b) => a + b, 0) / v.length;
const Z = { 'crossed, %': [share(r => r.verdict === 'crossed'), 0], 'failed, %': [share(r => r.verdict === 'failed' || r.verdict === 'error'), 0], 'refused, %': [share(r => r.verdict === 'refused'), 0],
  'seconds, mean': [of('seconds', mean), 1], 'margin, least (cm)': [of('margin', v => Math.min(...v)), 1], 'clearance, least (cm)': [of('clearance', v => Math.min(...v)), 1], 'crossings': [r => r.length, 0] };
if (R.some(r => r.before)) Z['newly failed'] = [rows => rows.filter(r => r.verdict === 'failed' && r.before !== 'failed').length, 0];
const add = (id, names, pick) => names.forEach(n => { const o = document.createElement('option'); o.value = o.textContent = n; o.selected = n === pick; $(id).append(o); });
const names = Object.keys(K); if (!names.length) { names.push('step'); K.step ??= ['cm', "the curb's height"]; }
add('x', names, names.includes('approach') ? 'approach' : names[0]); add('y', names, 'step'); add('z', Object.keys(Z), R.some(r => r.before) ? 'newly failed' : 'margin, least (cm)');
// At most N bands of a condition: its own values when there are few, as from a grid.
function bands(k, N) {
  const own = [...new Set(R.map(r => r[k]))].filter(v => v != null).sort((a, b) => a > b ? 1 : a < b ? -1 : 0);
  if (own.length <= N) return own.map(v => ({ name: String(v), has: x => x === v }));
  const parts = own[0] < 0 && own[own.length - 1] > 0 && k === 'step' ? [own.filter(v => v < 0), own.filter(v => v > 0)] : [own], out = [];
  for (const p of parts) { const lo = p[0], hi = p[p.length - 1], n = Math.floor(N / parts.length);
    for (let i = 0; i < n; i++) { const a = lo + (hi - lo) * i / n, b = lo + (hi - lo) * (i + 1) / n; out.push({ name: a.toFixed(1) + ' to ' + b.toFixed(1), has: x => x >= a && (x < b || (i === n - 1 && x <= hi)) }); } }
  return out;
}
const S = 'http://www.w3.org/2000/svg', el = (n, a, t) => { const e = document.createElementNS(S, n); for (const k in a) e.setAttribute(k, a[k]); if (t != null) e.textContent = t; return e; };
let chosen = null;
function draw() {
  const kx = $('x').value, ky = $('y').value, [f, digits] = Z[$('z').value], X = bands(kx, 8), Y = bands(ky, 12).reverse(), W = 88, H = 34, L = 110, T = 8;
  const cells = Y.flatMap((y, j) => X.map((x, i) => { const rows = R.filter(r => x.has(r[kx]) && y.has(r[ky])); return { i, j, rows, v: rows.length ? f(rows) : null, at: x.name + ' ' + kx + ', ' + y.name + ' ' + ky }; }));
  const vs = cells.map(c => c.v).filter(v => v != null), pct = $('z').value.includes('%'), lo = pct ? 0 : Math.min(0, ...vs), hi = pct ? 100 : Math.max(...vs, lo + 1e-9);
  if (!cells.length) { $('map').textContent = 'No crossings.'; return list(R, 'The worst crossings'); }
  const svg = el('svg', { width: L + X.length * W + 10, height: T + Y.length * H + 28 });
  for (const c of cells) {
    const g = el('g', { class: 'cell' }), t = c.v == null ? 0 : (c.v - lo) / (hi - lo);
    g.append(el('rect', { x: L + c.i * W + 1, y: T + c.j * H + 1, width: W - 2, height: H - 2, rx: 4, style: c.v == null ? 'fill: var(--none)' : `fill: rgba(var(--r), var(--g), var(--b), ${(0.06 + 0.84 * t).toFixed(3)})` }));
    if (c.v != null) g.append(el('text', { x: L + c.i * W + W / 2, y: T + c.j * H + H / 2 + 4, 'text-anchor': 'middle', style: t > 0.55 ? 'fill: #fff' : 'fill: var(--ink)' }, c.v.toFixed(digits)));
    const bad = c.rows.filter(r => r.verdict === 'failed' || r.verdict === 'error').length;
    if (bad) g.append(el('text', { x: L + c.i * W + W - 8, y: T + c.j * H + 14, 'text-anchor': 'end', style: 'fill: var(--bad); font-weight: 700; font-size: 11px; paint-order: stroke; stroke: var(--card); stroke-width: 3px' }, '\u2715' + bad));
    g.append(el('title', {}, `${c.at}: ${c.rows.length} crossings, ${c.rows.filter(r => r.verdict === 'failed').length} failed, ${c.rows.filter(r => r.verdict === 'refused').length} refused`));
    g.addEventListener('click', () => { svg.querySelectorAll('.on').forEach(e => e.classList.remove('on')); g.classList.add('on'); list(c.rows, 'Crossings at ' + c.at); });
    svg.append(g);
  }
  Y.forEach((y, j) => svg.append(el('text', { x: L - 8, y: T + j * H + H / 2 + 4, 'text-anchor': 'end' }, y.name)));
  X.forEach((x, i) => svg.append(el('text', { x: L + i * W + W / 2, y: T + Y.length * H + 18, 'text-anchor': 'middle' }, x.name)));
  $('axes').textContent = `Across: ${kx} (${K[kx][0]}), ${K[kx][1]}. Up: ${ky} (${K[ky][0]}), ${K[ky][1]}. \u2715: how many failed there. Click a cell for its crossings.`;
  $('map').replaceChildren(svg); list(R, 'The worst crossings');
}
const rank = r => r.verdict === 'failed' || r.verdict === 'error' ? -1e9 : r.verdict === 'refused' ? 1e9 : Math.min(r.margin / 6, (r.clearance ?? 9) / 4);
function list(rows, name) {
  $('which').textContent = name; const top = [...rows].sort((a, b) => rank(a) - rank(b)).slice(0, 25), cols = ['id', ...names, 'verdict', 'seconds', 'margin', 'clearance'], t = $('table');
  t.replaceChildren(); const h = t.insertRow(); [...cols, 'why'].forEach(c => { const e = document.createElement('th'); e.textContent = c; e.style.textAlign = c === 'why' ? 'left' : ''; h.append(e); });
  top.forEach(r => { const o = t.insertRow(); cols.forEach(c => { const e = o.insertCell(); e.textContent = typeof r[c] === 'number' && c !== 'id' ? +r[c].toFixed(2) : r[c] ?? ''; if (c === 'verdict') e.className = 'v ' + r[c]; }); const e = o.insertCell(); e.className = 'why'; e.textContent = r.why ?? ''; });
}
['x', 'y', 'z'].forEach(i => $(i).addEventListener('change', draw)); draw();
</script></body></html>
"""
