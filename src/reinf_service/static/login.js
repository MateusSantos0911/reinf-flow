const $ = selector => document.querySelector(selector);
let authEnabled = false;

function showOnly(selector){["#login-form","#setup-form","#forgot-form","#reset-form"].forEach(item=>$(item).classList.toggle("hidden",item!==selector));}
function message(text,error=false){const box=$("#message");box.textContent=text;box.className=`message${error?" error":""}`;}
async function call(path,options={}){const response=await fetch(path,options);const body=await response.json().catch(()=>({}));if(!response.ok)throw new Error(body.detail||`HTTP ${response.status}`);return body;}
async function submitJson(event,path){event.preventDefault();const button=event.currentTarget.querySelector('button[type="submit"]');button.disabled=true;try{const payload=Object.fromEntries(new FormData(event.currentTarget));const result=await call(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});return result;}finally{button.disabled=false;}}

document.addEventListener("DOMContentLoaded",async()=>{
  const resetToken=new URLSearchParams(location.search).get("reset");
  if(resetToken)showOnly("#reset-form");
  try{
    const status=await call("/api/v1/auth/status");
    authEnabled=status.enabled;
    if(status.setup_required&&!resetToken){showOnly("#setup-form");if(!status.enabled)message("Crie o administrador. Depois, ative REINF_AUTH_ENABLED=true e reinicie o serviço.");}
    else if(!status.enabled&&!resetToken)message("O controle de acesso ainda não está ativado neste servidor.");
  }catch(error){message(error.message,true);}

  $("#login-form").addEventListener("submit",async event=>{try{await submitJson(event,"/api/v1/auth/login");location.href="/";}catch(error){message(error.message,true);}});
  $("#setup-form").addEventListener("submit",async event=>{try{await submitJson(event,"/api/v1/auth/setup");if(authEnabled)location.href="/";else message("Administrador criado. Ative o controle de acesso no servidor para entrar.");}catch(error){message(error.message,true);}});
  $("#forgot-form").addEventListener("submit",async event=>{try{const result=await submitJson(event,"/api/v1/auth/password/forgot");message(result.message);if(result.debug_token)location.href=`/login?reset=${encodeURIComponent(result.debug_token)}`;}catch(error){message(error.message,true);}});
  $("#reset-form").addEventListener("submit",async event=>{event.preventDefault();try{const password=new FormData(event.currentTarget).get("password");await call("/api/v1/auth/password/reset",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({token:resetToken,password})});history.replaceState({},"","/login");showOnly("#login-form");message("Senha redefinida. Entre novamente.");}catch(error){message(error.message,true);}});
  $("#show-forgot").addEventListener("click",()=>showOnly("#forgot-form"));
  document.querySelectorAll(".back-login").forEach(item=>item.addEventListener("click",()=>showOnly("#login-form")));
});
