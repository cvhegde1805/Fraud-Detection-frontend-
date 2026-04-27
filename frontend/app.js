// FraudShield India — app.js (Complete)
const API = 'http://localhost:5050/api';
let token=null, role=null, uname=null, udisp=null;
let selBank='', allTxs=[], csvFile=null, tFile=null, trainSSE=null;
let catC=null, hrC=null, fcatC=null;
let otpUser=null, otpTimer=null, fpTimer=null;
let pendApprove=null, pendReject=null;
let selectedModel='GradientBoosting';
let fpEmail='';  // remembered across forgot-pw steps

// ── Helpers ────────────────────────────────────────────────────────
const inrF=n=>{const v=parseFloat(n)||0;if(v>=1e7)return'₹'+(v/1e7).toFixed(2)+' Cr';if(v>=1e5)return'₹'+(v/1e5).toFixed(2)+' L';if(v>=1e3)return'₹'+(v/1e3).toFixed(1)+'K';return'₹'+v.toFixed(0);};
const inrFull=n=>{const s=Math.round(parseFloat(n)||0).toString();if(s.length<=3)return'₹'+s;const l=s.slice(-3),r=s.slice(0,-3);return'₹'+(r.replace(/\B(?=(\d{2})+(?!\d))/g,',')+','+l);};
const H=()=>({'Authorization':`Bearer ${token}`,'Content-Type':'application/json'});
const aF=async(url,o={})=>{
  try {
    const r=await fetch(url,{headers:H(),...o});
    const data=await r.json();
    return{res:r,data};
  } catch(e) {
    console.error('aF error:',url,e);
    return{res:{ok:false,status:0},data:{error:'Network error'}};
  }
};
const v=id=>document.getElementById(id)?.value?.trim()||'';
function showE(id,m){const e=document.getElementById(id);if(e){e.textContent=m;e.classList.remove('hidden');}}
function showOk(id,m){const e=document.getElementById(id);if(e){e.textContent=m;e.classList.remove('hidden');}}
function clearMsgs(){document.querySelectorAll('.err-box,.ok-box').forEach(e=>e.classList.add('hidden'));}
function showCard(id){
  document.querySelectorAll('.auth-card').forEach(c=>c.style.display='none');
  const el=document.getElementById(id);if(el){el.style.display='flex';clearMsgs();}
}

// ── Password visibility toggle ─────────────────────────────────────
function togglePw(inputId,btn){
  const inp=document.getElementById(inputId);if(!inp)return;
  const show=inp.type==='password';
  inp.type=show?'text':'password';
  if(btn)btn.textContent=show?'🙈':'👁';
}

// ── Auth ────────────────────────────────────────────────────────────
let curRole='user';
function setRole(r){curRole=r;document.querySelectorAll('.rtab').forEach((b,i)=>b.classList.toggle('active',['user','admin'][i]===r));}

async function doLogin(){
  const u=v('lu'),p=document.getElementById('lp').value;
  if(!u||!p){showE('lerr','Please fill in all fields.');return;}
  try{
    const res=await fetch(`${API}/auth/login`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:u,password:p,role:curRole})});
    const d=await res.json();
    if(!res.ok){showE('lerr',d.error||'Invalid credentials');return;}
    if(d.step==='totp_required'){
      // Superadmin TOTP
      otpUser=d.username;
      const box=document.getElementById('totp-dev-box');
      const val=document.getElementById('totp-dev-val');
      if(box&&val){box.style.display='flex';val.textContent=d.dev_totp||'——';}
      document.getElementById('totp-inp').value='';
      showCard('card-totp');
    } else if(d.step==='otp_required'){
      // Admin email OTP
      otpUser=d.username;
      document.getElementById('otp-desc').textContent=d.email_sent?`OTP sent to ${d.email}. Valid 5 minutes.`:`OTP shown in console (email not configured). Valid 5 minutes.`;
      document.getElementById('otp-val').textContent=d.dev_otp||'——';
      document.getElementById('otp-inp').value='';
      showCard('card-otp');startTimer(300);
    } else {finishLogin(d);}
  }catch(e){showE('lerr','Cannot reach server on port 5050.');}
}

async function doVerifyTOTP(){
  const code=v('totp-inp');if(!code||code.length!==6){showE('totp-err','Enter 6-digit code.');return;}
  try{
    const res=await fetch(`${API}/auth/verify-totp`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:otpUser,code})});
    const d=await res.json();
    if(!res.ok){showE('totp-err',d.error||'Invalid code');return;}
    finishLogin(d);
  }catch(e){showE('totp-err','Server error.');}
}

async function doVerifyOTP(){
  const otp=v('otp-inp');if(!otp||otp.length!==6){showE('otp-err','Enter 6-digit OTP.');return;}
  try{
    const res=await fetch(`${API}/auth/verify-otp`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:otpUser,otp})});
    const d=await res.json();
    if(!res.ok){showE('otp-err',d.error||'Failed');return;}
    clearInterval(otpTimer);finishLogin(d);
  }catch(e){showE('otp-err','Server error.');}
}

async function doResendOTP(){
  if(!otpUser)return;
  const res=await fetch(`${API}/auth/resend-otp`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:otpUser})});
  const d=await res.json();
  if(res.ok){document.getElementById('otp-val').textContent=d.dev_otp||'——';startTimer(300);}
}

function startTimer(secs,elId='otp-cd'){
  clearInterval(otpTimer);let r=secs;
  const el=document.getElementById(elId);
  const tick=()=>{const m=Math.floor(r/60),s=r%60;if(el)el.textContent=`${m}:${s.toString().padStart(2,'0')}`;if(r<=0){clearInterval(otpTimer);if(el)el.textContent='Expired';}r--;};
  tick();otpTimer=setInterval(tick,1000);
}
function startFpTimer(){
  clearInterval(fpTimer);let r=600;
  const el=document.getElementById('fp-cd');
  const tick=()=>{const m=Math.floor(r/60),s=r%60;if(el)el.textContent=`${m}:${s.toString().padStart(2,'0')}`;if(r<=0)clearInterval(fpTimer);r--;};
  tick();fpTimer=setInterval(tick,1000);
}

function finishLogin(d){
  token=d.token;role=d.role;uname=d.username;udisp=d.name;
  document.getElementById('auth-wrap').classList.add('hidden');
  document.getElementById('main-app').classList.remove('hidden');
  initApp();
}
function doLogout(){
  token=role=uname=udisp=null;selBank='';allTxs=[];
  document.getElementById('main-app').classList.add('hidden');
  document.getElementById('auth-wrap').classList.remove('hidden');
  document.getElementById('lu').value='';document.getElementById('lp').value='';
  [catC,hrC,fcatC].forEach(c=>{if(c)c.destroy();});catC=hrC=fcatC=null;
  if(trainSSE){trainSSE.close();trainSSE=null;}
  showCard('card-login');
}

async function doRegister(){
  const n=v('rn'),u=v('ru'),e=v('re'),ph=v('rph'),pw=v('rpw'),pw2=v('rpw2');
  const bank=v('rbank'),acc=v('racc');
  if(!n||!u||!e||!ph||!pw){showE('rerr','All required fields must be filled.');return;}
  if(pw!==pw2){showE('rerr','Passwords do not match.');return;}
  if(pw.length<6){showE('rerr','Password must be at least 6 characters.');return;}
  const res=await fetch(`${API}/auth/register`,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({username:u,password:pw,name:n,email:e,phone:ph,bank_name:bank,account_number:acc})});
  const d=await res.json();
  if(!res.ok){showE('rerr',d.error||'Registration failed');return;}
  showOk('rok','✅ Account created! You can now sign in.');
}

async function doAdminReg(){
  const n=v('an'),eid=v('aeid'),e=v('ae'),bank=v('ab'),des=v('ades'),u=v('au'),pw=v('apw'),pw2=v('apw2');
  if(!n||!eid||!e||!bank||!des||!u||!pw){showE('aerr','All fields are required.');return;}
  if(pw!==pw2){showE('aerr','Passwords do not match.');return;}
  if(pw.length<8){showE('aerr','Password must be at least 8 characters.');return;}
  const res=await fetch(`${API}/auth/register-admin`,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({username:u,password:pw,name:n,email:e,employee_id:eid,bank,designation:des})});
  const d=await res.json();
  if(!res.ok){showE('aerr',d.error||'Submission failed');return;}
  showOk('aok',d.auto_approved?'✅ Auto-approved! You can log in now.':'✅ Application submitted! You will be notified by email once reviewed.');
}

