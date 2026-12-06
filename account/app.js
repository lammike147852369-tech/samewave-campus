'use strict';
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const state = {config: {}, me: null, csrf: '', page: 'profile', people: [], cursor: null, email: '', busy: false, receipt: '', profile: {}, private: {}};
const labels = {draft:'草稿', published:'已发布', paused:'已暂停', unsubmitted:'未提交', pending:'待审核', approved:'已通过', rejected:'未通过', processing:'待照片审核', deleted:'已删除'};
function notice(message) { $('#notice').textContent = message; $('#notice').classList.add('show'); }
async function api(path, method = 'GET', data) {
  const headers = {};
  if (method !== 'GET') headers['X-CSRF-Token'] = state.csrf;
  let body;
  if (data instanceof File) {body = data; headers['Content-Type'] = data.type;}
  else if (data !== undefined) {body = JSON.stringify(data); headers['Content-Type'] = 'application/json';}
  const response = await fetch('/api/v1' + path, {method, headers, body, credentials: 'same-origin', cache:'no-store'});
  const result = await response.json();
  if (!response.ok) { const error = new Error(result.error || '请求失败'); error.status = response.status; throw error; }
  return result;
}
async function run(task) {
  if (state.busy) return;
  state.busy = true;
  document.querySelectorAll('button').forEach(b => b.disabled = true);
  try { await task(); }
  catch (e) { notice(e.message || '连接失败，请检查服务是否运行。'); }
  finally { state.busy = false; document.querySelectorAll('button').forEach(b => b.disabled = false); }
}
function setMe(me) {state.me = me; state.csrf = me.csrf || state.csrf; state.profile = {...me.profile}; state.private = {...me.private};}
function input(name, label, value, options = '') {return `<label class="field"><span>${label}</span><input name="${name}" value="${esc(value)}" ${options}></label>`;}
function chips(tags = []) {return `<div class="chips">${tags.map(t=>`<span class="chip">${esc(t)}</span>`).join('')}</div>`;}
function card(p, mine = false) {
  const photo = mine ? state.me?.media.find(m=>m.kind==='avatar' && m.status==='approved')?.id : p.photos?.[0];
  return `<article class="card">${photo?`<img class="portrait" src="/api/v1/media/${esc(photo)}" alt="${esc(p.nickname || '校园同学')}的照片">`:'<div class="empty-art" aria-hidden="true">∿</div>'}<h3>${esc(p.nickname || '你的昵称')} ${p.age?`<span class="small">${esc(p.age)}</span>`:''}</h3><p class="small">${esc([p.country_visible || !mine?p.country:'',p.zodiac_visible || !mine?p.zodiac:'',p.major,p.year].filter(Boolean).join(' · '))}</p><p>${esc(p.bio || '写一句话，让别人更了解你。')}</p>${chips(p.interests)}${mine?'<p class="small">公开资料预览 · 私密字段不会显示</p>':`<button class="secondary" data-action="view" data-id="${esc(p.id)}">查看资料</button>`}</article>`;
}
function login() {
  return `<section class="panel"><p class="eyebrow">WELCOME TO CAMPUS</p><h2>先从邮箱开始</h2><p class="small">登录后可保存真实的开发环境资料。请使用虚构测试资料。</p>${state.config.mail_mode==='development'?'<div class="banner warning">当前使用本机测试收件箱，不会发送邮件，也不能证明邮箱归属。请通过管理工具读取测试验证码。</div>':state.config.mail_mode==='disabled'?'<div class="banner warning">邮件服务尚未配置。登录暂不可用，配置后即可继续。</div>':'<div class="banner">验证码将发送到你的邮箱。邮箱验证与在校资格审核是两个独立流程。</div>'}<form id="code-form">${input('email','邮箱',state.email,'type="email" autocomplete="email" maxlength="254" required')}<button class="secondary" type="submit">获取验证码</button></form><hr><form id="login-form">${input('code','六位验证码','','inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" required')}<button class="primary" type="submit">登录并建立资料 →</button></form></section>`;
}
function editor() {
  const m=state.me,p=state.profile,v=m.verification;
  return `<div class="section-head"><div><p class="eyebrow">A LITTLE ABOUT YOU</p><h2>真实一点，自在一点。</h2></div><button class="secondary" data-action="logout">退出登录</button></div><div class="status"><span class="pill">资料：${labels[m.visibility] || '草稿'}</span><span class="pill">在校核验：${labels[v.status] || '未提交'}${v.expires&&v.expires*1000<Date.now()?'（已到期）':''}</span></div><div class="banner">${state.config.minimum_age?'当前环境年龄门槛为 '+esc(state.config.minimum_age)+' 岁；这是环境配置，不代表已核实年龄。':'年龄准入规则尚待确认，资料可以保存，发布暂未开放。'} ${state.config.verification_policy_configured?'核验政策已配置，申请仍需审核。':'学校核验规则待确认，不会自动批准学生身份。'}</div><div class="editor-grid"><div><section class="panel"><h2>编辑个人资料</h2><p class="small">${esc(m.user.email)} · 邮箱不进入公开卡片</p><form id="profile-form"><div class="grid">${input('nickname','昵称',p.nickname,'maxlength="30" required')}${input('age','年龄',p.age,'type="number" min="1" max="120" required')}${input('country','国家或地区（选填）',p.country,'maxlength="50"')}${input('zodiac','星座（选填）',p.zodiac,'maxlength="10" list="zodiacs"')}${input('major','专业（选填）',p.major,'maxlength="80"')}${input('year','年级（选填）',p.year,'maxlength="20"')}</div><datalist id="zodiacs">${['白羊座','金牛座','双子座','巨蟹座','狮子座','处女座','天秤座','天蝎座','射手座','摩羯座','水瓶座','双鱼座'].map(s=>`<option value="${s}">`).join('')}</datalist><div class="private"><h3>身份与联系方式 · 默认私密</h3><p>仅本人资料接口返回这些内容。填写联系方式不等于同意对外共享。</p>${input('student_id','学生 ID（必填）',state.private.student_id,'maxlength="40" required autocomplete="off"')}${input('whatsapp','WhatsApp（必填，含国家区号）',state.private.whatsapp,'type="tel" maxlength="30" placeholder="+60…" required autocomplete="off"')}${input('instagram','Instagram 用户名（必填）',state.private.instagram,'maxlength="31" placeholder="@your_username" required autocomplete="off"')}<span class="help">学号修改会重新触发在校核验。WhatsApp 与 Instagram 仅校验格式，不证明账号归属。</span></div><label class="field"><span>一句话介绍自己（选填）</span><textarea name="bio" maxlength="500">${esc(p.bio)}</textarea></label><label class="field"><span>我的兴趣 · 用逗号分隔，最多 20 项，每项 30 字</span><textarea name="interests" placeholder="桌游，观鸟，黑胶唱片，或者你的小众爱好">${esc((p.interests || []).join('，'))}</textarea><span class="help">可以自由填写；忽略大小写和重复空格后去重，保留你的原始表达。</span></label><div class="checks"><label><input type="checkbox" name="country_visible" ${p.country_visible?'checked':''}>在公开资料展示国家或地区</label><label><input type="checkbox" name="zodiac_visible" ${p.zodiac_visible?'checked':''}>在公开资料展示星座</label></div><div class="actions"><button class="primary" type="submit">保存资料 ✓</button><button class="secondary" type="button" data-action="reload">重新加载</button></div><span class="help">当前版本 ${m.version}。其他页面同时修改时会提示冲突。修改已发布资料后需要重新发布。</span></form></section><section class="panel"><h3>头像与生活照片</h3><p class="small">最多 6 张生活照，每张 2 MB。支持 JPG、PNG、WebP。照片会在服务器解码、重编码并移除元数据，审核后展示。</p><div class="grid"><label class="field"><span>添加或替换头像</span><input type="file" id="avatar" accept="image/jpeg,image/png,image/webp"></label><label class="field"><span>添加生活照片</span><input type="file" id="photos" multiple accept="image/jpeg,image/png,image/webp"></label></div><div class="photos">${m.media.map(photo=>`<div class="photo">${['processing','approved','rejected'].includes(photo.status)?`<img src="/api/v1/media/${esc(photo.id)}" alt="我的${photo.kind==='avatar'?'头像':'生活照片'}">`:'<div class="empty-art">＋</div>'}<span>${photo.kind==='avatar'?'头像':'生活照'} · ${labels[photo.status] || photo.status}</span><button class="secondary" data-action="delete-photo" data-id="${esc(photo.id)}">移除照片</button></div>`).join('')}</div></section><section class="panel"><h3>核验与公开范围</h3><p class="small">只有资格有效、资料已发布且未被拉黑的同校园用户，才能查看公开资料。照片审核和身份审核均由独立流程处理。</p><div class="actions"><button class="secondary" data-action="verify">提交在校核验</button><button class="primary" data-action="publish">发布资料</button><button class="secondary" data-action="pause">暂停展示</button></div></section><section class="panel"><h3>注销账号</h3><p class="small">提交后立即隐藏资料并退出全部会话。后台清理后可用注销凭证查询进度。超过登录后 10 分钟需重新验证邮箱。</p><button class="danger" data-action="delete-account">申请注销</button></section></div><section class="panel preview" id="preview">${card(p,true)}</section></div>`;
}
function render() {
  if(state.receipt) {$('#app').innerHTML=`<section class="panel"><h2>已受理注销申请</h2><p>资料已隐藏，登录会话已撤销。请保存下面的凭证，以便查询清理进度。</p><p class="delete-receipt">${esc(state.receipt)}</p><div class="actions"><button class="primary" data-action="deletion-status">查询注销进度</button><button class="secondary" data-action="back-login">返回登录</button></div></section>`;return;}
  if(!state.me) {$('#app').innerHTML=login();return;}
  $('#app').innerHTML=state.page==='discover'?`<section class="panel"><div class="section-head"><h2>校园资料</h2><button class="secondary" data-action="refresh-discover">刷新</button></div><p class="small">只展示同校园、在校资格有效、已发布的资料；拉黑关系双向生效。当前是资料浏览，没有 AI 排序。</p><div class="cards">${state.people.length?state.people.map(p=>card(p)).join(''):'<p>暂无可展示的资料。可以稍后再来，也可以继续完善你的资料。</p>'}</div>${state.cursor?'<button class="secondary" data-action="more">查看更多</button>':''}</section>`:editor();
}
function capture(form) {
  const d=new FormData(form);
  for(const key of ['nickname','country','zodiac','bio','major','year']) state.profile[key]=String(d.get(key)||'').trim();
  state.profile.age=Number(d.get('age'));
  state.profile.interests=String(d.get('interests')||'').split(/[,，\n]/).map(t=>t.trim()).filter(Boolean);
  for(const key of ['country_visible','zodiac_visible']) state.profile[key]=d.has(key);
  for(const key of ['student_id','whatsapp','instagram']) state.private[key]=String(d.get(key)||'').trim();
}
async function discover(append=false) {
  const result=await api('/profiles'+(append&&state.cursor?'?cursor='+encodeURIComponent(state.cursor):''));
  state.people=append?[...state.people,...result.items]:result.items;
  state.cursor=result.next_cursor;state.page='discover';render();
}
async function upload(files,kind) {
  if($('#profile-form')) capture($('#profile-form'));
  for(const file of files) {
    if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>2*1024*1024) throw new Error('请选择 2 MB 内的 JPG、PNG 或 WebP 照片。');
    const intent=await api('/media/upload-intents','POST',{kind});
    try {await api('/media/'+intent.id+'/complete','POST',file);}
    catch(e) {await api('/media/'+intent.id,'DELETE',{}).catch(()=>{});throw e;}
  }
  state.me.media=(await api('/me')).media;
  render();notice('照片已处理，等待人工审核。未保存的文字仍保留在表单中。');
}
document.addEventListener('submit',event=>{
  event.preventDefault();const form=event.target;
  run(async()=>{
    if(form.id==='code-form') {state.email=form.elements.email.value.trim();await api('/auth/email-code','POST',{email:state.email});notice(state.config.mail_mode==='development'?'测试验证码已写入本机收件箱，请通过管理工具读取。':'验证码已发送，请查看邮箱。');}
    if(form.id==='login-form') {if(!state.email) throw new Error('请先获取邮箱验证码。');const result=await api('/auth/verify','POST',{email:state.email,code:form.elements.code.value.trim()});state.csrf=result.csrf;setMe(await api('/me'));render();notice('已登录。邮箱登录与在校核验相互独立。');}
    if(form.id==='profile-form') {capture(form);setMe(await api('/me/profile','PATCH',{version:state.me.version,profile:state.profile,private:state.private}));render();notice('资料已保存到当前开发环境。');}
  });
});
document.addEventListener('input',event=>{if(event.target.closest('#profile-form')) {capture($('#profile-form'));$('#preview').innerHTML=card(state.profile,true);}});
document.addEventListener('change',event=>{
  if(event.target.id==='avatar'||event.target.id==='photos') {const files=[...event.target.files];run(()=>upload(files,event.target.id==='avatar'?'avatar':'photo'));}
});
document.addEventListener('click',event=>{
  const page=event.target.closest('[data-page]');
  if(page) {run(async()=>{if(!state.me) {render();notice('请先登录。');return;}if(page.dataset.page==='discover')await discover();else {state.page='profile';render();}});return;}
  const button=event.target.closest('[data-action]');if(!button)return;
  const {action,id}=button.dataset;
  run(async()=>{
    if(action==='logout') {await api('/auth/logout','POST',{});state.me=null;state.profile={};state.private={};state.csrf='';render();notice('已退出登录。');}
    if(action==='reload') {setMe(await api('/me'));render();notice('已加载服务器最新资料。');}
    if(action==='verify'||action==='publish') {
      if ($('#profile-form')) capture($('#profile-form'));
      if (JSON.stringify(state.profile)!==JSON.stringify(state.me.profile)||JSON.stringify(state.private)!==JSON.stringify(state.me.private)) throw new Error('请先保存资料，再提交核验或发布。');
    }
    if(action==='verify') {await api('/me/verification','POST',{});setMe(await api('/me'));render();notice('已进入核验队列，提交不代表审核通过。');}
    if(action==='publish'||action==='pause') {setMe(await api('/me/profile/'+action,'POST',{}));render();notice(action==='publish'?'资料已发布。':'已暂停展示。');}
    if(action==='delete-photo') {await api('/media/'+id,'DELETE',{});state.me.media=(await api('/me')).media;render();notice('已移除照片。');}
    if(action==='refresh-discover') await discover();
    if(action==='more') await discover(true);
    if(action==='view') {const p=await api('/profiles/'+id);$('#detail-body').innerHTML=card(p)+`<hr><div class="actions"><button class="danger" data-action="block" data-id="${esc(p.id)}">拉黑</button><button class="secondary" data-action="report-form" data-id="${esc(p.id)}">举报</button></div>`;$('#detail').showModal();}
    if(action==='block') {await api('/blocks','POST',{target_id:id});$('#detail').close();await discover();notice('已拉黑。双方后续资料与照片访问均受限制。');}
    if(action==='report-form') {$('#detail-body').innerHTML=`<h2>举报资料</h2><label class="field"><span>举报原因</span><select id="report-category"><option value="harassment">骚扰</option><option value="fake_identity">疑似虚假身份</option><option value="inappropriate_content">不当内容</option><option value="other">其他</option></select></label><label class="field"><span>补充说明（最多 1000 字）</span><textarea id="report-details" maxlength="1000"></textarea></label><button class="primary" data-action="report" data-id="${esc(id)}">提交举报</button>`;}
    if(action==='report') {await api('/reports','POST',{target_id:id,category:$('#report-category').value,details:$('#report-details').value});$('#detail').close();notice('举报已进入处理队列。');}
    if(action==='delete-account') {$('#detail-body').innerHTML='<h2>确认申请注销？</h2><p>提交后立即隐藏资料并撤销全部会话。清理任务执行后无法恢复资料。</p><button class="danger" data-action="confirm-delete">确认注销</button>';$('#detail').showModal();}
    if(action==='confirm-delete') {const result=await api('/me','DELETE',{});state.receipt=result.receipt;state.me=null;state.profile={};state.private={};state.csrf='';$('#detail').close();render();notice('注销申请已受理，请保存查询凭证。');}
    if(action==='deletion-status') {const result=await api('/me/deletion-status?receipt='+encodeURIComponent(state.receipt));notice(result.status==='complete'?'资料清理已完成。':'正在等待后台清理任务执行。');}
    if(action==='back-login') {state.receipt='';render();}
  });
});
$('#close-detail').addEventListener('click',()=>$('#detail').close());
(async()=>{try {state.config=await api('/config');try {setMe(await api('/me'));}catch(e){if(e.status!==401)throw e;}render();}catch(e){notice(e.message);$('#app').textContent='服务暂不可用，请稍后刷新。';}})();
