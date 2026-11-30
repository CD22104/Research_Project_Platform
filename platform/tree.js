'use strict';
// The question tree: the project's question → sub-questions (board/questions/) → claim cards (board/claims/) →
// the attempts and runs a card rests on → samples. Every level shows one line to stop at and a link one level
// down; every page starts with the path back up. Drawn only for projects that have questions; nothing here writes
// (confirming a card is a reply like any other, sent by app.js).

const Q_TONE = {'已回答': 'ok', '待确认': 'todo', '有异议': 'bad', '过期': 'part', '没开始': 'other'};
const C_TONE = {'起草': 'other', '待确认': 'todo', '有异议': 'bad', '确认': 'ok', '被取代': 'off'};
const SAMPLE_TONE = {'支持': 'ok', '反例': 'bad', '拿不准': 'todo'};
const qPill = s => `<span class="pill t-${Q_TONE[s] || 'other'}">${esc(s)}</span>`;
const cPill = s => `<span class="pill t-${C_TONE[s] || 'other'}">${esc(s)}</span>`;
const clip = (t, n = 28) => { t = String(t); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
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
  if (at.c) out.push(`<a href="${plink(n, 'tree', 'c:' + at.c.meta.id)}">结论：${esc(clip(T.line(at.c) || at.c.meta.id))}</a>`);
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
    ${T.roots.map(q => questionRow(d, q, 0)).join('')}${looseAttempts(d)}</div></div>`;
}

// an attempt as a row: its 所以 when it has one, else what it set out to answer (labelled as what it is)
const attRow = (d, a, via) => { const op = a.onepager || {}, k = (op['所以'] || {}).text ? '所以' : (op['想回答'] || {}).text ? '想回答' : null;
  return `<div class="xrow"><div class="m1">${B.pill(a.meta.status)} <a href="${plink(d.name, 'flow', 'a:' + attKey(a), via)}"><b>${esc(attName(a))}</b></a></div>
    ${k ? `<div class="m2"><span class="k">${k}</span>${B.inline(op[k].text)}</div>` : ''}</div>`; };
const cardRow = (d, c) => { const T = tree(d), rv = T.review(c.meta.id), st = T.cstate(c.meta.id);
  return `<div class="xrow"><div class="m1">${cPill(st)} <a href="${plink(d.name, 'tree', 'c:' + c.meta.id)}"><b>${esc(T.line(c) || c.meta.id)}</b></a>
    ${st === '被取代' || st === '确认' ? '' : reviewPill(rv)}<span class="small">依据 ${listOf(c.meta.evidence).length} 次运行 · 样本 ${(c.samples || []).length} 条</span></div></div>`; };

function questionDetail(d, q) {
  const T = tree(d), st = T.state(q.meta.id), card = T.cById.get(st.claim), cards = T.cardsOf(q.meta.id), kids = T.kids(q.meta.id).filter(k => k !== q && !T.roots.includes(k));
  const atts = T.attemptsOf(q.meta.id), body = (q.body || '').trim();
  return `<div class="detail">${treeCrumbs(d, {q: T.pathOf(q).slice(-2, -1)[0]})}
    <h2>${esc(q.meta.title || q.meta.id)} ${qPill(st.status)}</h2>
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
    <div class="small">${r ? `<a href="${plink(d.name, 'runs', runKey(r), {c: c.meta.id})}">运行 ${esc(runKey(r))}</a>` : '运行 ' + esc(String(s.run))} · 样本 ${esc(String(s.id))} · <span class="chk s-${tone}">${text}</span></div>
    <pre class="sample">${esc(JSON.stringify(s.record, null, 1))}</pre></div>`;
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
    `<li class="${i.ok ? 'ok' : 'bad'}"><span class="sym">${i.ok ? '✔' : '✗'}</span> ${esc(i.label)}${i.ok ? '' : `<div class="small">${esc(i.note)}</div>`}</li>`).join('')}</ul></div>`;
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
    <h2>${esc(T.line(c) || id)} ${cPill(st)} ${st === '被取代' ? '' : reviewPill(rv)}</h2>
    <div class="dmeta"><span>结论卡</span><span>${esc(c.file)}</span>${by.length ? `<span>已被 ${by.map(x => `<a href="${plink(n, 'tree', 'c:' + x.meta.id)}">${esc(T.line(x) || x.meta.id)}</a>`).join('、')} 取代</span>` : ''}
      ${olds.length ? `<span>取代了 ${olds.map(x => `<a href="${plink(n, 'tree', 'c:' + x.meta.id)}">${esc(T.line(x) || x.meta.id)}</a>`).join('、')}</span>` : ''}</div>
    ${confirm}${box('依据的比较', '依据的比较')}${box('差多大、有多不确定、和预期对比', '差多大')}
    ${(sec['总体图'] || '').trim() ? `<div class="sec"><h3>总体图</h3><div class="md">${mdr(sec['总体图'])}</div></div>` : ''}
    <div class="sec"><h3>具体数据 <span class="faint">来自运行记录，不是手抄的</span></h3>${citedNumbers(d, c)}</div>
    ${samples}${box('别的解释', '别的解释')}${box('局限', '局限')}${evidence}${checks}${cardRelated(d, atts)}</div>`;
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
