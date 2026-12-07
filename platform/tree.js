'use strict';
// The question tree: the project's question → sub-questions (board/questions/) → claim cards (board/claims/) →
// the attempts and runs a card rests on → samples. Every level shows one line to stop at and a link one level
// down; every page starts with the path back up. Drawn only for projects that have questions; nothing here writes
// (confirming a card is a reply like any other, sent by app.js).

const Q_TONE = {'已回答': 'ok', '待确认': 'todo', '有异议': 'bad', '过期': 'part', '没开始': 'other', '存档': 'other'};
const C_TONE = {'起草': 'other', '待确认': 'todo', '有异议': 'bad', '确认': 'ok', '被取代': 'off'};
const SAMPLE_TONE = {'支持': 'ok', '反例': 'bad', '拿不准': 'todo'};
const qPill = s => `<span class="pill t-${Q_TONE[s] || 'other'}">${esc(s)}</span>`;
const cPill = s => `<span class="pill t-${C_TONE[s] || 'other'}">${esc(s)}</span>`;
const clip = (t, n = 28) => { t = String(t); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
// a line of a record where it cannot be rendered (inside a link, cut short): without the marks of inline code and bold
const plainLine = t => String(t).replace(/`([^`\n]+)`/g, '$1').replace(/\*\*([^*\n]+)\*\*/g, '$1');
const hasTree = d => (d.questions || []).some(q => typeof q.meta.id === 'string');

// per-project lookups for the tree, once per fetched snapshot
function tree(d) {
  if (d._tree) return d._tree;
  const qs = (d.questions || []).filter(q => typeof q.meta.id === 'string');
  const qById = new Map(qs.map(q => [q.meta.id, q]));
  const cards = (d.claims || []).filter(c => typeof c.meta.id === 'string');
  const cById = new Map(cards.map(c => [c.meta.id, c]));
  const parentOf = q => qById.has(q.meta.parent) && q.meta.parent !== q.meta.id ? q.meta.parent : null;
  const kids = id => qs.filter(q => parentOf(q) === id);
  // top level: questions without a parent, then any left unreached (parents written in a circle)
  const reached = new Set(), walk = q => { if (!reached.has(q)) { reached.add(q); kids(q.meta.id).forEach(walk); } };
  const roots = kids(null);
  roots.forEach(walk);
  for (const q of qs) if (!reached.has(q)) { roots.push(q); walk(q); }
  const pathOf = q => { const out = []; for (let x = q; x && !out.includes(x); x = roots.includes(x) ? null : qById.get(parentOf(x))) out.unshift(x); return out; };
  const qsOf = a => listOf(a.meta.questions).map(String).filter(id => qById.has(id));
  const state = id => (d.question_states || {})[id] || {status: '没开始', claim: null, claims: [], children: {}};
  const cstate = id => (d.claim_states || {})[id] || '起草';
  const line = c => String(((c.sections || {})['一句话结论'] || '')).split('\n').map(x => x.trim().replace(/^[-*]\s*/, '')).find(Boolean) || '';
  const runsOf = c => listOf(c.meta.evidence).map(id => ctx(d).runById.get(String(id)) || {missing: String(id)});
  const attemptsOfCard = c => [...new Set(runsOf(c).filter(r => !r.missing).map(r => ctx(d).attemptOf(r)).filter(Boolean))];
  return d._tree = {qs, qById, cards, cById, kids, roots, pathOf, qsOf, state, cstate, line, runsOf, attemptsOfCard,
    attemptsOf: id => d.attempts.filter(a => qsOf(a).includes(id)),
    cardsOf: id => cards.filter(c => c.meta.question === id),
    loose: d.attempts.filter(a => Object.keys(a.meta).length && !qsOf(a).length),
    review: id => (d.claim_reviews || {})[id] || {pass: false, items: []}};
}

// "项目 › 子问题 › 结论 › 尝试 › 运行": the way back up. at: {q, c, a, run}; the last part is where you are.
function treeCrumbs(d, at) {
  const T = tree(d), n = d.name, out = [`<a href="${plink(n, 'home')}">${esc((d.project || {}).title || n)}</a>`];
  const via = {q: at.q ? at.q.meta.id : null, c: at.c ? at.c.meta.id : null};
  for (const q of at.q ? T.pathOf(at.q) : []) out.push(`<a href="${plink(n, 'tree', 'q:' + q.meta.id)}">${esc(q.meta.title || q.meta.id)}</a>`);
  if (at.c) out.push(`<a href="${plink(n, 'tree', 'c:' + at.c.meta.id)}">结论：${esc(clip(plainLine(T.line(at.c) || at.c.meta.id)))}</a>`);
  if (at.a) out.push(`<a href="${plink(n, 'flow', 'a:' + attKey(at.a), via)}">${esc(attName(at.a))}</a>`);
  if (at.run) out.push(`<a href="${plink(n, 'runs', runKey(at.run), via)}">运行 ${esc(runKey(at.run))}</a>`);
  return `<div class="crumbs qpath">${out.join(' <span class="small">›</span> ')}</div>`;
}
// The path for an attempt's or a run's page: through the question and card the visitor came by (?q=, ?c= in the
// address), else through the first question the attempt answers. '' when the project has no tree or nothing leads here.
function treePathFor(d, {attempt = null, run = null}) {
  if (!hasTree(d)) return '';
  const T = tree(d), via = route().query || {};
  const a = attempt || (run && ctx(d).attemptOf(run));
  const c = T.cById.get(via.c) || null;
  const mine = a ? T.qsOf(a) : [];
  const q = T.qById.get(via.q) || (c && T.qById.get(c.meta.question)) || T.qById.get(mine[0]) || null;
  if (!q && !c) return '';
  const others = mine.filter(id => !q || id !== q.meta.id).map(id => T.qById.get(id));
  return treeCrumbs(d, {q, c, a, run}) + (others.length ? `<div class="small qalso">也在回答：${others.map(x =>
    `<a href="${plink(d.name, 'tree', 'q:' + x.meta.id)}">${esc(x.meta.title || x.meta.id)}</a>`).join('、')}</div>` : '');
}

// a chart of a card or an attempt (chart_data from the scan) with what the page knows: names, and where a mark leads.
// A mark with one run goes to that run; with several, to the runs table filtered to them.
function chartOpts(d, ch, via = {}) {
  const c = ctx(d), GROUP = '@group', axis = k => k === GROUP ? '测试集' : k;   // "@group": the test set a number comes from, where a setting usually goes
  const groups = (ch.groups && ch.groups.length ? ch.groups : [ch.group]).filter(Boolean);
  return {name: {x: axis(ch.x), y: ch.y ? c.metricName(ch.y) : '', color: axis(ch.color), facet: axis(ch.facet), group: groups.map(g => c.groupName(g)).join('、'),
      xm: ch.x_metric ? c.metricName(ch.x_metric) : null, better: BETTER[ch.better] || ''},
    label: (k, v) => k === GROUP ? c.groupName(v) : v,
    runHref: id => c.runById.get(id) ? plink(d.name, 'runs', id, via) : null,
    href: cell => cell.runs.length === 1 ? plink(d.name, 'runs', cell.runs[0], via)
      : plink(d.name, 'runs', null, {where: whereText([[ch.x, cell.x], [ch.color, cell.color], [ch.facet, cell.facet]].filter(([k, v]) => k && k !== GROUP && v != null && v !== '（没写）')), g: cell.group || ch.group, ...via})};
}
const chartBlock = (d, ch, via) => B.plot(ch, chartOpts(d, ch, via));
const chartTable = (d, ch, via) => B.plotTable(ch, chartOpts(d, ch, via));
// the charts of an attempt: the ones its record describes, else the automatic ones; the numbers fold under each
function attemptCharts(d, a) {
  const chs = (a.charts || []).filter(ch => (ch.cells || []).length || (ch.series || []).length || !ch.auto);
  if (!chs.length) return '';
  const via = {q: (route().query || {}).q || null, c: (route().query || {}).c || null};
  return `<div class="sec"><h3>总体图 <span class="faint">${chs[0].auto ? '按运行记录自动画的' : '按这次实验的图表说明画的'} · 点图上的柱或点看对应的运行</span></h3>
    ${chs.map((ch, i) => chartBlock(d, ch, via) + ((ch.cells || []).length ? `<details class="pnums" id="pnums-${esc(attKey(a))}-${i}"><summary>这张图的数</summary>${chartTable(d, ch, via)}</details>` : '')).join('')}</div>`;
}

const reviewPill = rv => rv.pass ? '<span class="pill t-ok">检查通过</span>'
  : `<span class="pill t-bad" title="${esc(rv.items.filter(i => !i.ok).map(i => i.label).join('；'))}">检查没过 ${rv.items.filter(i => !i.ok).length} 项</span>`;
// what the user answered a card with: a confirmation given although the review had not passed reads 照样确认
const cardAnswer = a => a && a.override ? Object.assign({}, a, {answer: '照样确认'}) : a || null;
// the reply box of a card: 确认 only when its review passed, else 照样确认 (needs the user's own words)
function cardReply(project, id, pass, answer, now) {
  return replyBox(project, 'c:' + id, [pass ? '确认' : '照样确认', '有意见'], null, cardAnswer(answer), now, null,
    {placeholder: pass ? '补充说明（选「有意见」时写下哪里不同意）' : '检查没过：要照样确认，写下你的原话（为什么）；有意见也写在这里'});
}
// the user's reply to a card if it still applies (claims.py live_answer): an objection stops counting once the card is revised
const liveAnswer = (d, c) => { const a = (d.answers || {})['c:' + c.meta.id] || null;
  return a && a.answer === '有意见' && a.digest && c.digest && a.digest !== c.digest ? null : a; };
// a card waiting for the user, as one item of a list of things to answer. x: {id, line, pass, failed: [labels], answer}
function claimItem(p, x, now) {
  return `<li><div><span class="pill t-todo">确认结论</span> <span class="ttext">结论「${esc(x.line || x.id)}」</span>
      <a class="more" href="${plink(p.name, 'tree', 'c:' + x.id)}">看结论卡（图、数据、样本）→</a></div>
    ${x.pass ? '' : `<div class="ctx">检查没过：${esc((x.failed || []).join('；'))}</div>`}
    ${cardReply(p.name, x.id, x.pass, x.answer, now)}</li>`;
}
const pendingCards = d => tree(d).cards.filter(c => c.meta.status === '待确认').map(c => ({id: c.meta.id, line: tree(d).line(c),
  pass: tree(d).review(c.meta.id).pass, failed: tree(d).review(c.meta.id).items.filter(i => !i.ok).map(i => i.label), answer: liveAnswer(d, c)}));

// one question as a row: its state, the question, then the line to stop at (the current card's conclusion)
function questionRow(d, q, depth) {
  const T = tree(d), n = d.name, st = T.state(q.meta.id), card = T.cById.get(st.claim);
  const nAtt = T.attemptsOf(q.meta.id).length, kidsN = Object.entries(st.children || {}).map(([s, k]) => `${esc(s)} ${k}`).join(' · ');
  return `<div class="xrow qrow" style="margin-left:${depth * 22}px" data-q="${esc(q.meta.id)}">
    <div class="m1">${qPill(st.status)} <a href="${plink(n, 'tree', 'q:' + q.meta.id)}"><b>${esc(q.meta.title || q.meta.id)}</b></a>
      <span class="small">${nAtt ? `实验 ${nAtt}` : '还没有实验'}${kidsN ? ` · 子问题：${kidsN}` : ''}</span></div>
    ${card ? `<div class="m2"><span class="k">${T.cstate(card.meta.id) === '确认' ? '结论' : '结论（' + esc(T.cstate(card.meta.id)) + '）'}</span>${B.inline(T.line(card) || card.meta.id)}
      <a class="small" href="${plink(n, 'tree', 'c:' + card.meta.id)}">看结论卡 →</a></div>` : ''}</div>` +
    T.kids(q.meta.id).filter(k => k !== q && !T.roots.includes(k)).map(k => questionRow(d, k, depth + 1)).join('');
}
function looseAttempts(d) {
  const T = tree(d);
  return T.loose.length ? `<details class="mpart" id="qtree-loose"><summary><span class="ptitle">还没挂到问题上的实验</span> <span class="small">${T.loose.length} 个 · 在实验的字段区写 questions: [子问题 id]</span></summary>
    ${T.loose.map(a => `<div class="xrow"><div class="m1">${B.pill(a.meta.status)} <a href="${plink(d.name, 'flow', 'a:' + attKey(a))}">${esc(attName(a))}</a></div></div>`).join('')}</details>` : '';
}
// the tree itself: the project's question on top, a row per sub-question
function treeCard(d) {
  const T = tree(d), p = d.project || {};
  const count = {};
  for (const q of T.qs) count[T.state(q.meta.id).status] = (count[T.state(q.meta.id).status] || 0) + 1;
  return `<div class="card map qtree"><h2>问题树 <span class="meta">${Object.keys(Q_TONE).filter(s => count[s]).map(s => `${s} ${count[s]}`).join(' · ')} · 每一行读到结论就可以停，点开往下看依据</span></h2><div class="pad">
    ${p.question ? `<div class="mq"><span class="k">研究问题</span>${esc(p.question)}</div>` : ''}
    ${T.roots.filter(q => !isArch(d, q)).map(q => questionRow(d, q, 0)).join('')}${looseAttempts(d)}${archivedQuestions(d)}</div></div>`;
}
// the questions of versions the user set aside: folded at the end, one block per version
function archivedQuestions(d) {
  const T = tree(d), roots = T.roots.filter(q => isArch(d, q));
  return [...new Set(roots.map(q => q.version))].map(v => { const mine = roots.filter(q => q.version === v);
    return `<details class="mpart" id="qtree-arch-${esc(v)}"><summary><span class="ptitle">${esc(archLabel(v))}</span>
      <span class="small">${mine.length} 个问题 · 这个版本已存档：结论留着，过期了也不用再核对</span></summary>${mine.map(q => questionRow(d, q, 0)).join('')}</details>`; }).join('');
}
// a confirmed card whose evidence is out of date: something to act on, unless its version is set aside
const stalePill = (d, c) => isArch(d, c) ? `<span class="pill t-other">过期（${esc(archLabel(c.version))}）</span>` : '<span class="pill t-part">过期，待复核</span>';

// an attempt as a row: its 所以 when it has one, else what it set out to answer (labelled as what it is)
// why a card's evidence is out of date, one line per reason; a newer run shows old numbers next to new ones
function staleList(d, c, via = {}) {
  const c0 = ctx(d), run = id => c0.runById.get(id) ? `<a href="${plink(d.name, 'runs', id, via)}">${esc(id)}</a>` : esc(id);
  return `<ul class="rv stale">${(c.stale || []).map(s => s.why === '新运行'
    ? `<li>运行 ${run(s.run)} 和依据里的 ${run(s.of)} 配置相同，而且更新。${(s.numbers || []).map(x =>
        `<div class="small">${esc(c0.groupName(x.group))} · ${esc(c0.metricName(x.metric))}：依据里是 <b>${B.num(x.old)}</b>，新的是 <b>${B.num(x.new)}</b></div>`).join('')}</li>`
    : s.why === '数据版本' ? `<li>数据集「${esc(c0.groupName(s.dataset))}」变了：依据的运行 ${run(s.run)} 用的版本，和最新的运行 ${run(s.latest)} 不同。</li>`
    : `<li>算指标的代码变了：依据的运行 ${run(s.run)} 用的版本，和最新的运行 ${run(s.latest)} 不同。</li>`).join('')}</ul>`;
}
// 上次看过之后: what is new since the user last pressed 这些我看过了 (kept in marks.jsonl, so it is the same in every browser)
function changesCard(d) {
  const T = tree(d), ch = d.changes || {cards_new: [], cards_stale: [], runs_done: []}, n = d.name, c0 = ctx(d);
  const card = id => { const c = T.cById.get(id); return c ? `<a href="${plink(n, 'tree', 'c:' + id)}">${esc(plainLine(T.line(c) || id))}</a> ${cPill(T.cstate(id))}` : esc(id); };
  const nRuns = (ch.runs_done || []).reduce((s, [, k]) => s + k, 0);
  const parts = [
    (ch.cards_stale || []).length ? `<div class="chg"><span class="k">过期，待复核</span><ul class="hl">${ch.cards_stale.map(id => `<li>${card(id)}</li>`).join('')}</ul></div>` : '',
    (ch.cards_new || []).length ? `<div class="chg"><span class="k">新的结论</span><ul class="hl">${ch.cards_new.map(id => `<li>${card(id)}</li>`).join('')}</ul></div>` : '',
    nRuns ? `<div class="chg"><span class="k">新完成的运行 ${nRuns}</span><ul class="hl">${ch.runs_done.slice(0, 8).map(([a, k]) => { const att = c0.attById.get(a);
      return `<li>${att ? `<a href="${plink(n, 'runs', null, {att: a})}">${esc(attName(att))}</a>` : '没有关联实验'} <span class="small">${k} 次</span></li>`; }).join('')}</ul></div>` : ''].filter(Boolean);
  const when = ch.since ? `你 ${isoAgo(ch.since, d.now)}点过「看过了」` : '还没点过「看过了」，下面是到现在为止的全部';
  return `<div class="card" id="home-changes"><h2>上次看过之后 <span class="meta">${when}</span></h2><div class="pad">
    ${parts.join('') || '<div class="small faint">没有新的结论、过期的结论或新完成的运行。</div>'}
    ${parts.length ? `<div class="marks"><button class="mk" data-seen="home">这些我看过了</button></div>` : ''}</div></div>`;
}

const attRow = (d, a, via) => { const op = a.onepager || {}, k = (op['所以'] || {}).text ? '所以' : (op['想回答'] || {}).text ? '想回答' : null;
  return `<div class="xrow"><div class="m1">${B.pill(a.meta.status)} <a href="${plink(d.name, 'flow', 'a:' + attKey(a), via)}"><b>${esc(attName(a))}</b></a></div>
    ${k ? `<div class="m2"><span class="k">${k}</span>${B.inline(op[k].text)}</div>` : ''}</div>`; };
const cardRow = (d, c) => { const T = tree(d), rv = T.review(c.meta.id), st = T.cstate(c.meta.id);
  return `<div class="xrow"><div class="m1">${cPill(st)} <a href="${plink(d.name, 'tree', 'c:' + c.meta.id)}"><b>${esc(plainLine(T.line(c) || c.meta.id))}</b></a>
    ${st === '确认' && (c.stale || []).length ? stalePill(d, c) : st === '被取代' || st === '确认' ? '' : reviewPill(rv)}<span class="small">依据 ${listOf(c.meta.evidence).length} 次运行 · 样本 ${(c.samples || []).length} 条</span></div></div>`; };

function questionDetail(d, q) {
  const T = tree(d), st = T.state(q.meta.id), card = T.cById.get(st.claim), cards = T.cardsOf(q.meta.id), kids = T.kids(q.meta.id).filter(k => k !== q && !T.roots.includes(k));
  const atts = T.attemptsOf(q.meta.id), body = (q.body || '').trim();
  return `<div class="detail">${treeCrumbs(d, {q: T.pathOf(q).slice(-2, -1)[0]})}
    <h2>${esc(q.meta.title || q.meta.id)} ${qPill(st.status)}${archTag(d, q)}</h2>
    <div class="dmeta"><span>子问题</span><span>${esc(q.file)}</span></div>
    <div class="oneline s-${Q_TONE[st.status] || 'other'}">${card ? `${B.inline(T.line(card) || card.meta.id)} <a class="small" href="${plink(d.name, 'tree', 'c:' + card.meta.id)}">看结论卡 →</a>` : '还没有结论。'}</div>
    ${body ? `<div class="sec first"><div class="md">${refs(B.md(body), d)}</div></div>` : ''}
    <div class="sec"><h3>结论卡 <span class="faint">${cards.length}</span></h3>${cards.map(c => cardRow(d, c)).join('') || '<div class="none">还没有结论卡（board/claims/，question 写这个子问题的 id）。</div>'}</div>
    ${kids.length ? `<div class="sec"><h3>子问题 <span class="faint">${kids.length}</span></h3>${kids.map(k => questionRow(d, k, 0)).join('')}</div>` : ''}
    <div class="sec"><h3>回答它的实验 <span class="faint">${atts.length}</span></h3>${atts.map(a => attRow(d, a, {q: q.meta.id})).join('') || '<div class="none">还没有实验挂在这个子问题上（实验的字段区写 questions: [子问题 id]）。</div>'}</div></div>`;
}

// the numbers a card cites, read from the run records: one row per {{run:…}} in its text
function citedNumbers(d, c) {
  const c0 = ctx(d), seen = new Set(), rows = [];
  for (const m of String(c.body || '').matchAll(/\{\{run:([^}\s]+)\}\}/g)) {
    if (seen.has(m[1])) continue;
    seen.add(m[1]);
    const x = refValue(d, m[1]);
    rows.push(`<tr><td>${x.r ? `<a href="${plink(d.name, 'runs', x.id, {c: c.meta.id})}">${esc(c0.label(x.r))}</a>` : esc(x.id) + ' <span class="small">找不到</span>'}</td>
      <td>${esc(x.group ? c0.groupName(x.group) : '')}</td><td>${esc(c0.metricName(x.metric))}</td><td class="num">${typeof x.v === 'number' ? B.num(x.v) : '?'}</td></tr>`);
  }
  return rows.length ? `<div class="scroll"><table class="mt"><tr><th>运行</th><th>测试集</th><th>指标</th><th>值</th></tr>${rows.join('')}</table></div>` : '<div class="none">正文里没有引用运行记录里的数（{{run:运行/测试集/指标}}）。</div>';
}
const SAMPLE_CHECK = {'一致': ['和运行里的原文一致', 'ok'], '不一致': ['和运行里的原文不一致', 'bad'], '运行里没留这条': ['运行里没留这条，核对不了', 'todo'],
  '没有这次运行': ['没有这次运行', 'bad'], '没写清楚': ['没写清楚（要有 run、id、role 和原样的 record）', 'bad']};
function sampleBlock(d, c, s) {
  const [text, tone] = SAMPLE_CHECK[s.check] || SAMPLE_CHECK['没写清楚'], r = ctx(d).runById.get(String(s.run));
  return `<div class="csample"><div class="m1"><span class="pill t-${SAMPLE_TONE[s.role] || 'other'}">${esc(s.role || '没写 role')}</span>
      <span>${esc(s.why || '')}</span></div>
    <div class="small">${r ? `<a href="${plink(d.name, 'runs', runKey(r), {c: c.meta.id, sid: s.id})}" title="到这次运行里看这条样本">运行 ${esc(runKey(r))}</a>` : '运行 ' + esc(String(s.run))} · 样本 ${esc(String(s.id))} · <span class="chk s-${tone}">${text}</span></div>
    <pre class="sample">${esc(JSON.stringify(s.record, null, 1))}</pre></div>`;
}
// The samples a run kept, a page at a time, read from the server when the run's page is open. Fields with a few
// different values (gold, decision…) become filters; ?sid=<sample id> in the address starts at one sample (the way
// in from a claim card). State: ui.sb[project|run] = {where: [[field, text]], offset}.
const SB_PAGE = 20;
function sampleState(d, x) {
  const key = d.name + '|' + runKey(x), sid = (route().query || {}).sid;
  ui.sb = ui.sb || {};
  if (!ui.sb[key] || ui.sb[key].sid !== (sid || null)) ui.sb[key] = {where: sid ? [['id', sid]] : [], offset: 0, sid: sid || null};
  return ui.sb[key];
}
function ensureSamples(d, x, st) {
  S.samples = S.samples || {}; S.samplesLoading = S.samplesLoading || {};
  const key = [d.name, runKey(x), x.mtime, whereText(st.where), st.offset].join('|');
  if (S.samples[key] || S.samplesLoading[key]) return S.samples[key] || null;
  S.samplesLoading[key] = true;
  getJSON(`/api/samples/${encodeURIComponent(d.name)}/${encodeURIComponent(runKey(x))}?` + new URLSearchParams({offset: st.offset, limit: SB_PAGE, where: whereText(st.where)}))
    .then(data => { S.samples[key] = data; }).catch(() => { S.samples[key] = {failed: true}; })
    .finally(() => { delete S.samplesLoading[key]; const r = route(); if (r.page === 'project' && r.name === d.name && !busy()) render(); });
  return null;
}
const sampleTable = rows => { const cols = [...new Set(rows.flatMap(o => Object.keys(B.flatten(o))))].slice(0, 8);
  return `<div class="scroll"><table class="mt sbt"><tr>${cols.map(k => `<th>${esc(k)}</th>`).join('')}</tr>` + rows.map(o => { const f = B.flatten(o);
    return `<tr>${cols.map(k => `<td>${esc(f[k] == null ? '' : typeof f[k] === 'object' ? JSON.stringify(f[k]) : f[k])}</td>`).join('')}</tr>`; }).join('') + '</table></div>'; };
function sampleBrowser(d, x) {
  const head = x.samples_head || [];
  if (!head.length) return '';
  const st = sampleState(d, x), data = ensureSamples(d, x, st), key = d.name + '|' + runKey(x);
  if (!data || data.failed) return `<div class="sec"><h3>样本输出 <span class="faint">${data ? '读取失败，下面是前 ' + head.length + ' 行' : '正在读取…'}</span></h3>${sampleTable(head)}</div>`;
  const on = (k, v) => st.where.some(([a, b]) => a === k && b === v);
  const facets = Object.entries(data.facets || {}).map(([k, vals]) => `<div class="chips sbf"><span class="small">${esc(k)}</span>${vals.map(([v, n]) =>
    `<a href="#" class="chip${on(k, v) ? ' on' : ''}" data-sb="${esc(key)}" data-sbk="${esc(k)}" data-sbv="${esc(v)}">${esc(v)} <span class="small">${n}</span></a>`).join('')}</div>`).join('');
  const from = data.matched ? data.offset + 1 : 0, to = data.offset + data.rows.length;
  const extra = st.where.filter(([k, v]) => !((data.facets || {})[k] || []).some(([t]) => t === v));   // a filter that is not a chip (one sample by its id)
  return `<div class="sec" id="samples"><h3>样本输出 <span class="faint">这次运行留下 ${data.total} 条${st.where.length ? `，符合条件的 ${data.matched} 条` : ''}，显示第 ${from}–${to} 条</span></h3>
    ${extra.length ? `<div class="chips sbf"><span class="small">只看</span>${extra.map(([k, v]) => `<a href="#" class="chip on" data-sb="${esc(key)}" data-sbk="${esc(k)}" data-sbv="${esc(v)}">${esc(k)} = ${esc(v)} ✕</a>`).join('')}</div>` : ''}
    ${facets}${data.rows.length ? sampleTable(data.rows) : '<div class="none">没有符合条件的样本。</div>'}
    <div class="sbnav small">${data.offset > 0 ? `<a href="#" data-sb="${esc(key)}" data-sbo="${Math.max(0, data.offset - SB_PAGE)}">← 上一页</a>` : ''}
      ${to < data.matched ? `<a href="#" data-sb="${esc(key)}" data-sbo="${to}">下一页 →</a>` : ''}</div></div>`;
}

// what sits next to a card: the method steps its attempts test, decisions and papers about those steps and attempts
function cardRelated(d, atts) {
  const M = methodIndex(d), steps = [...new Set(atts.flatMap(a => M.stepsOfAttempt(a)))];
  const keys = new Set([...atts.flatMap(a => ['a:' + attKey(a), ...(a.meta.track ? ['t:' + a.meta.track] : [])]), ...steps.map(x => 'm:' + x.meta.id)]);
  const decs = work(d).decisions.filter(r => keys.has(r.meta.about)), papers = sortPapers(paperItems(d).filter(p => keys.has(p.about)));
  if (!steps.length && !decs.length && !papers.length) return '';
  return `<div class="sec"><h3>相关</h3>
    ${steps.length ? `<div class="chips mstepsof"><span class="small">方法里的步骤：</span>${steps.map(x => stepLink(d, x)).join('')}</div>` : ''}
    ${decs.length ? `<ul class="doclist">${decs.map(r => `<li>${decPill(r.state)} <a href="${plink(d.name, 'decisions', r.meta.id)}">${esc(r.meta.title || r.meta.id)}</a></li>`).join('')}</ul>` : ''}
    ${papers.length ? `<ul class="papers">${papers.map(p => paperRow(d, p)).join('')}</ul>` : ''}</div>`;
}

// reviews others wrote for a card (claims/<id>.review.jsonl): shown as they are; the program's own checks are above
const reviewsOf = c => (c.reviews || []).length ? `<div class="sec"><h3>复核记录 <span class="faint">${c.reviews.length} 条 · 别的会话写的，程序不据此做决定</span></h3>${c.reviews.map(r =>
  `<div class="xrow"><div class="m1"><span class="pill t-${r.pass ? 'ok' : 'bad'}">${r.pass ? '通过' : '没通过'}</span> <span>${esc(r.by)}</span><span class="small">${r.at ? esc(B.when(r.at)) : ''}</span></div>
    ${r.note ? `<div class="m2">${esc(r.note)}</div>` : ''}${r.items.length ? `<ul class="rv">${r.items.map(i => `<li class="${i.ok ? 'ok' : 'bad'}"><span class="sym">${i.ok ? '✔' : '✗'}</span> ${esc(i.label)}${i.note ? `<div class="small">${esc(i.note)}</div>` : ''}</li>`).join('')}</ul>` : ''}</div>`).join('')}</div>` : '';
const noCharts = t => String(t || '').replace(/^```chart[ \t]*\n[\s\S]*?^```[ \t]*$/gm, '').trim();   // a section's text without its chart descriptions
function claimDetail(d, c) {
  const T = tree(d), n = d.name, id = c.meta.id, st = T.cstate(id), rv = T.review(id), sec = c.sections || {};
  const q = T.qById.get(c.meta.question) || null, answer = liveAnswer(d, c), via = {q: q ? q.meta.id : null, c: id};
  const past = !answer && (d.answers || {})['c:' + id] || null;   // an objection to the text before it was revised
  const mdr = t => refs(B.md(t), d);   // only the card's own text: a sample's record is shown as it is
  const box = (title, key) => (sec[key] || '').trim() ? `<div class="sec"><h3>${title}</h3><div class="md">${mdr(sec[key])}</div></div>` : `<div class="sec"><h3>${title}</h3><div class="none">没写</div></div>`;
  const by = T.cards.filter(x => T.cstate(x.meta.id) === '确认' && listOf(x.meta.replaces).includes(id));
  const olds = listOf(c.meta.replaces).map(x => T.cById.get(String(x))).filter(Boolean);
  const said = answer ? `<div class="ans small">你 ${isoAgo(answer.at, d.now)}回复：<b>${esc(cardAnswer(answer).answer || '')}</b>${answer.text ? '　' + esc(answer.text) : ''}` +
    `${answer.override ? `（当时没过的检查：${esc(rv.items.filter(i => listOf(answer.failed).includes(i.key)).map(i => i.label).join('；') || listOf(answer.failed).join('、'))}）` : ''}</div>` : '';
  const confirm = c.meta.status === '待确认' ? `<div class="sec"><h3>等你确认 <span class="faint">${rv.pass ? '检查通过' : '检查没过：只能「照样确认」，并写下原话'}</span></h3>${past ? `<div class="ctx">你 ${isoAgo(past.at, d.now)}对改之前的版本提过意见：${esc(past.text || '')}。卡已经改过，请重新看。</div>` : ''}${cardReply(n, id, rv.pass, answer, d.now)}</div>`
    : said ? `<div class="sec">${said}</div>` : '';
  const checks = `<div class="sec"><h3>检查 <span class="faint">程序每次读取时现查，不存档</span></h3><ul class="rv">${rv.items.map(i =>
    `<li class="${i.ok ? 'ok' : 'bad'}"><span class="sym">${i.ok ? '✔' : '✗'}</span> ${esc(i.label)}${i.ok ? '' : `<div class="small">${esc(i.note)}</div>`}</li>`).join('')}</ul>
    ${(c.cannot_tell || []).map(t => `<div class="small">查不了的：${esc(t)}</div>`).join('')}</div>`;
  const outdated = (c.stale || []).length ? `<div class="sec staleb"><h3>${isArch(d, c) ? `过期（${esc(archLabel(c.version))}）` : st === '确认' ? '过期，待复核' : '依据过期了'} <span class="faint">${isArch(d, c) ? '这个版本已存档：下面的变化留作记录，不用新写一张卡取代它' : '程序不改这张卡；核对后由会话新写一张取代它'}</span></h3>${staleList(d, c, via)}</div>` : '';
  const runs = T.runsOf(c), atts = T.attemptsOfCard(c);
  const evidence = `<div class="sec"><h3>依据 <span class="faint">${atts.length} 个实验 · ${runs.length} 次运行</span></h3>
    ${atts.map(a => attRow(d, a, via) + `<div class="evruns small">${runs.filter(r => !r.missing && ctx(d).attemptOf(r) === a).map(r =>
      `<a href="${plink(n, 'runs', runKey(r), via)}">${esc(ctx(d).label(r))}</a>`).join(' · ')}</div>`).join('')}
    ${runs.filter(r => r.missing || !ctx(d).attemptOf(r)).map(r => r.missing ? `<div class="small">运行 ${esc(r.missing)}：找不到</div>`
      : `<div class="small"><a href="${plink(n, 'runs', runKey(r), via)}">运行 ${esc(runKey(r))}</a>（没有关联实验）</div>`).join('')}
    ${runs.length ? '' : '<div class="none">evidence 是空的。</div>'}</div>`;
  const samples = `<div class="sec"><h3>样本原文 <span class="faint">${(c.samples || []).length} 条 · 从运行记录原样抄来，程序逐条核对</span></h3>
    ${(c.samples || []).map(s => sampleBlock(d, c, s)).join('') || '<div class="none">还没有样本（claims/&lt;id&gt;.samples.jsonl：支持、反例、拿不准各至少一条）。</div>'}</div>`;
  return `<div class="detail">${treeCrumbs(d, {q})}
    <h2>${B.inline(T.line(c) || id)} ${cPill(st)} ${st === '确认' && (c.stale || []).length ? stalePill(d, c) : st === '被取代' ? '' : reviewPill(rv)}</h2>
    <div class="dmeta"><span>结论卡</span><span>${esc(c.file)}</span>${by.length ? `<span>已被 ${by.map(x => `<a href="${plink(n, 'tree', 'c:' + x.meta.id)}">${esc(plainLine(T.line(x) || x.meta.id))}</a>`).join('、')} 取代</span>` : ''}
      ${olds.length ? `<span>取代了 ${olds.map(x => `<a href="${plink(n, 'tree', 'c:' + x.meta.id)}">${esc(plainLine(T.line(x) || x.meta.id))}</a>`).join('、')}</span>` : ''}</div>
    ${outdated}${confirm}${box('依据的比较', '依据的比较')}${box('差多大、有多不确定、和预期对比', '差多大')}
    <div class="sec"><h3>总体图 <span class="faint">从依据的运行实时画 · 点图上的柱或点看对应的运行</span></h3>
      ${(c.charts || []).map(ch => chartBlock(d, ch, via)).join('') || '<div class="none">还没有图表说明。</div>'}
      ${noCharts(sec['总体图']) ? `<div class="md">${mdr(noCharts(sec['总体图']))}</div>` : ''}</div>
    <div class="sec"><h3>具体数据 <span class="faint">和图是同一份数，来自运行记录，不是手抄的</span></h3>
      ${(c.charts || []).map(ch => chartTable(d, ch, via)).join('')}
      <div class="small">正文引用的数：</div>${citedNumbers(d, c)}</div>
    ${samples}${box('别的解释', '别的解释')}${box('局限', '局限')}${evidence}${checks}${reviewsOf(c)}${cardRelated(d, atts)}</div>`;
}

function tabTree(d, r) {
  if (!hasTree(d)) return `<div class="card"><div class="empty">这个项目还没有问题树。把研究问题拆成几个子问题写进 board/questions/&lt;id&gt;.md，实验用 questions 字段挂上去，结论写成 board/claims/ 里的结论卡，这里就会画出来。</div></div>`;
  const T = tree(d), sel = r.item;
  let page;
  if (sel == null) page = treeCard(d);
  else if (sel.startsWith('q:') && T.qById.get(sel.slice(2))) page = questionDetail(d, T.qById.get(sel.slice(2)));
  else if (sel.startsWith('c:') && T.cById.get(sel.slice(2))) page = claimDetail(d, T.cById.get(sel.slice(2)));
  else page = `<div class="detail empty">找不到「${esc(sel)}」，可能已经改名或删除。<a href="${plink(d.name, 'tree')}">回到问题树</a></div>`;
  return page;
}