// ── Forgot Password ────────────────────────────────────────────────
async function doForgotStep1(){
  const email=v('fp-email');
  if(!email){showE('fp-err1','Email is required.');return;}
  fpEmail=email;
  try{
    const res=await fetch(`${API}/auth/forgot-password`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email})});
    const d=await res.json();
    if(!res.ok){showE('fp-err1',d.error||'Failed');return;}
    document.getElementById('fp-step1').style.display='none';
    document.getElementById('fp-step2').style.display='flex';
    document.getElementById('fp-step2').style.flexDirection='column';
    document.getElementById('fp-step2').style.gap='12px';
    document.getElementById('fp-desc2').textContent=`OTP sent to ${email}. Valid 10 minutes.`;
    document.getElementById('fp-otp-val').textContent=d.dev_otp||'——';
    startFpTimer();
  }catch(e){showE('fp-err1','Server error.');}
}

async function doForgotStep2(){
  const otp=v('fp-otp');
  if(!otp||otp.length!==6){showE('fp-err2','Enter the 6-digit OTP.');return;}
  try{
    const res=await fetch(`${API}/auth/verify-forgot-otp`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:fpEmail,otp})});
    const d=await res.json();
    if(!res.ok){showE('fp-err2',d.error||'Invalid OTP');return;}
    clearInterval(fpTimer);
    document.getElementById('fp-step2').style.display='none';
    document.getElementById('fp-step3').style.display='flex';
    document.getElementById('fp-step3').style.flexDirection='column';
    document.getElementById('fp-step3').style.gap='12px';
  }catch(e){showE('fp-err2','Server error.');}
}

async function doForgotStep3(){
  const pw=v('fp-pw1'),pw2=v('fp-pw2');
  if(!pw||pw.length<6){showE('fp-err3','Password must be at least 6 characters.');return;}
  if(pw!==pw2){showE('fp-err3','Passwords do not match.');return;}
  try{
    const res=await fetch(`${API}/auth/reset-password`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:fpEmail,new_password:pw,confirm_password:pw2})});
    const d=await res.json();
    if(!res.ok){showE('fp-err3',d.error||'Reset failed');return;}
    // Reset the card back to step 1 and show login
    document.getElementById('fp-step1').style.display='flex';
    document.getElementById('fp-step1').style.flexDirection='column';
    document.getElementById('fp-step1').style.gap='12px';
    document.getElementById('fp-step2').style.display='none';
    document.getElementById('fp-step3').style.display='none';
    document.getElementById('fp-email').value='';
    document.getElementById('fp-pw1').value='';
    document.getElementById('fp-pw2').value='';
    fpEmail='';
    showCard('card-login');
    showOk('rok',''); // clear
    // Show success in login card
    const lerr=document.getElementById('lerr');
    lerr.className='ok-box';lerr.textContent='✅ Password reset! You can now sign in with your new password.';lerr.classList.remove('hidden');
  }catch(e){showE('fp-err3','Server error.');}
}

// ── Init App ───────────────────────────────────────────────────────
async function initApp(){
  document.getElementById('uava').textContent=(udisp||'?')[0].toUpperCase();
  document.getElementById('uname-sb').textContent=udisp||uname;
  const rb=document.getElementById('urole');rb.textContent=role;rb.className=`rbadge ${role}`;
  document.querySelectorAll('[class*="r-"]').forEach(el=>{
    const rcs=[...el.classList].filter(c=>c.startsWith('r-'));
    if(rcs.length)el.style.display=rcs.some(rc=>rc===`r-${role}`)?'':'none';
  });
  await loadBanksAndCustomers();
  pollNotifs();
  gv('dashboard');
}

async function loadBanksAndCustomers(){
  try{
    const{data:banks}=await aF(`${API}/banks`);
    const unique=[...new Set(banks)].sort();
    ['bsf','rbank','ab'].forEach(id=>{
      const sel=document.getElementById(id);if(!sel)return;
      while(sel.options.length>1)sel.remove(1);
      unique.forEach(b=>{const o=document.createElement('option');o.value=b;o.textContent=b;sel.appendChild(o);});
    });
    const{data:custs}=await aF(`${API}/customers`);
    const cf=document.getElementById('cfil');
    if(cf){while(cf.options.length>1)cf.remove(1);custs.forEach(c=>{const o=document.createElement('option');o.value=c.customer_id;o.textContent=`${c.customer_name} (${c.bank})`;cf.appendChild(o);});}
    const pc=document.getElementById('pc');
    if(pc){while(pc.options.length)pc.remove(0);custs.forEach(c=>{const o=document.createElement('option');o.value=c.customer_id;o.textContent=`${c.customer_id} – ${c.customer_name}`;pc.appendChild(o);});}
  }catch(e){console.error(e);}
}

function onBankChange(){selBank=document.getElementById('bsf').value;const cur=document.querySelector('.ni.active')?.dataset.view||'dashboard';gv(cur);}

async function gv(view){
  const aV=['dataset','datalab','datastudio','predict','analytics'],saV=['control'];
  if(aV.includes(view)&&!['admin','superadmin'].includes(role))return;
  if(saV.includes(view)&&role!=='superadmin')return;
  document.querySelectorAll('.view').forEach(v=>v.classList.remove('active'));
  document.querySelectorAll('.ni').forEach(n=>n.classList.remove('active'));
  document.getElementById(`view-${view}`)?.classList.add('active');
  document.querySelector(`.ni[data-view="${view}"]`)?.classList.add('active');
  const T={dashboard:'Dashboard',transactions:'Transactions',customers:'Customers',dataset:'Dataset Import',datalab:'Data Lab',datastudio:'Train Model',predict:'ML Predictor',analytics:'Analytics',notifications:'Notifications',control:'Control Panel'};
  document.getElementById('ptitle').textContent=T[view]||view;
  if(view==='dashboard')await loadDash();
  else if(view==='transactions')await loadTx();
  else if(view==='customers')await loadCusts();
  else if(view==='dataset')await loadDatasetView();
  else if(view==='datalab')await loadDataLab();
  else if(view==='datastudio')await loadStudio();
  else if(view==='analytics')await loadAna();
  else if(view==='notifications')await loadNotifs();
  else if(view==='control')await loadSA();
}

