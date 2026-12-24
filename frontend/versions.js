// Project snapshots are separate from the optimistic version of an Issue.
let versionState, compareData, uploadContext;
const versionLabels = {draft:"候选", review:"验收中", passed:"可发布", returned:"已退回", released:"已发布"};
const sizeText = n => n < 1024 ? n + " B" : n < 1048576 ? Math.ceil(n/1024) + " KB" : (n/1048576).toFixed(1) + " MB";
const versionName = v => "V" + v.number + (v.label ? " · " + esc(v.label) : "");
const zipLink = v => `<a class="v-download" href="${url("versions")}/${v.id}/download" download>${icon("Download",15)} 下载 ZIP</a>`;
function versionActions() {
  return `<div class="v-buttons">${lead() ? '<button class="outline" data-ver="link">关联仓库</button>' : ""}
  <button class="primary" data-ver="upload">${icon("Plus",16)}${lead() ? "上传新版本" : "上传修复版本"}</button></div>`;
}
function versionsView() {
  const {versions,latest,remote} = versionState;
  const top = versions.find(v=>v.id===latest);
  const remotePanel = !lead() ? "" : `<div class="card v-remote">${icon("GitBranch",22)}
    <div><b>${remote ? esc(remote.url) : "关联公开仓库"}</b>
    <p>${remote ? esc(remote.ref||"默认分支")+" · "+esc(remote.commit_id.slice(0,10))+" · 上次拉取 "+fmt(remote.pulled,true) :
    "支持 GitHub、Gitee、GitLab。手动拉取保留历史，不向远端写入。"}</p></div>
    <div class="v-buttons">${remote ? '<button data-ver="unlink">解除关联</button><button class="outline" data-ver="sync">拉取更新</button>' : '<button class="outline" data-ver="link">选择仓库</button>'}</div></div>`;
  const cards = versions.map(v=>`<section class="v-row"><div class="v-marker"></div><div class="v-info">
    <div class="v-title"><b>${versionName(v)}</b><span class="v-tag ${v.state}">${v.id===latest ? "当前发布版" : versionLabels[v.state]}</span>
    ${v.issue ? `<button class="link" data-id="${v.issue}">工单 #${v.issue}</button>` : ""}</div>
    <p>${esc(v.note||"未填写版本说明")}</p>
    <small>${esc(username(v.author))} · ${fmt(v.created,true)} · ${v.file_count} 个文件 · ${sizeText(v.bytes_count)} · ${v.source ? esc(v.source.split("/")[2])+" / "+esc(v.commit_id.slice(0,10)) : "本地上传"}</small>
    <details><summary>版本信息</summary>SHA-256　${esc(v.digest)}<br>${esc(v.source||"本地项目")} ${esc(v.ref)} ${esc(v.commit_id)}${v.publisher ? " · 发布人 "+esc(username(v.publisher)) : ""}</details></div>
    <div class="v-buttons">${lead() && v.state==="passed" ? `<button class="primary" data-ver="publish" data-v="${v.id}">发布此版</button>` : ""}
    <button class="outline" data-ver="compare" data-v="${v.id}">文件与差异</button>${zipLink(v)}</div></section>`).join("");
  return `<section class="card v-banner"><div><small>当前发布版　/　${esc(info.projects.find(x=>x.id==project).name)}</small>
    <h2>${top ? versionName(top) : "还没有发布源码"}</h2>
    <p>${lead() ? "发布完整项目供平台登录用户下载。历史版本可随时取回。" : "下载发布版，在本地完成修复，再把完整项目关联到处理中的工单。"}</p></div>${top ? zipLink(top) : ""}</section>
    ${remotePanel}<section class="card v-list"><h2>版本历史 <small>${versions.length}</small></h2>
    ${cards||empty(lead() ? "从本地 ZIP、文件夹或公开仓库创建第一个版本" : "等待管理员发布，或在处理中的任务上传修复包")}</section>`;
}

function snapshotLinks(r) {
  if (!r.snapshots?.length) return "";
  return `<h3>关联源码</h3>${r.snapshots.map(v=>`<div class="v-linked"><b>${versionName(v)}</b>
    <span class="v-tag ${v.state}">${versionLabels[v.state]}</span>${zipLink(v)}
    <button class="link" data-ver="compare" data-v="${v.id}">查看差异</button></div>`).join("")}`;
}
function candidateInput(r) {
  const drafts = r.snapshots.filter(v=>v.state==="draft");
  return `<div class="v-attach"><label>随工单送验的完整项目
    <select name="snapshot"><option value="">本次只提交文字说明</option>
    ${drafts.map(v=>`<option value="${v.id}">${versionName(v)}</option>`).join("")}</select></label>
    <button class="outline" type="button" data-ver="attach">上传修复版本</button></div>`;
}
function uploadForm(issue) {
  const options = rows.filter(x=>x.owner===me.id && x.state==="处理中");
  if (!lead() && !issue && !options.length) return toast("先到「我的任务」打开待处理工单，点击开始处理");
  uploadContext = issue ? {issue, note:$("#progress textarea")?.value||""} : null;
  show(lead() ? "上传并发布完整项目" : "上传修复版本", `<form id="versionUpload" class="v-form">
    ${lead() ? "" : `<label>关联工单<select name="issue" required>${(issue?[issue]:options).map(r=>`<option value="${r.id}">#${r.id}　${esc(r.title)}</option>`).join("")}</select></label>`}
    <div class="v-files"><label>选择项目 ZIP<input name="archive" type="file" accept=".zip"></label>
    <label>或选择文件夹<input name="folder" type="file" webkitdirectory multiple></label></div>
    <small>上传整个项目，最多 3000 个文件。ZIP 或文件夹最多 32 MiB，解压后最多 128 MiB。自动跳过 .git、.venv、node_modules 等目录。</small>
    <label>版本名称（可选）<input name="label" maxlength="60" placeholder="例如 1.2.0 · 登录修复"></label>
    <label>改动说明<textarea rows="3" name="note" maxlength="600" placeholder="改了哪些功能，怎样复测？"></textarea></label>
    <p>${lead() ? "发布后平台所有登录用户均可下载。请先移除密钥、数据库和私人资料。" : "候选版先供你和管理者查看。验收通过后管理者可以面向平台发布。请移除敏感文件。"}</p>
    <button class="primary">${lead() ? "确认上传并发布" : "保存候选版本"}</button></form>`);
}
function remoteForm() {
  show("关联公开仓库", `<form id="versionLink" class="v-form">
    <label>仓库首页地址<input type="url" required name="url" maxlength="240" placeholder="https://github.com/owner/repo"></label>
    <label>分支或标签（可选）<input name="ref" maxlength="120" placeholder="留空使用默认分支"></label>
    <label>版本说明<input name="note" maxlength="600" placeholder="首次导入"></label>
    <p>支持 github.com、gitee.com 和 gitlab.com。只读拉取当前源码，成功后替换原关联并向所有登录用户发布。请勿填写令牌或私有地址。</p>
    <button class="primary">关联并拉取</button></form>`);
}
async function uploadVersion(form) {
  const a=form.elements.archive.files[0], files=Array.from(form.elements.folder.files);
  if (!!a===!!files.length) throw Error("请选择一个 ZIP 或一个文件夹");
  const data=new FormData();
  for(const k of ["label","note","issue"]) if(form.elements[k]) data.append(k,form.elements[k].value);
  if(a){
    if(a.size>32*1048576)throw Error("ZIP 超过 32 MiB");
    data.append("archive",a);
  } else {
    let count=0, total=0, skipped=0;
    for(const f of files){
      const path=f.webkitRelativePath.split("/").slice(1);
      if(path.some(x=>[".git",".svn",".hg",".venv","node_modules","__pycache__","__macosx",".ds_store"].includes(x.toLowerCase()))){skipped++;continue;}
      total+=f.size;
      if(++count>3000||total>32*1048576)throw Error("文件夹超过 32 MiB 或 3000 个文件，请精简或使用 ZIP");
      data.append("files",f);data.append("paths",path.join("/"));
    }
    if(!count)throw Error("没有可上传的文件");
    if(skipped&&!confirm("将跳过 "+skipped+" 个依赖或本地管理文件，继续上传 "+count+" 个文件？"))return;
  }
  const back=uploadContext, pid=project;
  const result=await api(url("versions"),data);
  if(project!==pid)return;
  if(back){
    await openIssue(back.issue.id);
    if($("#progress textarea"))$("#progress textarea").value=back.note;
    if($("#progress select"))$("#progress select").value=String(result.id);
    toast("候选版本已选中，填写测试结果后点击提交验证");
  }else await versionDone(result);
}
async function versionDone(result) {
  modal.close();
  await go("versions");
  toast(result.unchanged ? "拉取或上传完成，内容未变，未重复创建版本" :
    (result.number ? "已保存 V"+result.number : "操作完成")+(result.skipped ? "，已过滤 "+result.skipped+" 个文件" : ""));
}
async function compareVersion(id,base) {
  const p=project;
  const all=(await api(url("versions"))).versions;
  const v=all.find(x=>x.id===id);
  if(!v || p!==project)return;
  const endpoint=url("versions")+"/"+id+"/compare";
  const data=await api(endpoint+(base?"?base="+base:""));
  if(project!==p)return;
  compareData={...data,id,endpoint};
  const choices=all.filter(x=>x.id!==id).map(x=>`<option value="${x.id}" ${data.base===x.id?"selected":""}>${versionName(x)}</option>`);
  const label={added:"新增",changed:"修改",removed:"删除",same:"未变"};
  const files=data.files.map((f,i)=>`<button type="button" data-ver="file" data-index="${i}" class="vf ${f.change}">
    <span>${label[f.change]}</span><b>${esc(f.name)}</b><small>${sizeText(f.size)}</small></button>`);
  const counts=Object.keys(label).map(k=>label[k]+" "+data.files.filter(f=>f.change===k).length);
  show("V"+v.number+" · 文件与差异", `<div class="v-diff">
    <div class="v-buttons">${zipLink(v)}${page!=="versions" && current ? '<button class="outline" data-ver="back">返回工单</button>' : ""}</div>
    ${choices ? `<label>比较基线<select id="v-base">${!data.base?'<option value="">空项目</option>':""}${choices}</select></label>` : ""}
    <p>${counts.join("　")}</p>
    <div class="v-browser">${files.join("")}</div><pre id="v-code">点击文件查看文本或逐行差异。单文件预览最多 64 KB。</pre></div>`,true);
}
document.addEventListener("change",ev=>{
  if(ev.target.id==="v-base")compareVersion(compareData.id,Number(ev.target.value));
});
document.addEventListener("submit",async ev=>{
  const f=ev.target;
  if(!["versionUpload","versionLink"].includes(f.id))return;
  ev.preventDefault();
  ev.stopImmediatePropagation();
  const btn=f.querySelector("button.primary"), label=btn.textContent;
  if(btn.disabled)return;
  btn.disabled=true;
  btn.textContent=f.id==="versionUpload"?"正在保存…":"正在拉取，请稍候…";
  try{
    if(f.id==="versionUpload")await uploadVersion(f);
    else await versionDone(await api(url("versions"),{action:"link",...Object.fromEntries(new FormData(f))}));
  }catch(e){toast(e.message)}finally{btn.disabled=false;btn.textContent=label}
},true);
document.addEventListener("click",async ev=>{
  const b=ev.target.closest("[data-ver]");
  if(!b||b.disabled)return;
  const a=b.dataset.ver,id=Number(b.dataset.v),label=b.textContent;
  b.disabled=true;
  try{
    if(a==="upload")uploadForm(null);
    if(a==="attach")uploadForm(current);
    if(a==="link")remoteForm();
    if(a==="compare")await compareVersion(id);
    if(a==="back")await openIssue(current.id);
    if(a==="file"){
      const d=compareData, file=d.files[b.dataset.index], code=$("#v-code");
      code.textContent="读取中…";
      document.querySelectorAll(".vf").forEach(x=>x.classList.toggle("selected",x===b));
      try{
        const preview=await api(d.endpoint+"?base="+(d.base||0)+"&file="+encodeURIComponent(file.name));
        if(b.classList.contains("selected"))code.textContent=preview.diff||preview.text||"空文件或仅权限变更";
      }catch(e){code.textContent=e.message}
    }
    if(a==="sync"&&confirm("拉取远程仓库的最新源码？有新提交时将发布新版本，保留已有历史。")){
      b.textContent="拉取中…";
      await versionDone(await api(url("versions"),{action:"sync"}));
    }
    if(a==="unlink"&&confirm("解除仓库关联？已经保存的版本会保留。"))await versionDone(await api(url("versions")+"/unlink",{}));
    if(a==="publish"){
      const v=versionState.versions.find(x=>x.id===id);
      const warning=v.parent!==versionState.latest?"当前发布版已经变化。请先核对差异，发布完整包将替换当前内容。":"";
      if(confirm(warning+"将 V"+v.number+" 设为当前发布版，供平台登录用户下载？"))
        await versionDone(await api(url("versions")+"/"+id+"/publish",{latest:versionState.latest,confirmed:true}));
    }
  }finally{b.disabled=false;if(a==="sync")b.textContent=label}
});
