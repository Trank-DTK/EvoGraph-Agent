"use strict";
const $ = id=>document.getElementById(id);
let register=false;
function mode(value){
  register=value;
  $("toRegister").classList.toggle("active",value);
  $("toLogin").classList.toggle("active",!value);
  $("again").hidden=!value;
  $("repeat").required=value;
  $("pass").autocomplete=value?"new-password":"current-password";
  $("pass").value=$("repeat").value=$("gateError").textContent="";
  $("gateTitle").textContent=value?"创建本机账号":"欢迎回来";
  $("gateHint").textContent=value?"密码用于加密个人资料和对话，请妥善保管。":"使用本机 EvoGraph 账号登录。首次使用请注册。";
  $("go").textContent=value?"注册并进入 →":"登录工作台 →";
}
$("toRegister").onclick=()=>mode(true);
$("toLogin").onclick=()=>mode(false);
$("loginForm").onsubmit=async e=>{
  e.preventDefault();
  const username=$("username").value.trim(),password=$("pass").value;
  if(register && password!==$("repeat").value){$("gateError").textContent="两次输入的密码不一致。";return;}
  $("go").disabled=true;
  try{
    const r=await fetch("/api/auth/"+(register?"register":"login"),{
      method:"POST",headers:{"Content-Type":"application/json","X-EvoGraph":"sandbox"},
      body:JSON.stringify({username,password})
    });
    if(!r.ok)throw Error((await r.json()).detail);
    new BroadcastChannel("eg-session").postMessage("changed");
    location.replace("/");
  }catch(err){$("gateError").textContent=err.message;}
  finally{$("go").disabled=false;}
};