// ── Dashboard ──────────────────────────────────────────────────────
async function loadDash(){
  try{const p=selBank?`?bank=${encodeURIComponent(selBank)}`:'';const{data}=await aF(`${API}/stats${p}`);renderKPIs(data);renderCatC(data);renderHrC(data);if(['admin','superadmin'].includes(role))renderBankTiles(data);}catch(e){}
}
function renderKPIs(d){
  const fr=d.fraud_rate||0;
  let cards=[{l:'Total Transactions',v:d.total_transactions?.toLocaleString('en-IN'),c:'ca',i:'📊',s:'All records'},
    {l:'Fraud Detected',v:d.fraud_transactions?.toLocaleString('en-IN'),c:'cd',i:'🚨',s:`${fr}% fraud rate`},
    {l:'Fraud Rate',v:`${fr}%`,c:fr>8?'cd':fr>4?'cw':'cs',i:'📈',s:'ML predictions'},
    {l:'Total Volume',v:inrF(d.total_amount),c:'cs',i:'💰',s:inrFull(d.total_amount)}];
  if(['admin','superadmin'].includes(role)&&d.fraud_amount!=null)cards.push({l:'Fraud Amount',v:inrF(d.fraud_amount),c:'cd',i:'⚠️',s:inrFull(d.fraud_amount)});
  document.getElementById('krow').innerHTML=cards.map(c=>`<div class="kpi glass"><span class="kico">${c.i}</span><div class="klbl">${c.l}</div><div class="kval ${c.c}">${c.v}</div><div class="ksub">${c.s}</div></div>`).join('');
}
function renderCatC(d){const ctx=document.getElementById('catC')?.getContext('2d');if(!ctx)return;if(catC)catC.destroy();const cats=d.by_category||{},lbs=Object.keys(cats);catC=new Chart(ctx,{type:'bar',data:{labels:lbs,datasets:[{label:'Fraud',data:lbs.map(k=>cats[k].fraud),backgroundColor:'rgba(239,68,68,0.65)',borderRadius:3},{label:'Normal',data:lbs.map(k=>cats[k].total-cats[k].fraud),backgroundColor:'rgba(0,212,255,0.15)',borderRadius:3}]},options:{responsive:true,maintainAspectRatio:false,scales:{x:{stacked:true,grid:{color:'rgba(255,255,255,0.03)'},ticks:{color:'#566070',font:{size:9},maxRotation:30}},y:{stacked:true,grid:{color:'rgba(255,255,255,0.03)'},ticks:{color:'#566070',font:{size:9}}}},plugins:{legend:{labels:{color:'#8899aa',font:{size:10},boxWidth:10}}}}});}
function renderHrC(d){const ctx=document.getElementById('hrC')?.getContext('2d');if(!ctx)return;if(hrC)hrC.destroy();const h=d.hourly_distribution||new Array(24).fill(0);hrC=new Chart(ctx,{type:'line',data:{labels:Array.from({length:24},(_,i)=>`${i}h`),datasets:[{label:'Tx',data:h,borderColor:'rgba(0,212,255,0.7)',backgroundColor:'rgba(0,212,255,0.07)',borderWidth:1.5,fill:true,tension:0.4,pointRadius:0}]},options:{responsive:true,maintainAspectRatio:false,scales:{x:{grid:{color:'rgba(255,255,255,0.03)'},ticks:{color:'#566070',font:{size:9},maxTicksLimit:8}},y:{grid:{color:'rgba(255,255,255,0.03)'},ticks:{color:'#566070',font:{size:9}}}},plugins:{legend:{labels:{color:'#8899aa',font:{size:10},boxWidth:10}}}}});}
function renderBankTiles(d){document.getElementById('btiles').innerHTML=Object.entries(d.by_bank||{}).map(([n,b])=>{const r=b.total>0?((b.fraud/b.total)*100).toFixed(1):0;return`<div class="btile glass"><div class="btiname">🏦 ${n}</div><div class="btistat">${b.total.toLocaleString('en-IN')} tx</div><div class="btistat">${inrF(b.amount)} volume</div><div class="btifraud">⚠ ${b.fraud} fraud · ${r}%</div></div>`;}).join('');}

// ── Transactions ───────────────────────────────────────────────────
async function loadTx(){
  const fo=document.getElementById('ftog')?.checked,cf=document.getElementById('cfil')?.value||'';
  let url=`${API}/transactions?`;if(selBank)url+=`bank=${encodeURIComponent(selBank)}&`;if(fo)url+='fraud_only=true&';if(cf)url+=`customer_id=${cf}&`;
  try{const{data}=await aF(url);allTxs=data;renderTx(allTxs);}catch(e){}
}
function filterTx(){const q=document.getElementById('txs').value.toLowerCase();renderTx(allTxs.filter(t=>[t.tx_id,t.customer_name,t.category,t.location,t.bank].some(x=>String(x||'').toLowerCase().includes(q))));}
function renderTx(txs){
  const isA=['admin','superadmin'].includes(role);
  const cols=['TX ID','Customer','Bank','Amount','Category','Location','Time','Status'];if(isA)cols.push('Score');
  document.getElementById('txh').innerHTML=cols.map(c=>`<th>${c}</th>`).join('');
  document.getElementById('txb').innerHTML=!txs.length?`<tr><td colspan="${cols.length}" class="loading">No transactions found.</td></tr>`:
    txs.map(t=>{const fr=t.is_fraud===1;const sc=t.fraud_score!=null?`<span style="color:${t.fraud_score>.7?'#fca5a5':t.fraud_score>.4?'#fcd34d':'#6ee7b7'}">${(t.fraud_score*100).toFixed(1)}%</span>`:'—';
    return`<tr><td class="txcell">${t.tx_id||'—'}</td><td>${t.customer_name||'—'}</td><td style="font-size:.74rem">${t.bank||'—'}</td><td class="acell" style="color:${fr?'#fca5a5':'var(--text)'}">${inrFull(t.amount)}</td><td>${t.category||'—'}</td><td>${t.location||'—'}</td><td style="color:var(--dim);font-size:.72rem">${(t.timestamp||'').slice(0,16)}</td><td><span class="bdg ${fr?'bfr':'bok'}">${fr?'⚠ Fraud':'✓ OK'}</span></td>${isA?`<td>${sc}</td>`:''}</tr>`;}).join('');
}

// ── Customers with search ──────────────────────────────────────────
let custTimer=null;
async function loadCusts(){
  document.getElementById('cdet').classList.add('hidden');
  const q=document.getElementById('cust-search')?.value?.trim()||'';
  if(q){await searchCustomers(q);}
  else{let url=`${API}/customers`;if(selBank)url+=`?bank=${encodeURIComponent(selBank)}`;try{const{data}=await aF(url);renderCusts(data);}catch(e){}}
}
function onCustSearch(){
  clearTimeout(custTimer);
  const q=document.getElementById('cust-search')?.value?.trim()||'';
  if(!q){loadCusts();return;}
  custTimer=setTimeout(()=>searchCustomers(q),350);
}
async function searchCustomers(q){
  try{let url=`${API}/customers/search?q=${encodeURIComponent(q)}`;if(selBank)url+=`&bank=${encodeURIComponent(selBank)}`;const{data}=await aF(url);renderCusts(data);}catch(e){}
}
function renderCusts(cs){
  document.getElementById('cgrid').innerHTML=cs.length===0?'<div class="empty" style="grid-column:1/-1">No customers found.</div>':
    cs.map(c=>`<div class="ccard glass" onclick="loadCustDet('${c.customer_id}')">
      <div class="cchd"><div><div class="ccn">${c.customer_name}</div><div class="ccid">${c.customer_id}</div><div class="ccbank">🏦 ${c.bank}</div></div>
      <span class="bdg b${c.risk_level[0].toLowerCase()}i">${c.risk_level}</span></div>
      <div class="ccst"><div class="ccs"><div class="ccsl">Transactions</div><div class="ccsv">${c.tx_count}</div></div>
      <div class="ccs"><div class="ccsl">Fraud</div><div class="ccsv" style="color:${c.fraud_count>0?'var(--danger)':'var(--success)'}">${c.fraud_count}</div></div>
      <div class="ccs"><div class="ccsl">Rate</div><div class="ccsv" style="color:${c.fraud_rate>8?'var(--danger)':c.fraud_rate>4?'var(--warn)':'var(--success)'}">${c.fraud_rate}%</div></div>
      <div class="ccs"><div class="ccsl">Spent</div><div class="ccsv">${inrF(c.total_spent)}</div></div></div>
      <div class="rbar r${c.risk_level[0]}"></div></div>`).join('');
}
async function loadCustDet(cid){
  const p=document.getElementById('cdet');p.classList.remove('hidden');p.innerHTML='<div class="loading">Loading…</div>';p.scrollIntoView({behavior:'smooth',block:'start'});
  try{const{data:d}=await aF(`${API}/customer/${cid}/profile`);
    const rc=d.risk_level==='HIGH'?'var(--danger)':d.risk_level==='MEDIUM'?'var(--warn)':'var(--success)';const isA=['admin','superadmin'].includes(role);
    p.innerHTML=`<div class="dethd"><div><div class="detttl">${d.name} <span class="bdg b${d.risk_level[0].toLowerCase()}i" style="margin-left:8px">${d.risk_level} RISK</span></div>
    <div style="color:var(--dim);font-size:.74rem;margin-top:4px">🏦 ${d.bank} · ${d.customer_id}</div></div>
    <button class="btn-s glass-btn sm" onclick="document.getElementById('cdet').classList.add('hidden')">✕ Close</button></div>
    <div class="detst"><div class="detss"><div class="detsl">Transactions</div><div class="detsv" style="color:var(--accent)">${d.stats.tx_count}</div></div>
    <div class="detss"><div class="detsl">Fraud Count</div><div class="detsv" style="color:${rc}">${d.stats.fraud_count}</div></div>
    <div class="detss"><div class="detsl">Avg Amount</div><div class="detsv">${inrF(d.stats.mean_amount||0)}</div></div>
    <div class="detss"><div class="detsl">Total Spent</div><div class="detsv" style="color:var(--success)">${inrF(d.stats.total_spent||0)}</div></div></div>
    <div style="font-size:.7rem;color:var(--dim);text-transform:uppercase;letter-spacing:.5px;margin-bottom:7px">Recent Transactions</div>
    <div class="tshell" style="max-height:260px;overflow-y:auto"><table class="dt"><thead><tr><th>TX ID</th><th>Amount</th><th>Category</th><th>Location</th><th>Time</th><th>Status</th>${isA?'<th>Score</th>':''}</tr></thead>
    <tbody>${(d.recent_transactions||[]).map(t=>`<tr><td class="txcell">${t.tx_id||'—'}</td><td class="acell" style="color:${t.is_fraud?'#fca5a5':'var(--text)'}">${inrFull(t.amount)}</td><td>${t.category||'—'}</td><td>${t.location||'—'}</td><td style="color:var(--dim);font-size:.72rem">${(t.timestamp||'').slice(0,16)}</td><td><span class="bdg ${t.is_fraud?'bfr':'bok'}">${t.is_fraud?'⚠ Fraud':'✓ OK'}</span></td>${isA&&t.fraud_score!=null?`<td style="font-size:.72rem;color:${t.fraud_score>.7?'#fca5a5':t.fraud_score>.4?'#fcd34d':'#6ee7b7'}">${(t.fraud_score*100).toFixed(1)}%</td>`:(isA?'<td>—</td>':'')}</tr>`).join('')}</tbody></table></div>`;
  }catch(e){p.innerHTML='<div class="loading">Failed.</div>';}
}

