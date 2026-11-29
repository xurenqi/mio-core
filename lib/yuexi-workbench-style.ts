const css = `
:root{--bg:#f3f5f8;--panel:#fff;--ink:#242a3b;--muted:#777e90;--line:#e7eaf0;--accent:#6668a9;--accent-light:#edecf8;--green:#387e6c;--shadow:0 4px 18px #26314b08;--radius:16px}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Noto Sans CJK SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.6}
button,a{-webkit-tap-highlight-color:transparent}
button{font:inherit;cursor:pointer;color:inherit}
button:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.shell{max-width:1500px;min-height:100vh;margin:auto;display:grid;grid-template-columns:224px minmax(0,1fr)}
.sidebar{position:sticky;top:0;height:100vh;background:#f9fafc;border-right:1px solid var(--line);display:flex;flex-direction:column;padding:30px 18px 22px}
.brand{display:flex;gap:12px;align-items:center;padding:0 12px 34px}
.mark{width:40px;height:40px;border-radius:13px;background:#e9e9f7;color:var(--accent);display:grid;place-items:center}
.mark svg{width:24px;height:24px}
.brand strong{font-size:19px;letter-spacing:.06em}
.brand small{display:block;font-size:10px;color:var(--muted);letter-spacing:.14em}
.nav{display:flex;flex-direction:column;gap:6px}
.nav a{background:none;border:0;display:flex;align-items:center;gap:12px;text-align:left;padding:12px 14px;border-radius:10px;color:#687084;min-height:46px}
.nav a.active{background:var(--accent-light);color:#56568f;font-weight:650}
.nav a:hover{background:#efeff6}
.nav svg,.small-icon{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.65;stroke-linecap:round;stroke-linejoin:round}
.nav .label{font-size:11px;color:#a1a7b4;margin:23px 14px 4px;letter-spacing:.09em}
.sidebar-foot{margin-top:auto;padding:18px 10px 0;border-top:1px solid var(--line);color:var(--muted);font-size:12px}
.sidebar-foot strong{color:var(--ink);font-size:13px}
.main{min-width:0;padding:26px 38px 40px}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:32px}
.crumb{color:var(--muted);font-size:12px}
.crumb b{font-weight:600;color:var(--ink)}
.hero{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;margin-bottom:24px}
.eyebrow{color:var(--accent);font-size:11px;font-weight:650;letter-spacing:.12em;text-transform:uppercase;margin-bottom:7px}
h1{font-size:30px;line-height:1.25;letter-spacing:-.045em;margin:0 0 9px;font-weight:690}
p{margin:0;color:var(--muted)}
.status{display:flex;align-items:center;gap:7px;color:var(--green);font-size:12px;background:#e9f4ef;padding:7px 10px;border-radius:8px;white-space:nowrap}
.dot{width:7px;height:7px;border-radius:50%;background:currentColor}
.grid{display:grid;grid-template-columns:1.55fr 1fr;gap:18px}
.panel{border:1px solid var(--line);background:var(--panel);border-radius:var(--radius);padding:22px;box-shadow:var(--shadow);min-width:0}
.panel h2{font-size:16px;margin:0;font-weight:650;letter-spacing:-.01em}
.panel-head{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:21px}
.link{border:0;background:none;color:var(--accent);font-weight:600;font-size:12px;padding:3px 0;text-align:right;white-space:nowrap}
.link:hover{text-decoration:underline}
.big{font-size:38px;font-weight:650;letter-spacing:-.055em;line-height:1.1;font-variant-numeric:tabular-nums}
.big span{font-size:13px;letter-spacing:0;font-weight:450;color:var(--muted)}
.metric-label{color:var(--muted);font-size:12px;margin-top:6px}
.meter{margin:22px 0 4px;position:relative;height:9px;border-radius:6px;background:#e9ebf1;overflow:hidden}
.meter .fill{height:100%;width:100%;background:#7778b7;border-radius:6px}
.ticks{position:relative;height:18px;font-size:10px;color:var(--muted);font-variant-numeric:tabular-nums}
.ticks span{position:absolute;transform:translateX(-50%)}
.ticks span:first-child{left:0;transform:none}
.ticks span:last-child{right:0;transform:none}
.thresholds{margin-top:16px;display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.threshold{border-left:2px solid #e1e2eb;padding-left:8px;min-width:0}
.threshold strong{font-size:12px;font-variant-numeric:tabular-nums}
.threshold small{display:block;font-size:11px;color:var(--muted)}
.threshold:last-child{border-color:#a6a1cd}
.note{background:#f7f7fb;border-radius:10px;padding:12px 14px;margin-top:18px;font-size:12px;color:#71758a}
.cache-value{display:flex;align-items:baseline;gap:8px}
.cache-bar{height:8px;display:flex;overflow:hidden;border-radius:6px;margin:20px 0 14px;background:#e8eaf1}
.cache-bar span{display:block;width:100%;background:#8684b8}
.stats{display:flex;gap:12px;flex-wrap:wrap}
.stats>div{flex:1;min-width:80px}
.stats strong{display:block;font-size:20px;line-height:1.3;font-variant-numeric:tabular-nums}
.stats small{font-size:11px;color:var(--muted)}
.line-row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:13px 0;border-bottom:1px solid var(--line)}
.line-row:last-child{border-bottom:0;padding-bottom:0}
.line-row:first-child{padding-top:0}
.line-row strong{font-weight:600}
.line-row small{display:block;color:var(--muted);font-size:12px}
.line-row>span:last-child{color:var(--muted);font-size:12px;white-space:nowrap}
.mono{font-variant-numeric:tabular-nums}
.sections{margin-top:18px;display:grid;grid-template-columns:1fr 1fr;gap:18px}
.section-title{margin:28px 0 12px;font-size:17px;font-weight:650}
.layers{padding:0 22px}
.layer{padding:17px 0;border-bottom:1px solid var(--line);display:grid;grid-template-columns:54px minmax(0,1fr) auto;align-items:center;gap:13px}
.layer:last-child{border-bottom:0}
.layer-id{font-size:12px;font-weight:650;color:var(--accent);background:#efeff8;min-height:31px;border-radius:7px;display:grid;place-items:center}
.layer strong{font-weight:620;display:block}
.layer small{color:var(--muted);font-size:12px;display:block}
.layer .value{font-size:12px;color:var(--muted);text-align:right}
.layer button{border:0;background:transparent;font-size:12px;color:var(--accent);padding:9px 0}
.detail{border-top:1px solid var(--line);margin:12px 0 0;padding:14px 0 0;display:none;color:var(--muted);font-size:13px;grid-column:2/-1}
.layer.open .detail{display:block}
.timeline{display:flex;flex-direction:column}
.event{display:grid;grid-template-columns:14px minmax(0,1fr);gap:13px;position:relative;padding:0 0 22px}
.event:not(:last-child):before{content:"";position:absolute;top:10px;left:5px;bottom:0;width:1px;background:#dedfea}
.event:last-child{padding-bottom:0}
.event .pin{width:11px;height:11px;background:#9d9dca;border:3px solid #efeff8;border-radius:50%;margin-top:5px;z-index:1}
.event strong{font-size:13px;font-weight:620}
.event p{font-size:12px;margin-top:4px}
.empty-note{border:1px dashed #dcdde8;border-radius:12px;min-height:145px;display:flex;align-items:center;justify-content:center;text-align:center;padding:20px;color:var(--muted)}
.empty-note svg{display:block;margin:0 auto 9px;color:#989ab5;width:25px;height:25px}
.meta{display:flex;gap:20px;flex-wrap:wrap;margin-top:15px;color:var(--muted);font-size:12px}
.meta strong{color:var(--ink);font-weight:550}
.screen{display:none}
.screen.active{display:block}
.wide{margin-top:18px}
.footnote{margin-top:24px;color:#9298a7;font-size:11px}
.filter{display:flex;gap:6px;margin-bottom:18px}
.filter button{background:#f4f5f8;border:0;border-radius:7px;padding:7px 13px;font-size:12px}
.filter button.active{background:var(--accent-light);color:var(--accent);font-weight:650}
.tablewrap{overflow:auto}
table{width:100%;border-collapse:collapse;font-size:12px;white-space:nowrap}
th,td{text-align:left;padding:12px 10px;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
th{font-weight:550;color:var(--muted)}
tr:last-child td{border-bottom:0}
.setting-group{margin-bottom:18px}
.setting-group .panel-head{margin-bottom:10px}
.readonly{color:#7b7d92;font-size:12px}
.mobilebrand{display:none}
.quiet{font-size:12px;color:var(--muted)}
.section-intro{margin-bottom:20px}
.tip{font-size:12px;color:var(--muted);margin-bottom:14px}
.sample{font-size:11px;color:#8a8899}
.desktop-only{display:inline}

@media(max-width:1050px){.shell{grid-template-columns:190px minmax(0,1fr)}
.main{padding:24px}
.sidebar{padding-left:12px;padding-right:12px}
.grid{grid-template-columns:1.35fr 1fr}
.panel{padding:18px}
.thresholds{gap:5px}
.threshold{padding-left:6px}
}

@media(max-width:760px){.shell{display:block}
.sidebar{position:fixed;top:auto;bottom:0;left:0;right:0;z-index:10;height:auto;padding:5px 9px calc(6px + env(safe-area-inset-bottom));background:#fafbfcf5;backdrop-filter:blur(16px);border:0;border-top:1px solid var(--line)}
.sidebar .brand,.sidebar-foot,.nav .label{display:none}
.nav{flex-direction:row;gap:3px;justify-content:space-around}
.nav a{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;padding:7px 2px;text-align:center;border-radius:9px;font-size:10px;min-height:48px;white-space:nowrap}
.nav a svg{width:20px;height:20px}
.main{padding:16px 16px 96px}
.topbar{margin-bottom:24px;align-items:center}
.crumb{display:none}
.mobilebrand{display:flex;align-items:center;gap:8px;font-size:15px;font-weight:650}
.mobilebrand .mark{width:29px;height:29px;border-radius:8px}
.mobilebrand .mark svg{width:18px;height:18px}
.hero{align-items:flex-start;margin-bottom:20px}
.hero h1{font-size:26px}
.hero p{font-size:12px}
.status{font-size:10px;padding:6px 8px;margin-top:3px}
.eyebrow{font-size:10px}
.grid,.sections{grid-template-columns:1fr;gap:12px}
.sections{margin-top:12px}
.panel{padding:18px;border-radius:14px}
.panel-head{margin-bottom:16px}
.big{font-size:34px}
.thresholds{gap:8px}
.threshold{padding-left:8px}
.wide{margin-top:12px}
.footnote{margin-top:18px}
.layer{grid-template-columns:47px minmax(0,1fr) auto;gap:10px}
.layers{padding:0 16px}
.layer small{font-size:11px}
.layer strong{font-size:13px}
.desktop-only{display:none}
.nav a.active{color:#56568f}
.panel h2{font-size:15px}
}

@media(prefers-reduced-motion:no-preference){.screen.active{animation:fade .18s ease-out}
@keyframes fade{from{opacity:.55;transform:translateY(3px)}
to{opacity:1;transform:translateY(0)}
}
}


body{font-size:16px}
.nav a{text-decoration:none}
.mobilebrand{white-space:normal}
.panel p{overflow-wrap:anywhere}
.line-row a,.link{color:#51538f}
.panel form{display:flex;flex-wrap:wrap;align-items:end;gap:10px;margin-block:14px}
.panel label{display:grid;gap:4px;min-width:0;max-width:100%}
.panel input,.panel form button{font:inherit;min-height:44px;border:1px solid #c9cddd;border-radius:8px;padding:8px 12px;max-width:100%}
.panel form button{background:var(--accent-light);color:#424575}
.panel pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f7f7fb;padding:14px;border-radius:10px}
.panel meter{width:100%;height:18px;accent-color:var(--accent)}
.panel summary{cursor:pointer;color:#51538f}
.layer .detail{display:block}
.layer details:not([open]) .detail{display:none}
.layer small,.stats small,.threshold small{color:#5e687d}
.status{white-space:normal}
.metric-label,.quiet{color:#626c80}
.panel .tablewrap{max-width:100%}
.panel a:focus-visible,.panel input:focus-visible,.panel summary:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
@media(max-width:760px){.nav a{font-size:12px}
.main{padding-bottom:calc(92px + env(safe-area-inset-bottom))}
.thresholds{grid-template-columns:repeat(2,minmax(0,1fr))}
.panel form label{width:100%}
.panel input{width:100%}
}

.memory-fold{margin-bottom:12px;padding:0}.memory-fold h2{margin:0}
.memory-fold h2 a{display:grid;grid-template-columns:56px 1fr auto;gap:12px;align-items:center;min-height:57px;padding:12px 18px;color:var(--ink);text-decoration:none}
.memory-fold.open h2 a{background:#f7f7fb;border-radius:16px 16px 0 0}
.fold-body{padding:16px 18px}.actions,.documents{display:flex;flex-wrap:wrap;gap:14px}.documents{list-style:none;padding:0}
.panel select,.panel textarea{font:inherit;max-width:100%;min-height:44px;border:1px solid #c9cddd;border-radius:8px;padding:8px 12px}
.panel textarea{min-height:180px;resize:vertical;box-sizing:border-box;width:100%}.panel form.editor{display:grid;align-items:start}.panel .editor button{justify-self:start}
.record{padding:12px 0;border-top:1px solid var(--line)}.record summary{min-height:44px;display:list-item;overflow-wrap:anywhere}
@media(max-width:760px){.panel select,.panel textarea{width:100%}}

.memory-fold{margin-bottom:12px;padding:0}.memory-fold h2{margin:0}
.memory-fold h2 a{display:grid;grid-template-columns:56px 1fr auto;gap:12px;align-items:center;min-height:57px;padding:12px 18px;color:var(--ink);text-decoration:none}
.memory-fold.open h2 a{background:#f7f7fb;border-radius:16px 16px 0 0}
.fold-body{padding:16px 18px}.actions,.documents{display:flex;flex-wrap:wrap;gap:14px}.documents{list-style:none;padding:0}
.panel select,.panel textarea{font:inherit;max-width:100%;min-height:44px;border:1px solid #c9cddd;border-radius:8px;padding:8px 12px}
.panel textarea{min-height:180px;resize:vertical;box-sizing:border-box;width:100%}.panel form.editor{display:grid;align-items:start}.panel .editor button{justify-self:start}
.record{padding:12px 0;border-top:1px solid var(--line)}.record summary{min-height:44px;display:list-item;overflow-wrap:anywhere}
@media(max-width:760px){.panel select,.panel textarea{width:100%}}
`;
const icons = `<svg xmlns="http://www.w3.org/2000/svg" style="position:absolute;width:0;height:0;overflow:hidden" aria-hidden="true"><defs><symbol id="icon-moon" viewBox="0 0 24 24"><path d="M17.6 16.9A8.8 8.8 0 0 1 8.1 4.1 8.8 8.8 0 1 0 20 15.8c-.8.5-1.6.9-2.4 1.1Z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M18 3v6M15 6h6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></symbol><symbol id="icon-home" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></symbol><symbol id="icon-layers" viewBox="0 0 24 24"><path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/></symbol><symbol id="icon-activity" viewBox="0 0 24 24"><path d="M3 12h4l3-8 4 16 3-8h4"/></symbol><symbol id="icon-chart" viewBox="0 0 24 24"><path d="M4 4v16h16M8 16v-4M13 16V7M18 16v-7"/></symbol><symbol id="icon-settings" viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2" fill="#f9fafc"/><circle cx="15" cy="12" r="2" fill="#f9fafc"/><circle cx="11" cy="18" r="2" fill="#f9fafc"/></symbol><symbol id="icon-note" viewBox="0 0 24 24"><path d="M5 3h14v13l-5 5H5V3Z M14 21v-5h5M8 8h8M8 12h5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></symbol></defs></svg>`;

