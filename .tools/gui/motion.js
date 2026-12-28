/* Motion for the notebook, with GSAP. It wraps the page's own render functions and changes none of them.
   Rules: only movement that shows what just happened; about a second at most; nothing blocks a click;
   nothing at all for people who asked their computer for less motion.
   Without this file (or gsap.min.js) the page works the same, only still. */
const motion = (() => {
  if (!window.gsap || matchMedia('(prefers-reduced-motion: reduce)').matches) return { on: false };
  const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  const plan = $('#todayPlan'), planBtn = $('#planBtn');
  const m = { on: true, mute: false };
  gsap.config({ nullTargetWarn: false });  // no picks today, or a finished day: some parts aren't there
  gsap.defaults({ ease: 'power2.out', duration: .4 });

  // gold marker drawn from left to right, behind the words
  const marker = (els, vars = {}) => {
    const c = getComputedStyle(document.documentElement).getPropertyValue('--hl');
    return gsap.fromTo(els, { backgroundColor: 'transparent', backgroundImage: `linear-gradient(${c}, ${c})`, backgroundRepeat: 'no-repeat', backgroundSize: '0% 100%' },
      { backgroundSize: '100% 100%', duration: .45, ease: 'power1.inOut', clearProps: 'all', ...vars });
  };

  // 1. The day opens: the plan is written in, each subject's strip fills up
  m.open = () => {
    gsap.timeline()
      .from('.tc-head h3, .focus-line', { opacity: 0, y: 8, stagger: .06, clearProps: 'all' }, 0)
      .from('.pick', { opacity: 0, x: -16, stagger: .09, clearProps: 'all' }, .12)
      .from('.pick .num', { opacity: 0, scale: .4, stagger: .09, ease: 'back.out(2)', clearProps: 'all' }, .2)
      .add(marker('.tc-head .total'), .45)
      .from('.today-card > .btn.primary', { opacity: 0, y: 8, clearProps: 'all' }, .5);
    $$('.strip').forEach((s, i) => gsap.from(s.children, { scaleX: 0, transformOrigin: '0 50%', duration: .25, stagger: { amount: .4 }, delay: i * .07, clearProps: 'transform' }));
  };

  // 2. A topic is finished: a pen strikes it through, the number turns into a tick
  const openRows = new Map();  // pick -> its height while it was still open
  const strike = (row, h) => {
    const what = row.querySelector('.what'), text = document.createElement('span');
    text.append(what.firstChild); what.prepend(text);
    const num = row.querySelector('.num');
    num.innerHTML = '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="display:block"><path pathLength="1" d="M4 13l5 5L20 6"/></svg>';
    gsap.set(what, { textDecoration: 'none' });
    gsap.set(text, { backgroundImage: 'linear-gradient(currentColor, currentColor)', backgroundRepeat: 'no-repeat', backgroundPosition: '0 58%', backgroundSize: '0% 1.5px' });
    gsap.timeline()
      .to(text, { backgroundSize: '100% 1.5px', duration: .5, ease: 'power1.inOut' }, 0)
      .fromTo(num.querySelector('path'), { strokeDasharray: 1, strokeDashoffset: 1 }, { strokeDashoffset: 0, duration: .35 }, .35)
      .from(row, { height: h, duration: .35, ease: 'power2.inOut', clearProps: 'height' }, .55);
  };
  const dayDone = () => {  // the last one: the heading gets the gold marker
    const h = plan.querySelector('h3'), t = document.createElement('span');
    t.append(...h.childNodes); h.append(t);
    gsap.set(t, { padding: '0 6px', marginLeft: -6 });
    marker(t, { delay: .75, duration: .6, clearProps: 'none' });
  };
  // Finished while the plan was folded away? It is struck through when you open it again.
  const catchUp = () => {
    if (plan.hidden) return;
    let hit = false;
    for (const row of $$('.pick.done')) {
      const h = openRows.get(row.dataset.pick);
      if (h) { openRows.delete(row.dataset.pick); strike(row, h); hit = true; }
    }
    if (hit && plan.classList.contains('done')) dayDone();
  };
  // The opening plays for the first plan of the day only: not on a reload, and not if the plan was already on screen.
  let opening = !state.list;
  const renderToday0 = renderToday;
  renderToday = function () {
    if (!plan.hidden) for (const r of $$('.pick:not(.done)')) openRows.set(r.dataset.pick, r.offsetHeight);
    renderToday0();
    if (m.mute) openRows.clear(); else catchUp();
    if (!opening) return;
    opening = false;
    if (store.get('study-opened') === state.list.today) return;
    store.set('study-opened', state.list.today);
    queueMicrotask(m.open);  // after the rail is drawn, before anything is painted
  };

  // 3. The plan steps aside: it folds into the button that brings it back
  const syncPlan0 = syncPlan;
  syncPlan = function () {
    const was = plan.hidden, box = plan.getBoundingClientRect();
    const ghost = !was && !m.mute && box.height ? plan.cloneNode(true) : null;
    if (ghost) for (const r of $$('.pick:not(.done)')) openRows.set(r.dataset.pick, r.offsetHeight);
    syncPlan0();
    if (m.mute || was === plan.hidden) return;
    if (plan.hidden && ghost) {
      const to = planBtn.getBoundingClientRect();
      ghost.removeAttribute('id'); ghost.setAttribute('aria-hidden', 'true'); ghost.inert = true;
      Object.assign(ghost.style, { position: 'fixed', margin: 0, left: box.left + 'px', top: box.top + 'px', width: box.width + 'px', zIndex: 5, pointerEvents: 'none', transformOrigin: '0 0', background: 'var(--surface)' });
      document.body.append(ghost);
      gsap.timeline({ onComplete: () => ghost.remove() })
        .to(ghost, { x: to.left - box.left, y: to.top - box.top, scaleX: to.width / box.width, scaleY: to.height / box.height, duration: .5, ease: 'power3.inOut' }, 0)
        .to(ghost, { opacity: 0, duration: .15 }, .38)
        .fromTo(planBtn, { opacity: 0, scale: .9 }, { opacity: 1, scale: 1, ease: 'back.out(2.5)', clearProps: 'opacity,transform' }, .42);
    } else if (!plan.hidden) {
      gsap.from(plan, { opacity: 0, y: -12, duration: .3, clearProps: 'opacity,transform' });
      catchUp();
    }
  };

  // 4. The conversation: your message leaves the box, the answer is written in, sources get the marker.
  // The page redraws the whole chat for every piece that streams in, so each block remembers when it
  // appeared, and its animation carries on from there on the new element.
  const born = new Map(), clock = () => performance.now() / 1000;
  let lastLive = false, lastName = null;
  const carry = (key, live, make) => {
    if (!born.has(key)) born.set(key, live ? clock() : -99);
    const speed = gsap.globalTimeline.timeScale(), age = (clock() - born.get(key)) * speed;
    if (age < 1) { const t = make(); t.startTime(t.startTime() - age); }
  };
  const renderChat0 = renderChat;
  renderChat = function () {
    renderChat0();
    const name = state.current, c = name && chatFor(name); if (!c) return;
    const live = !m.mute && lastName === name && (c.running || lastLive);
    lastLive = c.running; lastName = name;
    if (!c.messages.length) { for (const k of [...born.keys()]) if (k.startsWith(name + '|')) born.delete(k); return; }
    $$('#log .bubble.me').forEach((el, i) => carry(`${name}|me${i}`, live, () =>
      gsap.from(el, { y: 56, opacity: 0, duration: .45, ease: 'power3.out', clearProps: 'opacity,transform' })));
    $$('#log .bubble.tutor-msg').forEach((b, i) => {
      [...b.children].flatMap(el => /^[UO]L$/.test(el.tagName) ? [...el.children] : [el]).forEach((el, j) =>
        carry(`${name}|t${i}.${j}`, live, () => gsap.from(el, { y: 8, opacity: 0, duration: .4, clearProps: 'opacity,transform' })));
      b.querySelectorAll('.cite').forEach((el, j) => carry(`${name}|c${i}.${j}`, live, () => marker(el, { delay: .2 })));
    });
    $$('#log .kg').forEach((el, i) => carry(`${name}|k${i}`, live, () => gsap.from(el, { opacity: 0, clearProps: 'opacity' })));
  };

  // 5. Another subject: the card slides to it, its name is written in
  const renderList0 = renderList;
  renderList = function () {
    const list = $('#subjects'), old = list.querySelector('.subj.active'), from = old?.getBoundingClientRect(), name = old?.dataset.name;
    renderList0();
    const el = list.querySelector('.subj.active');
    if (m.mute || !el || !from || name === el.dataset.name) return;
    const to = el.getBoundingClientRect(), s = getComputedStyle(el), card = document.createElement('div');
    Object.assign(list.style, { position: 'relative', zIndex: 0 });
    const host = list.getBoundingClientRect(), at = r => ({ left: r.left - host.left, top: r.top - host.top, width: r.width, height: r.height });
    Object.assign(card.style, { position: 'absolute', zIndex: -1, boxSizing: 'border-box', backgroundColor: s.backgroundColor, border: `1px solid ${s.borderTopColor}`, borderRadius: s.borderTopLeftRadius });
    list.append(card);
    gsap.set(el, { backgroundColor: 'transparent', borderColor: 'transparent' });
    gsap.fromTo(card, at(from), { ...at(to), duration: .4, ease: 'power3.inOut', onComplete: () => { card.remove(); gsap.set(el, { clearProps: 'backgroundColor,borderColor' }); } });
  };
  const renderDetail0 = renderDetail; let titled = null;
  renderDetail = function () {
    renderDetail0();
    const name = state.detail.name;
    if (!m.mute && titled && titled !== name)
      gsap.fromTo('#tutorTitle', { clipPath: 'inset(0% 100% 0% 0%)' }, { clipPath: 'inset(0% 0% 0% 0%)', duration: .5, ease: 'power1.inOut', overwrite: true, clearProps: 'clipPath' });
    titled = name;
  };
  return m;
})();