// ── Dataset Import ─────────────────────────────────────────────────
async function loadDatasetView(){await Promise.all([loadDbStats(),loadBankManagement()]);}
function onCsvSelect(e){csvFile=e.target.files[0];if(!csvFile)return;document.getElementById('csv-badge').classList.remove('hidden');document.getElementById('csv-badge').textContent=`📄 ${csvFile.name} (${(csvFile.size/1024/1024).toFixed(2)} MB)`;document.getElementById('csv-import-btn').disabled=false;document.getElementById('ds-mapping').classList.add('hidden');}
function handleCsvDrop(e){e.preventDefault();const f=e.dataTransfer.files[0];if(!f)return;csvFile=f;document.getElementById('csv-badge').classList.remove('hidden');document.getElementById('csv-badge').textContent=`📄 ${f.name}`;document.getElementById('csv-import-btn').disabled=false;}
async function previewCsv(){
  if(!csvFile){showE('ds-err','Select a file first.');return;}
  const fd=new FormData();fd.append('file',csvFile);
  try{const res=await fetch(`${API}/data/preview-columns`,{method:'POST',headers:{'Authorization':`Bearer ${token}`},body:fd});const d=await res.json();if(!res.ok){showE('ds-err',d.error||'Preview failed');return;}renderCsvPreview(d);}catch(e){showE('ds-err','Preview failed.');}
}
function renderCsvPreview(d){
  const mp=document.getElementById('ds-mapping');mp.classList.remove('hidden');
  const det=d.detected_mapping||{};
  document.getElementById('col-map-grid').innerHTML=Object.entries(det).map(([c,m])=>`<div class="cmrow"><span class="cmname">${c.length>16?c.slice(0,16)+'…':c}</span><span class="cmval ${m!=='?'?'found':'nope'}">${m!=='?'?'→'+m:'—'}</span></div>`).join('');
  const ss=document.getElementById('sample-scroll');
  if(d.sample?.length){const keys=Object.keys(d.sample[0]||{}).slice(0,7);ss.innerHTML=`<table class="stbl"><thead><tr>${keys.map(k=>`<th>${k}</th>`).join('')}</tr></thead><tbody>${d.sample.map(r=>`<tr>${Object.values(r).slice(0,7).map(x=>`<td>${String(x).slice(0,20)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;}
}
async function importCsv(){
  if(!csvFile){showE('ds-err','Select a file.');return;}
  const btn=document.getElementById('csv-import-btn');btn.textContent='⏳ Importing…';btn.disabled=true;
  const fd=new FormData();fd.append('file',csvFile);fd.append('datalab','true');
  try{const res=await fetch(`${API}/dataset/upload`,{method:'POST',headers:{'Authorization':`Bearer ${token}`},body:fd});const d=await res.json();
    if(!res.ok){showE('ds-err',d.error||'Import failed');btn.textContent='⚡ Import & Analyse → DataLab';btn.disabled=false;return;}
    document.getElementById('import-result-card').classList.remove('hidden');
    document.getElementById('import-result').innerHTML=`<div class="import-result-box">
      <div class="irb"><div class="irbl">Rows Imported</div><div class="irbv" style="color:var(--accent)">${d.rows_imported?.toLocaleString('en-IN')}</div></div>
      <div class="irb"><div class="irbl">Fraud Detected</div><div class="irbv" style="color:var(--danger)">${d.fraud_detected}</div></div>
      <div class="irb"><div class="irbl">Fraud Rate</div><div class="irbv" style="color:var(--warn)">${d.fraud_rate}%</div></div>
      <div class="irb"><div class="irbl">Total in DB</div><div class="irbv" style="color:var(--success)">${d.total_transactions?.toLocaleString('en-IN')}</div></div></div>
    <div class="ok-box" style="margin-top:10px">✅ ${d.message} Saved to Data Lab permanently.</div>`;
    showOk('ds-ok','✅ Import complete! Check the Data Lab tab.');
    loadDbStats();await loadBanksAndCustomers();
    btn.textContent='⚡ Import & Analyse → DataLab';btn.disabled=false;
  }catch(e){showE('ds-err','Import failed.');btn.textContent='⚡ Import & Analyse → DataLab';btn.disabled=false;}
}
async function loadDbStats(){
  try{const{data}=await aF(`${API}/dataset/stats`);
    document.getElementById('db-stats').innerHTML=`<div class="db-stat-row"><span class="db-sk">Total Transactions</span><span class="db-sv" style="color:var(--accent)">${data.total?.toLocaleString('en-IN')}</span></div>
    <div class="db-stat-row"><span class="db-sk">Fraud Records</span><span class="db-sv" style="color:var(--danger)">${data.fraud?.toLocaleString('en-IN')}</span></div>
    <div class="db-stat-row"><span class="db-sk">Fraud Rate</span><span class="db-sv" style="color:var(--warn)">${data.total>0?((data.fraud/data.total)*100).toFixed(2):0}%</span></div>
    <div class="db-stat-row"><span class="db-sk">Banks in DB</span><span class="db-sv">${(data.banks||[]).length}</span></div>`;}catch(e){}
}
async function loadBankManagement(){
  try{const{data}=await aF(`${API}/banks`);const unique=[...new Set(data)].sort();
    document.getElementById('bank-list-manage').innerHTML=`<div style="margin-top:8px;max-height:180px;overflow-y:auto;">${unique.map(b=>`<div class="bank-item"><span>${b}</span>${role==='superadmin'?`<button class="bank-del-btn" onclick="deleteBank('${b.replace(/'/g,"\\'")}')">✕</button>`:''}</div>`).join('')}</div>`;}catch(e){}
}
async function searchBanks(){const q=v('bank-q');if(!q)return;const el=document.getElementById('bank-results');el.classList.remove('hidden');el.innerHTML='<div style="padding:8px 12px;font-size:.78rem;color:var(--dim)">Searching…</div>';try{const{data}=await aF(`${API}/banks/search?q=${encodeURIComponent(q)}`);if(!data.length){el.innerHTML='<div style="padding:8px 12px;font-size:.78rem;color:var(--dim)">No results.</div>';return;}el.innerHTML=data.map(b=>`<div class="bank-result-item" onclick="addBankFromSearch('${b.replace(/'/g,"\\'")}')">+ ${b}</div>`).join('');}catch(e){}}
async function addBankFromSearch(name){document.getElementById('bank-results').classList.add('hidden');await addBankToList(name);}
async function addBankManual(){const name=v('bank-manual');if(!name)return;await addBankToList(name);document.getElementById('bank-manual').value='';}
async function addBankToList(name){try{await aF(`${API}/banks/add`,{method:'POST',body:JSON.stringify({name})});await loadBankManagement();await loadBanksAndCustomers();}catch(e){}}
async function deleteBank(name){if(!confirm(`Remove "${name}"?`))return;try{await aF(`${API}/banks/delete`,{method:'POST',body:JSON.stringify({name})});await loadBankManagement();await loadBanksAndCustomers();}catch(e){}}

// ── DataLab — delete does NOT logout ──────────────────────────────
async function loadDataLab(){
  try{const{data}=await aF(`${API}/datalab`);renderDataLab(data);}catch(e){}
}
function renderDataLab(entries){
  const el=document.getElementById('datalab-list');
  if(!entries.length){el.innerHTML='<div class="glass" style="padding:28px;text-align:center;color:var(--dim)">No datasets yet. Import a CSV from the Dataset Import tab.</div>';return;}
  el.innerHTML=entries.map(e=>`<div class="dl-item">
    <div class="dl-hd"><div><div class="dl-name">📄 ${e.source_file||'Unknown'}</div><div class="dl-meta">By ${e.uploaded_by||'—'} · ${e.uploaded_at||'—'} · Model: ${e.model_used||'—'}</div></div>
    <span class="bdg ${e.fraud_detected>0?'bfr':'bok'}">${e.fraud_rate}% fraud</span></div>
    <div class="dl-stats">
      <div class="dl-stat"><div class="dl-sl">Rows</div><div class="dl-sv" style="color:var(--accent)">${e.rows_imported?.toLocaleString('en-IN')}</div></div>
      <div class="dl-stat"><div class="dl-sl">Fraud</div><div class="dl-sv" style="color:var(--danger)">${e.fraud_detected}</div></div>
      <div class="dl-stat"><div class="dl-sl">Fraud %</div><div class="dl-sv" style="color:var(--warn)">${e.fraud_rate}%</div></div>
      <div class="dl-stat"><div class="dl-sl">Columns</div><div class="dl-sv">${(e.columns_detected||[]).length}</div></div></div>
    <div class="dl-cols"><strong>Columns:</strong> ${(e.columns_detected||[]).slice(0,12).join(', ')}${(e.columns_detected||[]).length>12?'…':''}</div>
    <div class="dl-actions">
      <button class="btn-s glass-btn" onclick="viewDlDetail(${JSON.stringify(e).replace(/"/g,'&quot;')})">🔍 View Sample</button>
      <button class="btn-r glass-btn" onclick="deleteDl('${e.id}')">🗑 Delete</button></div>
  </div>`).join('');
}
function viewDlDetail(e){
  document.getElementById('dlmodal-title').textContent=`📄 ${e.source_file}`;
  const rows=e.sample_rows||[];const cols=rows.length?Object.keys(rows[0]).slice(0,8):[];
  document.getElementById('dlmodal-content').innerHTML=`
    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:16px">
      <div class="dl-stat"><div class="dl-sl">Rows</div><div class="dl-sv" style="color:var(--accent)">${e.rows_imported?.toLocaleString('en-IN')}</div></div>
      <div class="dl-stat"><div class="dl-sl">Fraud</div><div class="dl-sv" style="color:var(--danger)">${e.fraud_detected}</div></div>
      <div class="dl-stat"><div class="dl-sl">Rate</div><div class="dl-sv" style="color:var(--warn)">${e.fraud_rate}%</div></div>
      <div class="dl-stat"><div class="dl-sl">Model</div><div class="dl-sv" style="font-size:.72rem">${e.model_used||'—'}</div></div></div>
    <div style="font-size:.72rem;color:var(--dim);margin-bottom:8px"><strong>Columns:</strong> ${(e.columns_detected||[]).join(', ')}</div>
    ${rows.length?`<div style="overflow-x:auto;max-height:300px"><table class="dl-sample-tbl"><thead><tr>${cols.map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.slice(0,10).map(r=>`<tr>${cols.map(c=>`<td>${String(r[c]||'—').slice(0,25)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:'<div class="empty">No sample data.</div>'}`;
  document.getElementById('dlmodal').classList.remove('hidden');
}
function closeDlModal(){document.getElementById('dlmodal').classList.add('hidden');}

// FIX: Delete without causing logout - catch error locally, don't propagate
async function deleteDl(id){
  if(!confirm('Delete this DataLab entry?\n(Transaction data stays in the database.)'))return;
  try{
    const res=await fetch(`${API}/datalab/delete`,{method:'POST',headers:{'Authorization':`Bearer ${token}`,'Content-Type':'application/json'},body:JSON.stringify({id})});
    const d=await res.json();
    if(res.ok&&d.ok){
      // Re-render in place without navigating
      await loadDataLab();
    } else {
      alert('Delete failed: '+(d.error||'Unknown error'));
    }
  }catch(e){
    console.error('DataLab delete error:',e);
    alert('Network error during delete.');
  }
}

// ── Train Model ────────────────────────────────────────────────────
async function loadStudio(){await Promise.all([loadModelCards(),loadMinfo(),loadSuggs(),loadThist()]);}
async function loadModelCards(){
  try{const{data:models}=await aF(`${API}/train/models`);
    const h={GradientBoosting:{b:'mc-best',t:'Best accuracy'},XGBoost:{b:'mc-best',t:'Best for fraud'},LightGBM:{b:'mc-fast',t:'Fastest'},RandomForest:{b:'',t:''},LogisticRegression:{b:'mc-fast',t:'Baseline'}};
    document.getElementById('model-cards').innerHTML=Object.entries(models).map(([key,m])=>{const hh=h[key]||{};return`<div class="model-card ${selectedModel===key?'selected':''}" onclick="selectModel('${key}')"><div class="mc-radio"></div><div><div class="mc-name">${m.label}</div><div class="mc-desc">${m.desc}</div></div>${hh.b?`<span class="mc-badge ${hh.b}">${hh.t}</span>`:''}</div>`;}).join('');}catch(e){}
}
function selectModel(name){selectedModel=name;loadModelCards();}
function setSrc(t){document.querySelectorAll('.stab').forEach((b,i)=>b.classList.toggle('active',['kaggle','url','upload'][i]===t));document.querySelectorAll('.sp').forEach(p=>p.classList.remove('active'));document.getElementById(`sp-${t}`)?.classList.add('active');}
async function loadMinfo(){try{const{data:d}=await aF(`${API}/model/info`);const l=d.last_trained;document.getElementById('minfo').innerHTML=`<div style="display:flex;flex-direction:column;gap:3px">${mr('Status',`<span style="color:${d.model_loaded?'var(--success)':'var(--warn)'}">${d.model_loaded?'✅ Loaded':'⚠ Not loaded'}</span>`)}${mr('Model',d.model_name||d.model_type||'—')}${mr('DB Records',d.total_transactions?.toLocaleString('en-IN')||'—')}${l?mr('AUC-ROC',`<span style="color:var(--success)">${l.metrics?.auc_roc}</span>`):''}${l?mr('Trained',`<span style="font-size:.68rem">${l.timestamp}</span>`):''}` +`</div>`;}catch(e){}}
const mr=(l,v)=>`<div style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid rgba(255,255,255,0.04);font-size:.76rem"><span style="color:var(--dim)">${l}</span><span class="mono">${v}</span></div>`;
async function loadSuggs(){try{const{data}=await aF(`${API}/data/suggestions`);document.getElementById('sugglist').innerHTML=data.map(s=>`<div class="sugg-item" onclick='useSugg(${JSON.stringify(s).replace(/"/g,"&quot;")})'><div class="si-hd"><span class="si-n">${s.name}</span><div style="display:flex;gap:4px"><span class="si-r">${s.rows}</span></div></div><div class="si-d">${s.desc}</div><div class="si-tags">${(s.tags||[]).map(t=>`<span class="sitag">${t}</span>`).join('')}</div></div>`).join('');}catch(e){}}
function useSugg(s){if(s.source==='kaggle'){setSrc('kaggle');document.getElementById('ks').value=s.slug||'';}else{setSrc('url');document.getElementById('ui').value=s.url||'';}}
function showPrev(d){const det=d.detected_mapping||{};const mapped=Object.entries(det).filter(([,v])=>v!=='?');document.getElementById('prevcontent').innerHTML=`<div class="pmeta"><span class="pbadge">${(d.rows||0).toLocaleString('en-IN')} rows</span><span class="pbadge">${(d.columns||[]).length} cols</span><span class="pbadge" style="color:var(--success)">${mapped.length} mapped</span></div><div class="cgrd">${Object.entries(det).map(([c,m])=>`<div class="crow"><span class="crn">${c.length>15?c.slice(0,15)+'…':c}</span><span class="crm ${m!=='?'?'found':'nope'}">${m!=='?'?'→'+m:'→ auto'}</span></div>`).join('')}</div>${d.sample?.length?`<div class="swrap"><table class="stb"><thead><tr>${Object.keys(d.sample[0]||{}).slice(0,7).map(k=>`<th>${k}</th>`).join('')}</tr></thead><tbody>${d.sample.map(r=>`<tr>${Object.values(r).slice(0,7).map(x=>`<td>${String(x).slice(0,18)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:''}`;}
async function prevKaggle(){document.getElementById('prevcontent').innerHTML=`<div class="prev-ph"><div style="font-size:1.4rem">🏆</div><p>Any Kaggle dataset structure is auto-detected.</p></div>`;}
async function prevURL(){const url=v('ui');if(!url)return;document.getElementById('prevcontent').innerHTML='<div class="loading">Fetching…</div>';try{const{res,data}=await aF(`${API}/data/preview-url`,{method:'POST',body:JSON.stringify({url})});if(!res.ok)throw new Error(data.error);showPrev(data);}catch(e){document.getElementById('prevcontent').innerHTML=`<div class="loading" style="color:var(--danger)">❌ ${e.message}</div>`;}}
async function prevUpload(){if(!tFile)return;document.getElementById('prevcontent').innerHTML='<div class="loading">Parsing…</div>';const fd=new FormData();fd.append('file',tFile);try{const res=await fetch(`${API}/data/preview-columns`,{method:'POST',headers:{'Authorization':`Bearer ${token}`},body:fd});const d=await res.json();if(!res.ok)throw new Error(d.error);showPrev(d);}catch(e){document.getElementById('prevcontent').innerHTML=`<div class="loading" style="color:var(--danger)">❌ ${e.message}</div>`;}}
function onTFile(e){tFile=e.target.files[0];if(!tFile)return;document.getElementById('tfbadge').classList.remove('hidden');document.getElementById('tfbadge').textContent=`📄 ${tFile.name}`;}
function handleTDrop(e){e.preventDefault();const f=e.dataTransfer.files[0];if(!f)return;tFile=f;document.getElementById('tfbadge').classList.remove('hidden');document.getElementById('tfbadge').textContent=`📄 ${f.name}`;}
function startTrainUI(){const b=document.getElementById('tbadge');b.textContent='TRAINING';b.className='tbadge running';document.getElementById('clog').innerHTML='';document.getElementById('tresult').classList.add('hidden');}
function appendLog(l){const log=document.getElementById('clog');const d=document.createElement('div');d.className='cl';if(l.includes('✅'))d.className='cl ok';else if(l.includes('❌'))d.className='cl err';else if(l.includes('Train')||l.includes('Fit')||l.includes('Engin'))d.className='cl info';d.textContent=l;log.appendChild(d);log.scrollTop=log.scrollHeight;}
function finishTrain(result,error){const b=document.getElementById('tbadge');const p=document.getElementById('tresult');if(result){b.textContent='DONE';b.className='tbadge done';p.className='tresult trsucc';const imp=result.feature_importances||{};const mi=Math.max(...Object.values(imp),0.001);p.innerHTML=`<div class="trttl" style="color:var(--success)">✅ ${result.model_label||result.model_name} Complete</div><div class="mgrid">${[['Accuracy',(result.accuracy*100).toFixed(1)+'%'],['AUC-ROC',result.auc_roc],['F1',result.f1],['Precision',result.precision],['Recall',result.recall],['Fraud %',result.fraud_rate+'%']].map(([l,v])=>`<div class="met"><div class="metl">${l}</div><div class="metv">${v}</div></div>`).join('')}</div><div class="fittl">Feature Importances (${result.n_features} features)</div>${Object.entries(imp).map(([k,v])=>`<div class="firow"><span class="finame">${k}</span><div class="fibar"><div class="fifill" style="width:${(v/mi*100).toFixed(0)}%"></div></div><span class="fipct">${(v*100).toFixed(1)}%</span></div>`).join('')}`;p.classList.remove('hidden');loadMinfo();loadThist();loadBanksAndCustomers();}else{b.textContent='FAILED';b.className='tbadge err';p.className='tresult trerr';p.innerHTML=`<div class="trttl" style="color:var(--danger)">❌ Failed</div><p style="font-size:.78rem;color:var(--dim);margin-top:5px">${error||'Unknown'}</p>`;p.classList.remove('hidden');}}
function startSSE(){if(trainSSE){trainSSE.close();trainSSE=null;}trainSSE=new EventSource(`${API}/train/stream`);trainSSE.onmessage=e=>{const d=JSON.parse(e.data);if(d.log)appendLog(d.log);if(d.done){finishTrain(d.result,d.error);trainSSE.close();trainSSE=null;}};trainSSE.onerror=()=>{trainSSE.close();trainSSE=null;};}
async function trainKaggle(){const s=v('ks'),u=v('ku'),k=v('kk');if(!s||!u||!k){alert('Fill in all Kaggle fields.');return;}startTrainUI();try{const{res,data}=await aF(`${API}/train/kaggle`,{method:'POST',body:JSON.stringify({dataset:s,username:u,api_key:k,model:selectedModel})});if(!res.ok){appendLog(`❌ ${data.error}`);finishTrain(null,data.error);return;}startSSE();}catch(e){finishTrain(null,e.message);}}
async function trainURL(){const url=v('ui');if(!url){alert('Enter URL');return;}startTrainUI();try{const{res,data}=await aF(`${API}/train/url`,{method:'POST',body:JSON.stringify({url,model:selectedModel})});if(!res.ok){appendLog(`❌ ${data.error}`);finishTrain(null,data.error);return;}startSSE();}catch(e){finishTrain(null,e.message);}}
async function trainUpload(){if(!tFile){alert('Select file');return;}startTrainUI();const fd=new FormData();fd.append('file',tFile);fd.append('model',selectedModel);try{const res=await fetch(`${API}/train/upload`,{method:'POST',headers:{'Authorization':`Bearer ${token}`},body:fd});const d=await res.json();if(!res.ok){appendLog(`❌ ${d.error}`);finishTrain(null,d.error);return;}startSSE();}catch(e){finishTrain(null,e.message);}}
async function loadThist(){try{const{data}=await aF(`${API}/train/history`);const el=document.getElementById('thist');if(!data.length){el.innerHTML='<div class="empty">No history.</div>';return;}el.innerHTML=data.map(h=>`<div class="hist-item"><div class="hi-hd"><span class="hi-s">${h.metrics?.model_label||h.source||'?'}</span><span class="hi-t">${h.timestamp||''}</span></div><div class="hi-m"><span class="hm">AUC:<span>${h.metrics?.auc_roc||'—'}</span></span><span class="hm">F1:<span>${h.metrics?.f1||'—'}</span></span><span class="hm">Feats:<span>${h.metrics?.n_features||'—'}</span></span></div></div>`).join('');}catch(e){}}

// ── Predictor ──────────────────────────────────────────────────────
async function runPredict(){
  const payload={customer_id:document.getElementById('pc')?.value||'C001',amount:parseFloat(document.getElementById('pa').value)||0,category:document.getElementById('pcat')?.value||'groceries',hour:parseInt(document.getElementById('ph').value)||12,day_of_week:parseInt(document.getElementById('pd')?.value)||0,location:v('pl')||'Mumbai'};
  const box=document.getElementById('pbox');box.innerHTML='<div class="loading">⚡ Analysing…</div>';
  try{const{res,data}=await aF(`${API}/predict`,{method:'POST',body:JSON.stringify(payload)});
    if(!res.ok){box.innerHTML=`<div class="prev-ph"><p style="color:var(--danger)">❌ ${data.error}</p></div>`;return;}
    const prob=data.fraud_probability,pct=Math.round(prob*100),risk=data.risk_level;
    const col=risk==='HIGH'?'#ef4444':risk==='MEDIUM'?'#f59e0b':'#10b981';
    const circ=2*Math.PI*50,off=circ-(pct/100)*circ;const f=data.features||{};
    box.innerHTML=`<div style="width:100%"><div class="pring"><svg viewBox="0 0 120 120" width="125" height="125"><circle class="rbg" cx="60" cy="60" r="50"/><circle class="rfill" cx="60" cy="60" r="50" stroke="${col}" stroke-dasharray="${circ}" stroke-dashoffset="${off}"/></svg><div class="rtxt"><span class="rpct" style="color:${col}">${pct}%</span><span class="rlbl">Fraud Prob</span></div></div>
    <div class="pverdict pv${risk[0]}"><div class="pvtitle">${risk==='HIGH'?'🚨 HIGH FRAUD RISK':risk==='MEDIUM'?'⚠️ MEDIUM RISK':'✅ LOW RISK'}</div><div class="pvsub">${data.is_fraud?'FRAUDULENT':'LEGITIMATE'}</div></div>
    <div class="pfeats"><div class="pf"><div class="pfl">Amount Z-Score</div><div class="pfv" style="color:${Math.abs(f.amount_zscore||0)>2?'var(--danger)':'var(--text)'}">${(f.amount_zscore||0).toFixed(2)}σ</div></div>
    <div class="pf"><div class="pfl">Night Tx</div><div class="pfv" style="color:${f.is_night?'var(--warn)':'var(--success)'}">${f.is_night?'Yes ⚠':'No ✓'}</div></div>
    <div class="pf"><div class="pfl">Amount</div><div class="pfv">${inrFull(f.amount||0)}</div></div>
    <div class="pf"><div class="pfl">Balance Diff</div><div class="pfv">${(f.balance_diff||0).toFixed(2)}</div></div></div></div>`;
  }catch(e){box.innerHTML='<div class="prev-ph"><p>Prediction failed.</p></div>';}
}

// ── Analytics ──────────────────────────────────────────────────────
async function loadAna(){
  try{const p=selBank?`?bank=${encodeURIComponent(selBank)}`:'';const{data}=await aF(`${API}/stats${p}`);
    document.getElementById('risklist').innerHTML=(data.customer_risk||[]).sort((a,b)=>b.fraud_count-a.fraud_count).map(c=>`<div class="rrow"><span class="bdg b${c.risk[0].toLowerCase()}i">${c.risk}</span><span class="rname">${c.name}</span><span class="rcnt">${c.fraud_count}/${c.tx_count}</span></div>`).join('');
    document.getElementById('banksum').innerHTML=Object.entries(data.by_bank||{}).map(([n,b])=>{const r=b.total>0?((b.fraud/b.total)*100).toFixed(1):0;return`<div class="brow"><div><div class="brn">${n}</div><div class="brs">${b.total.toLocaleString('en-IN')} tx · ${inrF(b.amount)}</div></div><div class="brr" style="color:${r>8?'var(--danger)':r>4?'var(--warn)':'var(--success)'}">${r}%</div></div>`;}).join('');
    const ctx=document.getElementById('fcatC')?.getContext('2d');if(ctx){if(fcatC)fcatC.destroy();const cats=data.by_category||{},lbs=Object.keys(cats),rates=lbs.map(k=>cats[k].total>0?((cats[k].fraud/cats[k].total)*100).toFixed(1):0);fcatC=new Chart(ctx,{type:'bar',data:{labels:lbs,datasets:[{label:'Fraud %',data:rates,backgroundColor:rates.map(r=>r>8?'rgba(239,68,68,0.62)':r>4?'rgba(245,158,11,0.58)':'rgba(16,185,129,0.48)'),borderRadius:4}]},options:{responsive:true,maintainAspectRatio:false,scales:{x:{grid:{color:'rgba(255,255,255,0.03)'},ticks:{color:'#566070',font:{size:9},maxRotation:30}},y:{grid:{color:'rgba(255,255,255,0.03)'},ticks:{color:'#566070',font:{size:9},callback:v=>v+'%'}}},plugins:{legend:{labels:{color:'#8899aa',font:{size:10}}}}}});}
  }catch(e){}
}

// ── Notifications ──────────────────────────────────────────────────
function pollNotifs(){const poll=async()=>{try{const{data}=await aF(`${API}/notifications/unread-count`);document.getElementById('notif-dot')?.classList.toggle('hidden',data.count===0);}catch(e){}};poll();setInterval(poll,15000);}
async function loadNotifs(){try{const{data}=await aF(`${API}/notifications`);renderNotifs(data);}catch(e){}}
function renderNotifs(notifs){
  const el=document.getElementById('notif-list');
  if(!notifs.length){el.innerHTML='<div class="empty">No notifications. All caught up! ✅</div>';return;}
  const icons={success:'✅',error:'❌',warning:'⚠️',info:'ℹ️'};
  el.innerHTML=notifs.map(n=>`<div class="nitem ${n.read?'':'unread'} ${n.type||'info'}" id="notif-${n.id}">
    <div class="nicon">${icons[n.type]||'🔔'}</div>
    <div class="nbody"><div class="nttl">${n.title}</div><div class="ntxt">${n.body}</div><div class="nts">${n.ts}</div></div>
    <button class="n-dismiss" onclick="dismissNotif('${n.id}')" title="Dismiss">✕</button>
  </div>`).join('');
}
async function dismissNotif(id){
  const el=document.getElementById(`notif-${id}`);
  if(el){el.style.opacity='0';el.style.transition='opacity .2s';setTimeout(()=>el.remove(),200);}
  await aF(`${API}/notifications/read`,{method:'POST',body:JSON.stringify({id})});
  const{data}=await aF(`${API}/notifications/unread-count`);
  document.getElementById('notif-dot')?.classList.toggle('hidden',data.count===0);
}
async function markAllRead(){await aF(`${API}/notifications/read`,{method:'POST'});await loadNotifs();document.getElementById('notif-dot')?.classList.add('hidden');}

// ── Super Admin ────────────────────────────────────────────────────
async function loadSA(){await Promise.all([loadAutoMode(),loadPending(),loadAdmins(),loadUsers(),loadRejected()]);}
async function loadAutoMode(){try{const{data}=await aF(`${API}/superadmin/auto-approve`);updateModeUI(data.auto_approve);}catch(e){}}
function updateModeUI(isAuto){document.getElementById('mode-manual').className='mode-btn'+(isAuto?'':' active-manual');document.getElementById('mode-auto').className='mode-btn'+(isAuto?' active-auto':'');const ms=document.getElementById('mode-status');ms.className=`mode-status ${isAuto?'auto':'manual'}`;ms.textContent=isAuto?'⚡ Auto-approve ON — Requests are approved instantly.':'🔍 Manual Review — You must approve each request individually.';}
async function setAutoApprove(en){try{const{data}=await aF(`${API}/superadmin/auto-approve`,{method:'POST',body:JSON.stringify({enabled:en})});updateModeUI(data.auto_approve);}catch(e){}}
function toggleEmailCfg(){document.getElementById('email-cfg-panel').classList.toggle('hidden');}
async function setPreset(p){
  try{const{data}=await aF(`${API}/email/presets`);const pr=data[p];if(!pr)return;
    document.getElementById('smtp-host').value=pr.smtp_host;
    document.getElementById('smtp-port').value=pr.smtp_port;
    document.getElementById('smtp-ssl').checked=pr.use_ssl||false;
    const note=document.getElementById('email-note');if(note){note.textContent=pr.note||'';note.classList.remove('hidden');}
  }catch(e){}
}
async function saveEmailCfg(doTest){
  const cfg={smtp_host:v('smtp-host'),smtp_port:parseInt(document.getElementById('smtp-port').value)||587,smtp_user:v('smtp-user'),smtp_password:v('smtp-pass'),sender_name:v('smtp-name'),sender_email:v('smtp-from'),use_ssl:document.getElementById('smtp-ssl').checked,enabled:document.getElementById('smtp-enabled').checked,test:doTest};
  try{const{res,data}=await aF(`${API}/email/config`,{method:'POST',body:JSON.stringify(cfg)});const er=document.getElementById('email-result');er.classList.remove('hidden');if(doTest){er.className=data.test_ok?'ok-box':'err-box';er.textContent=data.test_ok?`✅ ${data.test_msg}`:`❌ ${data.test_msg}`;}else{er.className='ok-box';er.textContent='✅ Email configuration saved.';}}catch(e){}
}
async function loadTOTPSetup(){
  const panel=document.getElementById('totp-setup-panel');
  panel.classList.remove('hidden');
  try{const{data}=await aF(`${API}/superadmin/totp-setup`);
    document.getElementById('totp-setup-content').innerHTML=`
      <div style="margin-bottom:12px"><strong style="color:var(--accent)">Secret Key:</strong> <span class="mono" style="color:var(--warn);font-size:1rem;letter-spacing:2px">${data.secret}</span></div>
      <div style="font-size:.78rem;color:var(--dim);margin-bottom:10px"><strong>Current code:</strong> <span class="mono" style="color:var(--success);font-size:1.1rem">${data.current}</span></div>
      <ol style="font-size:.78rem;color:var(--dim);padding-left:18px;line-height:2">${(data.steps||[]).map(s=>`<li>${s}</li>`).join('')}</ol>`;
  }catch(e){document.getElementById('totp-setup-content').innerHTML='<div class="loading">Failed to load.</div>';}
}
async function loadPending(){
  try{const{data}=await aF(`${API}/superadmin/pending`);const el=document.getElementById('pendlist');
    if(!data.length){el.innerHTML='<div class="empty">No pending requests 🎉</div>';return;}
    el.innerHTML=data.map(p=>`<div class="pcard"><div class="pchd"><div><div class="pcn">${p.name}</div><div class="pcm">@${p.username} · ${p.email}</div></div><span class="bdg bme">PENDING</span></div>
      <div class="pcdet"><div class="pcd"><div class="pcdl">Bank</div><div class="pcdv">🏦 ${p.bank||'—'}</div></div><div class="pcd"><div class="pcdl">Employee ID</div><div class="pcdv">${p.employee_id||'—'}</div></div><div class="pcd"><div class="pcdl">Designation</div><div class="pcdv">${p.designation||'—'}</div></div><div class="pcd"><div class="pcdl">Applied</div><div class="pcdv" style="font-size:.68rem">${(p.created_at||'').slice(0,10)}</div></div><div class="pcd"><div class="pcdl">Username</div><div class="pcdv" style="font-family:monospace">@${p.username}</div></div><div class="pcd"><div class="pcdl">Email</div><div class="pcdv" style="font-size:.68rem">${p.email||'—'}</div></div></div>
      <div class="pcact"><button class="btn-app" onclick="openApprove('${p.username}','${p.name}','${p.bank||''}')">✅ Approve</button><button class="btn-rej" onclick="openReject('${p.username}','${p.name}')">❌ Reject</button></div></div>`).join('');
  }catch(e){}
}
async function loadAdmins(){
  try{const{data}=await aF(`${API}/superadmin/admins`);const el=document.getElementById('adminlist');
    if(!data.length){el.innerHTML='<div class="empty">No active admins yet.</div>';return;}
    el.innerHTML=data.map(a=>`<div class="adrow"><div><div class="adrn">${a.name} <span style="font-size:.68rem;color:var(--dim)">@${a.username}</span></div><div class="adrm">🏦 ${a.bank||'—'} · ${a.designation||'—'} · ${a.employee_id||'—'}</div><div class="adrm" style="margin-top:2px">📧 ${a.email||'—'}</div></div><div class="adract"><button class="btn-del" onclick="delUser('${a.username}')">🗑</button></div></div>`).join('');
  }catch(e){}
}
async function loadUsers(){
  try{const{data}=await aF(`${API}/superadmin/users`);const el=document.getElementById('userlist');
    if(!data.length){el.innerHTML='<div class="empty">No customers yet.</div>';return;}
    el.innerHTML=data.map(u=>`<div class="urow"><div><div class="urn">${u.name} <span style="font-size:.68rem;color:var(--dim)">@${u.username}</span></div><div class="urm">${u.email||'—'} · ${u.phone||'—'}${u.bank_name?` · 🏦 ${u.bank_name}`:''}</div></div><button class="btn-del" onclick="delUser('${u.username}')">🗑</button></div>`).join('');
  }catch(e){}
}
async function loadRejected(){
  try{const{data}=await aF(`${API}/superadmin/rejected`);const el=document.getElementById('rejlist');
    if(!data.length){el.innerHTML='<div class="empty">No rejected applications.</div>';return;}
    el.innerHTML=data.map(p=>`<div class="rejrow"><div style="display:flex;justify-content:space-between;margin-bottom:4px"><div><span style="font-weight:600">${p.name}</span> <span style="color:var(--dim);font-size:.7rem">@${p.username}</span></div><span class="bdg bfr">REJECTED</span></div><div style="font-size:.72rem;color:var(--dim)">🏦 ${p.bank||'—'} · Applied ${(p.created_at||'').slice(0,10)}</div>${p.reject_reason?`<div style="font-size:.72rem;color:#fca5a5;margin-top:4px">Reason: ${p.reject_reason}</div>`:''}</div>`).join('');
  }catch(e){}
}
function openApprove(username,name,bank){pendApprove=username;document.getElementById('modal-desc').textContent=`Approving: ${name} (${bank}) — @${username}`;document.getElementById('mpw').value='';document.getElementById('mpw2').value='';document.getElementById('merr').classList.add('hidden');document.getElementById('amodal').classList.remove('hidden');}
function closeModal(){document.getElementById('amodal').classList.add('hidden');pendApprove=null;}
async function confirmApprove(){
  const pw=v('mpw'),pw2=v('mpw2');
  if(!pw||pw.length<8){showE('merr','Password must be at least 8 characters.');return;}
  if(pw!==pw2){showE('merr','Passwords do not match.');return;}
  try{const{res,data}=await aF(`${API}/superadmin/approve`,{method:'POST',body:JSON.stringify({username:pendApprove,new_password:pw})});if(!res.ok){showE('merr',data.error||'Failed');return;}closeModal();await loadSA();}catch(e){showE('merr','Server error.');}
}
function openReject(username,name){pendReject=username;document.getElementById('rmodal-desc').textContent=`Rejecting: ${name} — @${username}`;document.getElementById('rreason').value='';document.getElementById('rerr2').classList.add('hidden');document.getElementById('rmodal').classList.remove('hidden');}
function closeRModal(){document.getElementById('rmodal').classList.add('hidden');pendReject=null;}
async function confirmReject(){
  const reason=document.getElementById('rreason').value.trim();
  try{const{res,data}=await aF(`${API}/superadmin/reject`,{method:'POST',body:JSON.stringify({username:pendReject,reason})});if(!res.ok){showE('rerr2',data.error||'Failed');return;}closeRModal();await loadSA();}catch(e){showE('rerr2','Server error.');}
}
async function delUser(username){
  if(!confirm(`Delete @${username}? This cannot be undone.`))return;
  const{res,data}=await aF(`${API}/superadmin/delete`,{method:'POST',body:JSON.stringify({username})});
  alert(res.ok?data.message:data.error);if(res.ok)await loadSA();
}
document.addEventListener('keydown',e=>{
  if(e.key==='Enter'){const ac=document.querySelector('.auth-card[style*="flex"]');if(ac?.id==='card-login')doLogin();else if(ac?.id==='card-otp')doVerifyOTP();else if(ac?.id==='card-totp')doVerifyTOTP();}
  if(e.key==='Escape'){closeModal();closeRModal();closeDlModal();}
});