const root = '/yuexi/memory';
const tabs = [
  ['overview', '概览', 'home'],
  ['memory', '记忆', 'layers'],
  ['activity', '自主活动', 'activity'],
  ['usage', '模型用量', 'chart'],
  ['settings', '设置', 'settings'],
] as const;
export type WorkbenchTab = typeof tabs[number][0];
export const navigation = (tab: WorkbenchTab) => root + (tab === 'overview' ? '' : '?view=' + tab);

export const escapeHtml = (value: unknown) => String(value ?? '').replace(/[&<>"']/g,
  character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]!);

function icon(name: string) {
  return '<svg aria-hidden="true"><use href="#icon-' + name + '"/></svg>';
}

export function workbenchPage(tab: WorkbenchTab, body: string, status = 200) {
  const title = tab === 'overview' ? '月汐工作台' : tabs.find(([key]) => key === tab)![1];
  const links = tabs.map(([key, label, glyph]) =>
    '<a href="' + navigation(key) + '"' + (tab === key ? ' class="active" aria-current="page"' : '') +
    '>' + icon(glyph) + '<span>' + label + '</span></a>').join('');
  const mark = '<span class="mark">' + icon('moon') + '</span>';
  return new Response('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">' +
    '<meta name="color-scheme" content="light"><title>' + title + ' · 月汐</title><style>' + css +
    '</style></head><body>' + icons + '<div class="shell"><aside class="sidebar">' +
    '<div class="brand">' + mark + '<span><strong>月汐</strong><small>YUEXI CORE</small></span></div>' +
    '<nav class="nav" aria-label="工作台">' + links + '</nav></aside>' +
    '<main class="main"><header class="topbar"><div class="crumb"><a href="/">Mio Core</a>　/　<b>' +
    title + '</b></div><div class="mobilebrand">' + mark + '月汐工作台</div></header>' +
    '<div class="hero"><h1>' + title + '</h1></div>' + body + '</main></div></body></html>', {
    status, headers: {
      'content-type': 'text/html; charset=utf-8',
      'cache-control': 'private, no-store',
      'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
      'referrer-policy': 'no-referrer',
    },
  });
}
