// Shared helpers for index.html and project.html. No dependencies.
// Everything lives under `Board` so page scripts can keep their own short names.
const Board = (() => {
  // Platform name shown in the top bar and page titles; the only place to rename it.
  // what the configuration says (served as /site.js); a page without it (the unit test) still works
  const SITE_ = typeof SITE === 'object' && SITE ? SITE : {name: '研究控制台', servers: [], short: {}};
  const APP_NAME = SITE_.name || '研究控制台';

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

  // ---- time
  const span = s => s < 90 ? Math.round(s) + ' 秒' : s < 5400 ? Math.round(s / 60) + ' 分钟'
    : s < 172800 ? Math.round(s / 3600) + ' 小时' : Math.round(s / 86400) + ' 天';
  const nowSec = () => Date.now() / 1000;
  // epoch seconds -> "N 分钟前"
  const ago = (t, now) => typeof t === 'number' ? span(Math.max(0, (now ?? nowSec()) - t)) + '前' : '—';
  // ISO 8601 string -> local "MM-DD HH:mm" (falls back to the raw text)
  function when(iso) {
    if (typeof iso !== 'string' || !iso) return '';
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    const p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  const day = iso => when(iso).slice(0, 10);

  // ---- status labels (record values are Chinese; unknown values still render)
  // values not listed here (the format may add more) get the neutral 'other' style
  const TONE = {'进行中': 'run', '运行中': 'run', '成功': 'ok', '完成': 'ok', '并入主线': 'ok', '部分成功': 'part',
    '失败': 'bad', '被中断': 'bad', '放弃': 'off', '暂停': 'off', '已归档': 'off', '待确认': 'todo'};
  const tone = s => TONE[s] || 'other';
  const pill = s => s == null || s === '' ? '' : `<span class="pill t-${tone(s)}">${esc(s)}</span>`;
  const LIVE = {running: ['确认在跑', 'ok'], maybe_interrupted: ['可能已中断', 'bad'], unknown: ['无法确认是否在跑', 'other']};
  const livePill = l => LIVE[l] ? `<span class="pill t-${LIVE[l][1]}">${LIVE[l][0]}</span>` : '';

  // ---- numbers: tables show 4 decimals (data keeps full precision); integers as they are
  function num(v) {
    if (typeof v !== 'number' || !isFinite(v)) return v == null ? '' : esc(typeof v === 'object' ? JSON.stringify(v) : v);
    const a = Math.abs(v);
    if (Number.isInteger(v)) return a < 1e15 ? String(v) : v.toExponential(3);
    return a < 1e-4 || a >= 1e6 ? v.toExponential(2) : v.toFixed(4);
  }
  // compact form for chart axes
  function short(v) {
    if (typeof v !== 'number' || !isFinite(v)) return '';
    const a = Math.abs(v);
    return a !== 0 && (a >= 1e5 || a < 1e-3) ? v.toExponential(1) : String(+v.toPrecision(4));
  }

  // ---- minimal Markdown: headings, paragraphs, lists, quotes, code, bold, links, tables.
  // Every piece of source text goes through esc() before any tag is added.
  function inline(text) {
    const codes = [];
    let s = esc(text).replace(/`([^`\n]+)`/g, (_, c) => { codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000'; });
    s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\[([^\]\n]+)\]\(([^)\s]+)\)/g, (m, label, url) =>
      /^https?:\/\//i.test(url) ? `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>` : label);
    return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[+i]}</code>`);
  }
  const FENCE = /^\s*```/, HEADING = /^(#{1,6})\s+(.*)$/, ITEM = /^\s*([-*+]|\d+[.)])\s+/, QUOTE = /^\s*>/;
  const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;  // ---, ***, ___ (checked before list items: "* * *")
  const TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
  const cells = l => l.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());
  const indentOf = l => l.match(/^[ \t]*/)[0].replace(/\t/g, '    ').length;
  function md(src) {
    const lines = String(src ?? '').replace(/\r\n?/g, '\n').split('\n');
    const isTable = i => /^\s*\|/.test(lines[i]) && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]);
    const startsBlock = i => FENCE.test(lines[i]) || RULE.test(lines[i]) || HEADING.test(lines[i]) || ITEM.test(lines[i]) || QUOTE.test(lines[i]) || isTable(i);
    // A list is the items at the indent of its first line, of one kind (numbered or not). An item owns the lines
    // under it that are indented deeper (sub-lists, more text, rendered by md() again) and, in a nested list, an
    // indented line right after it ("   - 证据：\n   统一政策……"). Unindented text after a list is a paragraph.
    function list(at) {
      const base = indentOf(lines[at]), ordered = /\d/.test(ITEM.exec(lines[at])[1]);
      const sameKind = l => ITEM.test(l) && indentOf(l) === base && /\d/.test(ITEM.exec(l)[1]) === ordered;
      const items = [];
      let j = at;
      while (j < lines.length && sameKind(lines[j])) {
        const text = [lines[j++].replace(ITEM, '')], rest = [];
        while (j < lines.length) {
          const l = lines[j];
          if (!l.trim()) {  // a blank line: the item goes on if deeper lines follow, the list if another item does
            let k = j;
            while (k < lines.length && !lines[k].trim()) k++;
            if (k < lines.length && indentOf(lines[k]) > base) { rest.push(...lines.slice(j, k)); j = k; continue; }
            if (k < lines.length && sameKind(lines[k])) j = k;
            break;
          }
          if (indentOf(l) <= base && (ITEM.test(l) || indentOf(l) === 0 || startsBlock(j))) break;
          if (!rest.length && !ITEM.test(l) && !startsBlock(j)) text.push(l.trim());  // more text of the item itself
          else rest.push(l);
          j++;
        }
        items.push(`<li>${inline(text.join('\n'))}${rest.length ? md(rest.join('\n')) : ''}</li>`);
      }
      const n = ordered ? parseInt(ITEM.exec(lines[at])[1], 10) : 1;  // "8." after a heading keeps counting from 8
      return {next: j, html: ordered ? `<ol${n !== 1 ? ` start="${n}"` : ''}>${items.join('')}</ol>` : `<ul>${items.join('')}</ul>`};
    }
    const out = [];
    let i = 0, m;
    while (i < lines.length) {
      const l = lines[i];
      if (FENCE.test(l)) {
        const buf = [];
        for (i++; i < lines.length && !FENCE.test(lines[i]); i++) buf.push(lines[i]);
        i++;
        out.push(`<pre><code>${esc(buf.join('\n'))}</code></pre>`);
      } else if (RULE.test(l)) {
        out.push('<hr>');
        i++;
      } else if ((m = HEADING.exec(l))) {
        const n = Math.min(6, m[1].length + 2);  // page owns h1/h2
        out.push(`<h${n}>${inline(m[2])}</h${n}>`);
        i++;
      } else if (isTable(i)) {
        const head = cells(l), rows = [];
        for (i += 2; i < lines.length && /^\s*\|/.test(lines[i]); i++) rows.push(cells(lines[i]));
        // a column whose filled cells all look numeric ("0.81", "-3", "12%", "361/602") is right-aligned
        const NUMERIC = /^[-+]?(\d[\d,]*(\.\d+)?|\.\d+)(%|\s*\/\s*\d[\d,]*)?(\s*\(\s*[-+]?(\d+(\.\d+)?|\.\d+)%?\s*\))?$/;  // also "588/602 (0.977)"
        const isNum = head.map((_, k) => rows.some(r => (r[k] || '').trim()) && rows.every(r => !(r[k] || '').trim() || NUMERIC.test(r[k].replace(/`/g, '').trim())));
        const td = (tag, c, k) => `<${tag}${isNum[k] ? ' class="num"' : ''}>${inline(c)}</${tag}>`;
        out.push(`<div class="scroll"><table class="mdt"><thead><tr>${head.map((c, k) => td('th', c, k)).join('')}</tr></thead><tbody>` +
          rows.map(r => `<tr>${head.map((_, k) => td('td', r[k] ?? '', k)).join('')}</tr>`).join('') + '</tbody></table></div>');
      } else if (ITEM.test(l)) {
        const r = list(i);
        out.push(r.html);
        i = r.next;
      } else if (QUOTE.test(l)) {
        const buf = [];
        while (i < lines.length && QUOTE.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ''));
        out.push(`<blockquote>${md(buf.join('\n'))}</blockquote>`);
      } else if (!l.trim()) {
        i++;
      } else {
        const buf = [lines[i++]];  // always consume one line, so the loop always advances
        while (i < lines.length && lines[i].trim() && !startsBlock(i)) buf.push(lines[i++]);
        out.push(`<p>${inline(buf.join('\n'))}</p>`);
      }
    }
    return out.join('\n');
  }

  // ---- walkthrough: "short version / --- / # 完整原文 / full text". Returns {head, full} or null.
  // Prefers a --- line whose next non-blank line is a 完整原文 heading; else the first such heading.
  function splitFull(body) {
    const lines = String(body ?? '').replace(/\r\n?/g, '\n').split('\n');
    const isFull = l => /^#{1,6}\s*完整原文\s*$/.test((l || '').trim());
    for (let i = 0; i < lines.length; i++) {
      if (!/^\s*-{3,}\s*$/.test(lines[i])) continue;
      let j = i + 1;
      while (j < lines.length && !lines[j].trim()) j++;
      if (isFull(lines[j])) return {head: lines.slice(0, i).join('\n'), full: lines.slice(i).join('\n')};
    }
    const k = lines.findIndex(isFull);
    return k > 0 ? {head: lines.slice(0, k).join('\n'), full: lines.slice(k).join('\n')} : null;
  }

  // first sentence of a section (e.g. 假设) for one-line summaries
  function firstSentence(body, title, max = 80) {
    const lines = String(body ?? '').split('\n');
    const at = lines.findIndex(l => new RegExp('^##\\s*' + title + '\\s*$').test(l.trim()));
    let text = '';
    if (at >= 0) {
      for (let i = at + 1; i < lines.length && !/^##\s/.test(lines[i]); i++) if (lines[i].trim()) { text = lines[i].trim(); break; }
    }
    text = text.replace(new RegExp('^' + title + '[:：]\\s*'), '');
    const m = /^(.*?[。！？!?；;])/.exec(text);
    if (m) text = m[1];
    return text.length > max ? text.slice(0, max) + '…' : text;
  }

  // ---- inline SVG line chart for one metric key of a metrics.jsonl series
  function chart(points, key, w = 520, h = 150) {
    const pts = (points || []).filter(p => typeof p[key] === 'number' && isFinite(p[key]) && typeof p.step === 'number');
    if (!pts.length) return '';
    const xs = pts.map(p => p.step), ys = pts.map(p => p[key]);
    let x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    if (x0 === x1) x1 = x0 + 1;
    if (y0 === y1) { const pad = Math.abs(y0) * 0.05 || 1; y0 -= pad; y1 += pad; }
    const L = 58, R = 12, T = 10, B = 22;
    const X = x => (L + (x - x0) / (x1 - x0) * (w - L - R)).toFixed(1);
    const Y = y => (T + (1 - (y - y0) / (y1 - y0)) * (h - T - B)).toFixed(1);
    const d = pts.map((p, k) => (k ? 'L' : 'M') + X(p.step) + ' ' + Y(p[key])).join('');
    const last = pts[pts.length - 1];
    return `<figure class="chart"><figcaption><b>${esc(key)}</b>
        <span class="small">最新 ${num(last[key])}（step ${num(last.step)}）· 最小 ${num(Math.min(...ys))} · 最大 ${num(Math.max(...ys))}</span></figcaption>
      <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(key)}">
        <line class="ax" x1="${L}" y1="${h - B}" x2="${w - R}" y2="${h - B}"/>
        <line class="ax" x1="${L}" y1="${T}" x2="${L}" y2="${h - B}"/>
        <text x="${L - 6}" y="${T + 8}" text-anchor="end">${short(y1)}</text>
        <text x="${L - 6}" y="${h - B}" text-anchor="end">${short(y0)}</text>
        <text x="${L}" y="${h - 6}">${short(x0)}</text>
        <text x="${w - R}" y="${h - 6}" text-anchor="end">${short(x1)}</text>
        ${pts.length > 1 ? `<path class="ln" d="${d}"/>` : `<circle class="pt" cx="${X(last.step)}" cy="${Y(last[key])}" r="3"/>`}
      </svg></figure>`;
  }

  // ---- charts from chart_data (charts.py). The cells drawn here are the cells plotTable lists: one source for both.
  // Bars grow from zero, at most 24px thick, round at the data end; lines 2px; markers with a ring in the surface colour;
  // a control group is grey, never a series colour; text is in the text colours, never in a series colour.
  const SERIES_COLORS = 8;
  const seriesColor = ci => ci >= 0 && ci < SERIES_COLORS ? `var(--s${ci + 1})` : 'var(--muted)';
  function niceTicks(lo, hi, n = 4) {
    if (!(hi > lo)) { const pad = Math.abs(lo) * 0.05 || 1; lo -= pad; hi += pad; }
    const raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(x => x >= raw - 1e-12);
    const out = [];
    for (let v = Math.floor(lo / step + 1e-9) * step; v < hi + step - step * 1e-9; v += step) out.push(+v.toPrecision(12));
    return out;
  }
  const textWidth = t => [...String(t)].reduce((w, ch) => w + (ch.charCodeAt(0) > 255 ? 11.5 : 6.3), 0);
  const fitText = (t, w) => { t = String(t); if (textWidth(t) <= w) return t; let out = ''; for (const ch of t) { if (textWidth(out + ch + '…') > w) break; out += ch; } return out + '…'; };
  const rangeText = c => typeof c.lo !== 'number' || typeof c.hi !== 'number' ? '' : `${num(c.lo)}–${num(c.hi)}`;
  const rangeKind = c => c.err === 'runs' ? `${c.n} 次运行的最低到最高` : c.err === 'binomial' ? '95% 区间（按条数算）' : '';
  // o: {name: {x, y, color, facet, group, xm, better}, href: cell -> url | null, runHref: run id -> url | null,
  //     label: (axis key, value) -> text shown for it (a test set's name for its id)}
  function plot(chart, o = {}) {
    const name = o.name || {}, href = o.href || (() => null), runHref = o.runHref || (() => null), lab = (k, v) => o.label && v != null ? o.label(k, v) : v;
    const cells = chart.cells || [], series = chart.series || [], probs = (chart.problems || []).map(esc).join('；');
    if (!cells.length && !series.length) return `<div class="plot"><div class="none">画不出来：${probs || '没有可画的数'}</div></div>`;
    const kind = series.length ? 'steps' : chart.type === 'line' || chart.type === 'scatter' ? chart.type : 'bar';
    const ys = series.length ? series.flatMap(x => x.points.map(p => p[1])) : cells.flatMap(c => [c.value, c.lo, c.hi].filter(v => typeof v === 'number'));
    let lo = Math.min(...ys), hi = Math.max(...ys);
    if (kind === 'bar') { lo = Math.min(0, lo); hi = Math.max(0, hi); }
    else { const pad = (hi - lo) * 0.08, positive = lo >= 0; lo -= pad; hi += pad; if (positive) lo = Math.max(0, lo); }   // values that are never negative get no negative axis
    const ticks = niceTicks(lo, hi);
    lo = ticks[0]; hi = ticks[ticks.length - 1];
    const facets = series.length ? [null] : [...new Set(cells.map(c => c.facet))];
    const W = facets.length > 1 ? 380 : 580, H = 236, L = 50, R = 14, T = 12, Bm = 36, y0 = H - Bm;
    const Y = v => T + (y0 - T) * (1 - (v - lo) / (hi - lo));
    const grid = ticks.map(t => `<line class="pg${t === 0 ? ' zero' : ''}" x1="${L}" x2="${W - R}" y1="${Y(t).toFixed(1)}" y2="${Y(t).toFixed(1)}"/>` +
      `<text class="pt" x="${L - 6}" y="${(Y(t) + 4).toFixed(1)}" text-anchor="end">${short(t)}</text>`).join('');
    const tip = c => `${c.facet != null ? lab(chart.facet, c.facet) + ' · ' : ''}${lab(chart.x, c.x)}${c.color != null ? ' · ' + lab(chart.color, c.color) : ''}${c.baseline ? '（对照组）' : ''}：${num(c.value)}` +
      `${rangeText(c) ? `（${rangeText(c)}，${rangeKind(c)}）` : ''} · 运行 ${c.runs.join('、')}`;
    const link = (c, inner) => { const h = href(c); return `<a${h ? ` href="${esc(h)}"` : ''} class="pm" data-runs="${esc(c.runs.join(','))}"><title>${esc(tip(c))}</title>${inner}</a>`; };
    const whisker = (c, x) => typeof c.lo !== 'number' ? '' : `<path class="pw" d="M${x.toFixed(1)} ${Y(c.lo).toFixed(1)}V${Y(c.hi).toFixed(1)}M${(x - 4).toFixed(1)} ${Y(c.lo).toFixed(1)}h8M${(x - 4).toFixed(1)} ${Y(c.hi).toFixed(1)}h8"/>`;
    const fill = c => c.baseline ? 'class="pbase"' : `style="fill:${seriesColor(c.ci)}"`;
    const dot = (c, x) => `<circle class="pd" ${fill(c)} cx="${x.toFixed(1)}" cy="${Y(c.value).toFixed(1)}" r="5"/>`;
    // tag: "（对照）" under a control group, kept whole when the name has to be cut (a bar of 0 has no colour to tell it by)
    const xLabel = (t, x, w, tag = '') => `<text class="px${tag ? ' pxbase' : ''}" x="${x.toFixed(1)}" y="${y0 + 15}" text-anchor="middle"><title>${esc(t + tag)}</title>${esc(fitText(t, w - textWidth(tag)) + tag)}</text>`;
    const baseTag = (cs, x) => { const here = cs.filter(c => c.x === x); return here.length && here.every(c => c.baseline) ? '（对照）' : ''; };
    const numbers = vs => vs.every(v => v !== '' && isFinite(Number(v)));
    function panel(cs) {
      let body = '';
      if (kind === 'steps') {
        const xs = series.flatMap(x => x.points.map(p => p[0])), a = Math.min(...xs), b = Math.max(...xs) === a ? a + 1 : Math.max(...xs);
        const X = v => L + (v - a) / (b - a) * (W - L - R);
        body = series.map(x => { const h = runHref(x.run), d = x.points.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join('');
          return `<a${h ? ` href="${esc(h)}"` : ''} class="pm" data-runs="${esc(x.run)}"><title>${esc(x.label)} · 运行 ${esc(x.run)}</title><path class="pline" style="stroke:${seriesColor(x.ci)}" d="${d}"/></a>`; }).join('') +
          `<text class="px" x="${L}" y="${y0 + 15}">${short(a)}</text><text class="px" x="${W - R}" y="${y0 + 15}" text-anchor="end">${short(b)}</text>`;
      } else if (kind === 'scatter') {
        const tx = niceTicks(Math.min(...cs.map(c => c.xv)), Math.max(...cs.map(c => c.xv)), 5), a = tx[0], b = tx[tx.length - 1];
        const X = v => L + (v - a) / (b - a) * (W - L - R);
        body = tx.map(t => `<text class="px" x="${X(t).toFixed(1)}" y="${y0 + 15}" text-anchor="middle">${short(t)}</text>`).join('') +
          cs.map(c => link(c, `<circle class="phit" cx="${X(c.xv).toFixed(1)}" cy="${Y(c.value).toFixed(1)}" r="12"/>` + whisker(c, X(c.xv)) + dot(c, X(c.xv)) +
            (cs.length <= 8 && chart.x ? `<text class="pl" x="${(X(c.xv) + 10).toFixed(1)}" y="${(Y(c.value) + 4).toFixed(1)}">${esc(fitText(lab(chart.x, c.x), 110))}</text>` : ''))).join('');
      } else {
        const xs = [...new Set(cs.map(c => c.x))], band = (W - L - R) / xs.length, asNum = kind === 'line' && numbers(xs) && xs.length > 1;
        const xa = Math.min(...xs.map(Number)), xb = Math.max(...xs.map(Number));
        const center = x => asNum ? L + 20 + (Number(x) - xa) / (xb - xa) * (W - L - R - 40) : L + band * (xs.indexOf(x) + 0.5);
        body = xs.map(x => xLabel(lab(chart.x, x), center(x), asNum ? 60 : band - 6, baseTag(cs, x))).join('');
        if (kind === 'line') {
          for (const key of [...new Set(cs.map(c => c.color))]) {
            const pts = cs.filter(c => c.color === key);
            if (pts.length > 1) body += `<path class="pline" style="stroke:${seriesColor(pts[0].ci)}" d="${pts.map((c, i) => (i ? 'L' : 'M') + center(c.x).toFixed(1) + ' ' + Y(c.value).toFixed(1)).join('')}"/>`;
          }
          body += cs.map(c => link(c, `<circle class="phit" cx="${center(c.x).toFixed(1)}" cy="${Y(c.value).toFixed(1)}" r="12"/>` + whisker(c, center(c.x)) + dot(c, center(c.x)))).join('');
        } else {
          body += xs.map(x => { const here = cs.filter(c => c.x === x), k = here.length, bw = Math.max(3, Math.min(24, (band - 10) / k - 2)), left = center(x) - (k * bw + (k - 1) * 2) / 2;
            return here.map((c, j) => { const bx = left + j * (bw + 2), top = Math.min(Y(0), Y(c.value)), bot = Math.max(Y(0), Y(c.value)), r = Math.min(4, bw / 2, bot - top);
              const d = c.value >= 0 ? `M${bx.toFixed(1)} ${bot.toFixed(1)}V${(top + r).toFixed(1)}q0 ${-r} ${r} ${-r}h${(bw - 2 * r).toFixed(1)}q${r} 0 ${r} ${r}V${bot.toFixed(1)}Z`
                : `M${bx.toFixed(1)} ${top.toFixed(1)}V${(bot - r).toFixed(1)}q0 ${r} ${r} ${r}h${(bw - 2 * r).toFixed(1)}q${r} 0 ${r} ${-r}V${top.toFixed(1)}Z`;
              return link(c, `<rect class="phit" x="${(bx - 1).toFixed(1)}" y="${T}" width="${(bw + 2).toFixed(1)}" height="${y0 - T}"/><path ${fill(c)} d="${d}"/>` + whisker(c, bx + bw / 2)); }).join(''); }).join('');
        }
      }
      return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(chart.title || name.y || '')}">${grid}${body}</svg>`;
    }
    const colors = kind === 'steps' ? series.map(x => [x.label, x.ci]) : (chart.colors || []).map(v => [v, (cells.find(c => c.color === v) || {ci: SERIES_COLORS}).ci]);
    const legend = [...(colors.length > 1 || (kind === 'steps' && colors.length) ? colors.slice(0, 12).map(([v, ci]) => `<span><i style="background:${seriesColor(ci)}"></i>${esc(kind === 'steps' ? v : lab(chart.color, v))}</span>`) : []),
      ...(cells.some(c => c.baseline) ? ['<span><i class="pbase"></i>对照组</span>'] : []),
      ...[...new Set(cells.map(rangeKind).filter(Boolean))].map(t => `<span><i class="pwk"></i>竖线：${t}</span>`)];
    const axes = [name.y ? `纵轴：${esc(name.y)}${name.better ? `（${esc(name.better)}）` : ''}` : '', name.group ? esc(name.group) : '',
      kind === 'steps' ? '横轴：训练步数' : kind === 'scatter' ? `横轴：${esc(name.xm || '')}` : name.x ? `横轴：${esc(name.x)}` : '',
      name.color && colors.length > 1 ? `颜色：${esc(name.color)}` : ''].filter(Boolean).join(' · ');
    return `<div class="plot">${chart.title ? `<div class="ph"><b>${esc(chart.title)}</b></div>` : ''}<div class="small">${axes}</div>
      ${legend.length ? `<div class="plegend">${legend.join('')}</div>` : ''}
      <div class="pfacets">${facets.map(f => `<div class="pf">${facets.length > 1 ? `<div class="small">${esc(name.facet || '')}：${esc(lab(chart.facet, f))}</div>` : ''}${panel(series.length ? [] : cells.filter(c => c.facet === f))}</div>`).join('')}</div>
      ${probs ? `<div class="small pwarn">${probs}</div>` : ''}</div>`;
  }
  // the numbers of a chart as a table: a row per cell, in the order drawn
  function plotTable(chart, o = {}) {
    const name = o.name || {}, runHref = o.runHref || (() => null), cells = chart.cells || [], lab = (k, v) => o.label && v != null ? o.label(k, v) : v;
    if (!cells.length) return '';
    const facet = cells.some(c => c.facet != null), color = cells.some(c => c.color != null), xm = chart.type === 'scatter';
    const runs = c => c.runs.slice(0, 4).map(id => { const h = runHref(id); return h ? `<a href="${esc(h)}">${esc(id)}</a>` : esc(id); }).join('、') + (c.runs.length > 4 ? ` 等 ${c.runs.length} 次` : '');
    return `<div class="scroll"><table class="mt plott"><tr>${facet ? `<th>${esc(name.facet || '分面')}</th>` : ''}<th>${esc(name.x || '运行')}</th>${color ? `<th>${esc(name.color || '分组')}</th>` : ''}` +
      `${xm ? `<th>${esc(name.xm || '横轴')}</th>` : ''}<th>${esc(name.y || '值')}</th><th>范围</th><th>运行</th></tr>` +
      cells.map(c => `<tr>${facet ? `<td>${esc(lab(chart.facet, c.facet))}</td>` : ''}<td>${esc(lab(chart.x, c.x))}${c.baseline ? ' <span class="tag2">对照</span>' : ''}</td>${color ? `<td>${esc(lab(chart.color, c.color))}</td>` : ''}` +
        `${xm ? `<td class="num">${num(c.xv)}</td>` : ''}<td class="num">${num(c.value)}</td><td>${rangeText(c) ? `${rangeText(c)} <span class="small">${rangeKind(c)}</span>` : '<span class="small">没有</span>'}</td>` +
        `<td>${runs(c)}</td></tr>`).join('') + '</table></div>';
  }

  // ---- metrics: nested objects -> "测试集.acc"; grouped by first-level key
  function flatten(obj, prefix = '', out = {}) {
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return out;
    for (const [k, v] of Object.entries(obj)) {
      const key = prefix ? prefix + '.' + k : k;
      if (v && typeof v === 'object' && !Array.isArray(v)) flatten(v, key, out);
      else out[key] = v;
    }
    return out;
  }
  const isObj = v => v && typeof v === 'object' && !Array.isArray(v);
  // One run's values in group g, keyed by column name relative to the group.
  // Groups are the first-level keys of metrics whose value is an object; top-level scalars form group ''.
  function groupValues(metrics, g) {
    if (!isObj(metrics)) return {};
    if (g) return isObj(metrics[g]) ? flatten(metrics[g]) : {};
    const out = {};
    for (const [k, v] of Object.entries(metrics)) if (!isObj(v)) out[k] = v;
    return out;
  }
  const hasNumber = vals => Object.values(vals).some(v => typeof v === 'number' && isFinite(v));
  // -> [{name, cols: [relative column names], runs: how many metrics objects have a number in it}]
  function metricGroups(metricsList) {
    const groups = new Map();
    for (const m of metricsList) {
      if (!isObj(m)) continue;
      const names = new Set(Object.entries(m).map(([k, v]) => isObj(v) ? k : ''));
      for (const g of names) {
        const vals = groupValues(m, g);
        if (!groups.has(g)) groups.set(g, {name: g, cols: new Set(), runs: 0});
        const e = groups.get(g);
        Object.keys(vals).forEach(c => e.cols.add(c));
        if (hasNumber(vals)) e.runs++;
      }
    }
    return [...groups.values()].map(e => ({name: e.name, cols: [...e.cols], runs: e.runs}));
  }

  // ---- project.json "display": optional presentation preferences of a project.
  //   default_group: string; group_order: [string]; primary_metrics: [string];
  //   ratio: {column: [numerator column, denominator column]}. Column names are relative to the group.
  // Anything unusable is dropped and reported in .problems; the page then falls back to its defaults.
  function parseDisplay(raw) {
    const out = {defaultGroup: null, order: [], primary: [], settings: [], ratio: {}, headline: null, cost: null, problems: []};
    if (raw == null) return out;
    if (!isObj(raw)) { out.problems.push('display 应为对象'); return out; }
    const strList = v => Array.isArray(v) && v.every(x => typeof x === 'string');
    for (const [k, v] of Object.entries(raw)) {
      if (k === 'default_group') typeof v === 'string' ? out.defaultGroup = v : out.problems.push('default_group 应为字符串');
      else if (k === 'group_order') strList(v) ? out.order = v : out.problems.push('group_order 应为字符串列表');
      else if (k === 'primary_metrics') strList(v) ? out.primary = v : out.problems.push('primary_metrics 应为字符串列表');
      else if (k === 'settings') strList(v) ? out.settings = v : out.problems.push('settings 应为字符串列表（做表格列的设置名）');
      else if (k === 'ratio') {
        if (!isObj(v)) { out.problems.push('ratio 应为对象'); continue; }
        for (const [col, pair] of Object.entries(v)) {
          if (strList(pair) && pair.length === 2) out.ratio[col] = pair;
          else out.problems.push(`ratio.${col} 应为 [分子列, 分母列]`);
        }
      } else if (k === 'headline') {
        if (isObj(v) && typeof v.group === 'string' && typeof v.metric === 'string' && (v.better === 'higher' || v.better === 'lower'))
          out.headline = {group: v.group, metric: v.metric, better: v.better};
        else out.problems.push('headline 应为 {group, metric, better: "higher" 或 "lower"}');
      } else if (k === 'cost') typeof v === 'string' ? out.cost = v : out.problems.push('cost 应为字符串（花费的指标名）');
      else out.problems.push(`不认识的字段 ${k}`);
    }
    return out;
  }

  // Groups in display order (group_order first, then by run count) and the default selection.
  function arrangeGroups(groups, disp) {
    const order = (disp && disp.order) || [];
    const listed = order.map(n => groups.find(g => g.name === n)).filter(Boolean);
    const rest = groups.filter(g => !order.includes(g.name))
      .sort((a, b) => b.runs - a.runs || (a.name === '') - (b.name === '') || a.name.localeCompare(b.name));
    const ordered = [...listed, ...rest];
    const want = disp && disp.defaultGroup;
    const max = Math.max(0, ...groups.map(g => g.runs));
    const preferred = want != null && groups.some(g => g.name === want) ? want : null;
    const fallback = (ordered.find(g => g.runs === max) || ordered[0] || {name: null}).name;
    return {ordered, defaultName: preferred ?? fallback, missingDefault: want != null && preferred == null ? want : null};
  }

  // ---- which recorded runs sit on GPU g of server `server` (match by pid, else by listed GPUs)
  function runsOnGpu(runs, server, g) {
    const pids = new Set((g.procs || []).map(p => p.pid));
    return (runs || []).filter(r => r.server === server && (
      (r.pid != null && pids.has(Number(r.pid))) ||
      (Array.isArray(r.gpus) && r.gpus.map(Number).includes(g.index))));
  }

  // ---- horizontal bars: items [{label, value, html?, href?, dim?, on?}]. better: 'higher' | 'lower' | null.
  // Sorted best first when the direction is known (largest first otherwise); the best non-dim bar is marked
  // only when the direction is known. dim = not comparable (e.g. a spot check), drawn hatched.
  function bars(items, better = null) {
    const ok = (items || []).filter(x => typeof x.value === 'number' && isFinite(x.value));
    if (!ok.length) return '';
    const vals = ok.map(x => x.value), lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), span = hi - lo || 1;
    const sorted = [...ok].sort((a, b) => better === 'lower' ? a.value - b.value : b.value - a.value);
    const fair = sorted.filter(x => !x.dim);
    const best = better && fair.length ? fair[0] : null;
    return '<div class="bars">' + sorted.map(x => {
      const left = ((Math.min(x.value, 0) - lo) / span * 100).toFixed(1), width = (Math.abs(x.value) / span * 100).toFixed(1);
      const cls = 'brow' + (x === best ? ' best' : '') + (x.dim ? ' dim' : '') + (x.on ? ' on' : '');
      const tag = x.href ? 'a' : 'div';
      return `<${tag} class="${cls}"${x.href ? ` href="${esc(x.href)}"` : ''} title="${esc(x.label)}${x.dim ? '（不参与比较）' : ''}">` +
        `<span class="bl">${esc(x.label)}</span><span class="bt"><i style="margin-left:${left}%;width:${width}%"></i></span>` +
        `<span class="bv">${x.html ?? num(x.value)}</span></${tag}>`;
    }).join('') + '</div>';
  }

  // ---- objects as a two-column key/value table (never a one-line dict). Nested keys are dotted.
  function kvTable(obj) {
    if (!isObj(obj)) return obj == null ? '' : `<span>${esc(typeof obj === 'object' ? JSON.stringify(obj) : obj)}</span>`;
    const flat = flatten(obj);
    const keys = Object.keys(flat);
    if (!keys.length) return '<span class="faint">（空）</span>';
    const val = v => typeof v === 'number' ? num(v) : Array.isArray(v) ? v.map(x => esc(typeof x === 'object' ? JSON.stringify(x) : x)).join('、')
      : v == null ? '<span class="faint">null</span>' : esc(v);
    return '<table class="kv">' + keys.map(k => `<tr><th>${esc(k)}</th><td${typeof flat[k] === 'number' ? ' class="num"' : ''}>${val(flat[k])}</td></tr>`).join('') + '</table>';
  }

  // ---- the run that is best on display.headline: {run, value, vals} or null.
  // Not eligible: kind data or smoke, and spot checks that scored only part of a set (n < of in that group).
  function bestRun(runs, headline) {
    if (!headline) return null;
    let best = null;
    for (const r of runs || []) {
      const x = r.run || {};
      if (x.kind === 'data' || x.kind === 'smoke') continue;
      const vals = groupValues(x.metrics, headline.group), v = vals[headline.metric];
      if (typeof v !== 'number' || !isFinite(v)) continue;
      if (typeof vals.n === 'number' && typeof vals.of === 'number' && vals.n < vals.of) continue;
      if (!best || (headline.better === 'higher' ? v > best.value : v < best.value)) best = {run: r, value: v, vals};
    }
    return best;
  }

  // ---- recent activity derived from the records: [{t (epoch s), text, tab, item}], newest first
  function events(d) {
    const out = [], ts = iso => { const t = Date.parse(iso); return isNaN(t) ? null : t / 1000; };
    const add = (t, text, tab, item = null, kind = tab) => { if (typeof t === 'number' && isFinite(t)) out.push({t, text, tab, item, kind}); };
    const idOf = rec => rec.meta && rec.meta.id || rec.file.split('/').pop().replace(/\.md$/, '');
    if (d.plan) add(d.plan.mtime, '整体方案有更新', 'docs', 'plan');
    for (const v of d.versions || []) add(ts(v.meta.date) ?? v.mtime, `定版 ${idOf(v)}${v.meta.title ? '：' + v.meta.title : ''}`, 'roadmap', idOf(v));
    for (const t of d.tracks || []) {
      const name = t.meta.title || idOf(t);
      add(ts(t.meta.started), `开启支线「${name}」`, 'experiments', null);
      if (t.meta.ended) add(ts(t.meta.ended), `支线「${name}」结束${t.meta.status ? '（' + t.meta.status + '）' : ''}`, 'roadmap', idOf(t));
    }
    for (const a of d.attempts || []) add(a.mtime, `尝试「${idOf(a)}」${a.meta.status ? '：' + a.meta.status : ''}`, 'experiments', idOf(a), 'attempt');
    for (const r of d.runs || []) {
      const x = r.run || {}, id = x.id || r.id;
      const where = x.server ? `（${x.server}${Array.isArray(x.gpus) && x.gpus.length ? ' 卡 ' + x.gpus.join(',') : ''}）` : '';
      const start = ts(x.started), end = ts(x.ended);
      if (start != null) add(start, `运行 ${id} 开始${where}`, 'runs', id);
      if (end != null) add(end, `运行 ${id} 结束${x.status ? '：' + x.status : ''}`, 'runs', id);
      if (start == null && end == null) add(r.mtime, `运行 ${id} 有更新${x.status ? '：' + x.status : ''}`, 'runs', id);
    }
    return out.sort((a, b) => b.t - a.t);
  }
  // Fold a burst of attempt-record updates (e.g. a batch rewrite) into one line: within `gap` seconds of each other.
  function foldEvents(evs, gap = 600) {
    const out = [];
    for (const e of evs) {
      const prev = out[out.length - 1];
      if (e.kind === 'attempt' && prev && (prev.kind === 'attempt' || prev.kind === 'attempts') && prev.tLast - e.t <= gap) {
        if (prev.kind === 'attempt') Object.assign(prev, {kind: 'attempts', n: 1, item: null});
        prev.n++; prev.tLast = e.t; prev.text = `${prev.n} 条尝试记录有更新`;
      } else out.push({...e, tLast: e.t});
    }
    return out;
  }

  // ---- setup.json as lookups: datasets / metrics / methods by id, and the method of each run
  function setupIndex(setup) {
    const list = k => Array.isArray(setup && setup[k]) ? setup[k].filter(x => isObj(x) && typeof x.id === 'string') : [];
    const byId = xs => new Map(xs.map(x => [x.id, x]));
    const methods = list('methods'), runMethod = new Map();
    for (const m of methods) for (const r of Array.isArray(m.runs) ? m.runs : []) if (!runMethod.has(String(r))) runMethod.set(String(r), m);
    return {goal: setup && typeof setup.goal === 'string' ? setup.goal : '', datasets: byId(list('datasets')), models: list('models'),
      metrics: byId(list('metrics')), methods, runMethod, present: !!setup};
  }

  // ---- the roadmap tree: versions (by date) > tracks hung on them > attempts (by date).
  // A track hangs under its from_version; without a valid one, under the version that merged it.
  function roadmapTree(d) {
    const key = x => String(x.meta.date || x.meta.started || x.file);
    const id = x => typeof x.meta.id === 'string' ? x.meta.id : null;
    const versions = [...(d.versions || [])].sort((a, b) => key(a).localeCompare(key(b)));
    const tracks = [...(d.tracks || [])].sort((a, b) => key(a).localeCompare(key(b)));
    const vids = new Set(versions.map(id).filter(Boolean)), tids = new Set(tracks.map(id).filter(Boolean));
    const mergedInto = new Map();
    for (const v of versions) for (const t of Array.isArray(v.meta.merged_tracks) ? v.meta.merged_tracks : []) if (id(v) && !mergedInto.has(t)) mergedInto.set(t, id(v));
    const home = t => vids.has(t.meta.from_version) ? t.meta.from_version : mergedInto.get(id(t)) || null;
    const attemptsOf = t => id(t) ? (d.attempts || []).filter(a => a.meta.track === id(t)).sort((a, b) => key(a).localeCompare(key(b))) : [];
    const node = t => ({track: t, merged: mergedInto.get(id(t)) || null, attempts: attemptsOf(t)});
    return {
      versions: versions.map(v => ({version: v, tracks: tracks.filter(t => id(v) && home(t) === id(v)).map(node)})),
      loose: tracks.filter(t => !home(t)).map(node),
      orphans: (d.attempts || []).filter(a => !tids.has(a.meta.track)).sort((a, b) => key(a).localeCompare(key(b))),
    };
  }

  // ---- the experiment flow as a branch graph: the start and the versions on the main line (lane 0), one lane per
  // track from where it forks to where it merges or ends, the track's attempts down its lane. One node per row;
  // rows follow the dependencies (fork, chain, merge, version parent, after) and then the dates.
  function flowLayout(d) {
    const sid = x => typeof x.meta.id === 'string' ? x.meta.id : null;
    const akey = a => String(a.meta.id || a.file.split('/').pop().replace(/\.md$/, ''));
    const day10 = x => (typeof x === 'string' ? x : '').slice(0, 10);
    const adate = a => day10(a.meta.date) || (akey(a).match(/^\d{4}-\d{2}-\d{2}/) || [''])[0] || '9999';
    const versions = (d.versions || []).filter(sid), tracks = (d.tracks || []).filter(sid), attempts = d.attempts || [];
    const vids = new Set(versions.map(sid)), tids = new Set(tracks.map(sid));
    const nodes = new Map(), deps = new Map(), edges = [];
    const add = (key, type, ref, date) => { if (!nodes.has(key)) { nodes.set(key, {key, type, ref, date, lane: 0}); deps.set(key, new Set()); } };
    const link = (from, to, kind) => {
      if (!nodes.has(from) || !nodes.has(to) || from === to || deps.get(to).has(from)) return;
      deps.get(to).add(from); edges.push({from, to, kind});
    };
    add('start', 'start', null, '');
    for (const v of versions) add('v:' + sid(v), 'version', v, day10(v.meta.date) || '9999');
    const mergedInto = new Map();
    for (const v of versions) for (const t of Array.isArray(v.meta.merged_tracks) ? v.meta.merged_tracks : []) if (!mergedInto.has(String(t))) mergedInto.set(String(t), sid(v));
    const attsOf = new Map();
    for (const a of attempts) { const t = tids.has(a.meta.track) ? a.meta.track : null; if (!attsOf.has(t)) attsOf.set(t, []); attsOf.get(t).push(a); }
    for (const list of attsOf.values()) list.sort((x, y) => adate(x).localeCompare(adate(y)) || akey(x).localeCompare(akey(y)));
    const chains = tracks.map(t => ({key: 't:' + sid(t), track: t, list: attsOf.get(sid(t)) || []}));
    if ((attsOf.get(null) || []).length) chains.push({key: 't:', track: null, list: attsOf.get(null)});  // attempts without a track share a lane
    for (const ch of chains) add(ch.key, 'track', ch.track, day10(ch.track && ch.track.meta.started) || (ch.list[0] ? adate(ch.list[0]) : '9999'));
    for (const a of attempts) add('a:' + akey(a), 'attempt', a, adate(a));
    for (const v of versions) link(vids.has(v.meta.parent) ? 'v:' + v.meta.parent : 'start', 'v:' + sid(v), 'main');
    for (const ch of chains) {
      const t = ch.track;
      ch.from = t && vids.has(t.meta.from_version) ? 'v:' + t.meta.from_version : 'start';
      link(ch.from, ch.key, 'fork');
      let prev = ch.key;
      for (const a of ch.list) { link(prev, 'a:' + akey(a), 'lane'); prev = 'a:' + akey(a); }
      ch.last = prev;
      ch.into = t && mergedInto.get(sid(t)) ? 'v:' + mergedInto.get(sid(t)) : null;
      if (ch.into) link(prev, ch.into, 'merge');
    }
    for (const a of attempts) for (const p of Array.isArray(a.meta.after) ? a.meta.after : []) link('a:' + p, 'a:' + akey(a), 'after');
    // rows: dependencies first, then dates; on the same date attempts come before the version that merges them
    const TYPE = {start: 0, track: 1, attempt: 2, version: 3};
    const cmp = (x, y) => x.date.localeCompare(y.date) || TYPE[x.type] - TYPE[y.type] || x.key.localeCompare(y.key);
    const indeg = new Map([...deps].map(([k, s]) => [k, s.size])), out = new Map([...nodes.keys()].map(k => [k, []]));
    for (const [k, s] of deps) for (const f of s) out.get(f).push(k);
    // keep a track's steps together: after a node, its own next step (same lane) goes first if it is ready
    const next = new Map();
    for (const ch of chains) { let prev = ch.key; for (const a of ch.list) { next.set(prev, 'a:' + akey(a)); prev = 'a:' + akey(a); } }
    const order = [];
    let ready = [...nodes.values()].filter(n => !indeg.get(n.key));
    while (ready.length) {
      ready.sort(cmp);
      const last = order[order.length - 1], cont = last && ready.findIndex(r => r.key === next.get(last.key));
      if (cont > 0) ready.unshift(ready.splice(cont, 1)[0]);
      const n = ready.shift();
      order.push(n);
      for (const k of out.get(n.key)) { indeg.set(k, indeg.get(k) - 1); if (!indeg.get(k)) ready.push(nodes.get(k)); }
    }
    if (order.length < nodes.size) order.push(...[...nodes.values()].filter(n => !order.includes(n)).sort(cmp));  // a cycle in the records
    order.forEach((n, i) => { n.row = i; });
    // lanes: a track holds its lane from the row it forks at to the row it merges or ends; a free lane is reused
    const busy = [Infinity];
    const startRow = ch => nodes.get(ch.from).row;
    for (const ch of [...chains].sort((x, y) => startRow(x) - startRow(y) || nodes.get(x.key).row - nodes.get(y.key).row)) {
      const end = Math.max(nodes.get(ch.last).row, ch.into ? nodes.get(ch.into).row : 0);
      // a lane that merges into the very node this track forks from is free again there (merge comes in above, fork leaves below)
      let lane = busy.findIndex((b, i) => i > 0 && b <= startRow(ch));
      if (lane < 0) { lane = busy.length; busy.push(end); } else busy[lane] = end;
      ch.lane = lane;
      nodes.get(ch.key).lane = lane;
      for (const a of ch.list) nodes.get('a:' + akey(a)).lane = lane;
    }
    return {nodes: order, edges, lanes: busy.length,
      chains: chains.map(ch => ({key: ch.key, lane: ch.lane, last: ch.last, into: ch.into, status: ch.track ? ch.track.meta.status : null}))};
  }

  const projectUrl = (name, tab = 'overview', item = null) => '#/p/' + encodeURIComponent(name) + '/' + tab + (item != null ? '/' + encodeURIComponent(item) : '');

  // ---- GPUs: a card is free when no process is on it and almost no memory is used
  const FREE_MB = 500;
  const isFree = g => !(g.procs || []).length && (g.mem_used ?? 0) < FREE_MB;
  // free cards on servers whose latest poll succeeded (/api/status)
  const freeCount = status => (status && status.servers || [])
    .filter(s => s.status === 'ok').reduce((n, s) => n + (s.gpus || []).filter(isFree).length, 0);

  // display order of servers: h200, h100, a100, then the 6k machines (the user rarely uses those)
  // servers in the order the configuration lists them; unknown ones after, by name
  const serverRank = name => { const i = (SITE_.servers || []).indexOf(String(name)); return i < 0 ? 1e6 : i; };
  const sortServers = list => [...(list || [])].sort((a, b) => serverRank(a.name) - serverRank(b.name) || String(a.name).localeCompare(String(b.name)));

  // ---- the runs page: a table of runs, sortable, and a cross table of settings × settings
  const valueText = v => typeof v === 'string' ? v : JSON.stringify(v);
  // Which run settings (config keys, nested ones dotted) become table columns. A column is a key that most runs
  // shown have (minShare; keys only some runs have, like one engine's parameters, are left to the detail), whose
  // value differs between them, is mostly short (a sentence or a hash is left to the detail), and does not differ
  // in every one of four or more runs (a cost ledger, a timestamp). The first max of them in record order;
  // prefer (display.settings) overrides. -> {cols: [key], common: [[key, value]]}, common: short values every run shares.
  function settingColumns(configs, {max = 6, maxLen = 40, prefer = null, minShare = 0.8} = {}) {
    const flat = (configs || []).map(c => flatten(isObj(c) ? c : {})), n = flat.length, keys = [], seen = new Set();
    for (const f of flat) for (const k of Object.keys(f)) if (!seen.has(k)) { seen.add(k); keys.push(k); }
    const info = new Map(keys.map(k => {
      const lens = flat.filter(f => k in f).map(f => valueText(f[k]).length).sort((a, b) => a - b);
      return [k, {share: lens.length / n, kinds: new Set(flat.map(f => k in f ? valueText(f[k]) : '\u0000missing')).size,
                  long: lens[lens.length >> 1] > maxLen}];
    }));
    const cols = Array.isArray(prefer) && prefer.length ? prefer.filter(k => info.has(k))
      : keys.filter(k => { const x = info.get(k); return x.share >= minShare && !x.long && x.kinds > 1 && !(n >= 4 && x.kinds === n); }).slice(0, max);
    const common = keys.filter(k => { const x = info.get(k); return x.kinds === 1 && x.share === 1 && !cols.includes(k) && valueText(flat[0][k]).length <= maxLen; })
      .map(k => [k, flat[0][k]]);
    return {cols, common};
  }
  // rows sorted by valueOf: numbers by value, text in natural order (filler5 before filler20), missing values last
  // in both directions, ties in their original order. Returns a new array.
  const collator = new Intl.Collator('zh', {numeric: true, sensitivity: 'base'});
  function sortRows(rows, valueOf, desc) {
    const missing = v => v == null || v === '' || (typeof v === 'number' && !isFinite(v));
    return (rows || []).map((r, i) => ({r, i, v: valueOf(r)})).sort((a, b) => {
      const ma = missing(a.v), mb = missing(b.v);
      if (ma || mb) return (ma - mb) || a.i - b.i;
      const c = typeof a.v === 'number' && typeof b.v === 'number' ? a.v - b.v : collator.compare(valueText(a.v), valueText(b.v));
      return (desc ? -c : c) || a.i - b.i;
    }).map(x => x.r);
  }
  // Cross table: rows and columns are the values of rowOf / colOf (a column may be an array of values, e.g.
  // [strategy, model]) in order of first appearance; only items with a number count. A cell averages its items;
  // spot checks (dimOf) stay out of the mean unless the cell has nothing else (then dim: true).
  // -> {rows, cols, cell(r, c) -> {mean, n, items, dim} | null}
  function pivot(items, rowOf, colOf, valueOf, dimOf = () => false) {
    const key = v => JSON.stringify(v ?? null), rows = new Map(), cols = new Map(), cells = new Map();
    for (const it of items || []) {
      const v = valueOf(it);
      if (typeof v !== 'number' || !isFinite(v)) continue;
      const r = rowOf(it), c = colOf(it), kr = key(r), kc = key(c);
      if (!rows.has(kr)) rows.set(kr, r);
      if (!cols.has(kc)) cols.set(kc, c);
      const k = kr + '\u0001' + kc;
      if (!cells.has(k)) cells.set(k, []);
      cells.get(k).push({it, v, dim: !!dimOf(it)});
    }
    const cell = (r, c) => {
      const xs = cells.get(key(r) + '\u0001' + key(c));
      if (!xs) return null;
      const fair = xs.filter(x => !x.dim), use = fair.length ? fair : xs;
      return {mean: use.reduce((s, x) => s + x.v, 0) / use.length, n: use.length, items: xs.map(x => x.it), dim: !fair.length};
    };
    return {rows: [...rows.values()], cols: [...cols.values()], cell};
  }
  // Shading for a column (or a whole cross table) of values. pos: bar length from zero, 0..1 (like bars());
  // good: 0 (worst) .. 1 (best) between the smallest and largest value, only with a direction; best: the best value,
  // only with a direction and when the values differ.
  function scale(values, better) {
    const ok = (values || []).filter(v => typeof v === 'number' && isFinite(v));
    const fin = v => typeof v === 'number' && isFinite(v);
    if (!ok.length) return {pos: () => 0, good: () => null, best: () => false};
    const min = Math.min(...ok), max = Math.max(...ok), lo = Math.min(0, min), hi = Math.max(0, max);
    const dir = better === 'higher' || better === 'lower' ? better : null, span = max - min;
    return {
      pos: v => fin(v) ? (hi - lo ? (v - lo) / (hi - lo) : 1) : 0,
      good: v => fin(v) && dir && span ? (dir === 'higher' ? v - min : max - v) / span : null,
      best: v => fin(v) && !!dir && span > 0 && v === (dir === 'higher' ? max : min)};
  }

  return {APP_NAME, SITE: SITE_, FREE_MB, isFree, freeCount, serverRank, sortServers, esc, span, ago, when, day, tone, pill, livePill, num, short, inline, md, splitFull, firstSentence, chart, plot, plotTable, niceTicks, fitText,
    flatten, groupValues, hasNumber, metricGroups, parseDisplay, arrangeGroups, runsOnGpu, projectUrl, kvTable, bestRun, events, foldEvents, bars, setupIndex, roadmapTree, flowLayout,
    valueText, settingColumns, sortRows, pivot, scale};
})();
