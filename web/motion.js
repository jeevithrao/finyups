/* FinYups ambient surface. Visual-only, no market-data access or network calls. */
(()=>{
"use strict";
const root=document.documentElement,canvas=document.getElementById("liquid-field");
if(!canvas)return;
const media=matchMedia("(prefers-reduced-motion: reduce)"),touch=matchMedia("(pointer: coarse)");
const read=(key,fallback)=>{try{return localStorage.getItem("finyups_"+key)||fallback;}catch{return fallback;}};
const save=(key,value)=>{try{localStorage.setItem("finyups_"+key,value);}catch{}};
let theme=read("theme","dark")==="light"?"light":"dark",preference=read("motion","on")==="off"?"off":"on";
let enabled=false,raf=0,last=0,time=0,gl=null,program=null,uniforms=null,ctx=null,placement=null,lost=false;
const point={x:.74,y:.62,tx:.74,ty:.62,vx:0,vy:0,pulse:0};
const field=()=>!media.matches&&preference==="on";
function controls(){
 root.dataset.theme=theme;enabled=field();root.dataset.motion=enabled?"on":"off";
 const t=document.getElementById("theme-toggle"),m=document.getElementById("motion-toggle"),ts=document.getElementById("appearance-theme"),ms=document.getElementById("appearance-motion");
 if(t){t.textContent=theme==="dark"?"☼":"◐";t.title=theme==="dark"?"Switch to daylight":"Switch to midnight";t.setAttribute("aria-label",t.title);}
 if(m){m.setAttribute("aria-pressed",String(enabled));m.title=media.matches?"Motion disabled by system accessibility setting":enabled?"Pause ambient motion":"Resume ambient motion";m.setAttribute("aria-label",m.title);m.disabled=media.matches;}
 if(ts)ts.value=theme;if(ms){ms.value=enabled?"on":"off";ms.disabled=media.matches;}
 if(!enabled){cancelAnimationFrame(raf);raf=0;point.pulse=0;point.vx=point.vy=0;point.x=point.tx=.74;point.y=point.ty=.62;root.style.setProperty("--parallax-x","0px");root.style.setProperty("--parallax-y","0px");}
 paint();
 if(enabled&&!document.hidden&&!raf&&!lost)raf=requestAnimationFrame(frame);
 document.dispatchEvent(new Event("finyups-theme"));
}
function changeTheme(value){theme=value==="light"?"light":"dark";save("theme",theme);controls();}
function changeMotion(value){preference=value==="off"?"off":"on";save("motion",preference);controls();}
document.getElementById("theme-toggle")?.addEventListener("click",()=>changeTheme(theme==="dark"?"light":"dark"));
document.getElementById("motion-toggle")?.addEventListener("click",()=>changeMotion(enabled?"off":"on"));
document.getElementById("appearance-theme")?.addEventListener("change",e=>changeTheme(e.target.value));
document.getElementById("appearance-motion")?.addEventListener("change",e=>changeMotion(e.target.value));
media.addEventListener?.("change",controls);

/* Domain-warped field with a localized tangential impulse; not a numerical CFD solver. */
const vert=`attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}`;
const frag=`precision mediump float;
uniform vec2 res,mouse,vel;
uniform float t,light,impulse;
float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);}
float fbm(vec2 p){float v=0.;float a=.5;mat2 m=mat2(.8,.6,-.6,.8);for(int i=0;i<4;i++){v+=a*noise(p);p=m*p*2.05+vec2(7.1,3.2);a*=.5;}return v;}
void main(){
 vec2 uv=gl_FragCoord.xy/res;float aspect=res.x/max(res.y,1.);
 vec2 p=(uv-vec2(.5))*vec2(aspect,1.);vec2 m=(mouse-vec2(.5))*vec2(aspect,1.);
 vec2 d=p-m;float r=length(d);float fall=exp(-r*r*9.);
 p+=vec2(-d.y,d.x)*fall*(.75+impulse*.9)+vel*fall*.18;
 p+=normalize(d+vec2(.0001))*sin(r*23.-impulse*5.)*fall*.025*impulse;
 vec2 q=vec2(fbm(p*2.1+vec2(t*.08,-t*.06)),fbm(p*2.1+vec2(4.8,-2.1)-t*.065));
 vec2 w=vec2(fbm(p*2.5+q*2.7+vec2(4.,t*.06)),fbm(p*2.5+q*2.7-vec2(t*.055,1.9)));
 float n=fbm(p*3.5+w*3.3+q*.7);
 float ribbon=sin(n*14.8+q.x*4.+p.x*.9-t*.12);
 float vein=smoothstep(.69,.97,ribbon);
 float glow=smoothstep(.36,.75,n)*(.45+.55*uv.x);
 vec3 a=mix(vec3(.038,.056,.085),vec3(.83,.87,.82),light);
 vec3 b=mix(vec3(.07,.22,.23),vec3(.59,.75,.67),light);
 vec3 c=mix(vec3(.20,.42,.36),vec3(.77,.84,.63),light);
 vec3 amber=mix(vec3(.31,.37,.22),vec3(.85,.77,.57),light);
 vec3 color=mix(a,b,glow);color=mix(color,c,vein*.38*glow);
 color=mix(color,amber,smoothstep(.72,.95,w.y)*.30);
 color+=fall*vec3(.04,.07,.03)*(1.-light*.6);
 float vignette=clamp(1.-length((uv-vec2(.65,.56))*vec2(.85,.7))*.52,.55,1.);
 color=mix(a,color,vignette);
 color+=(hash(gl_FragCoord.xy)-.5)*.018;
 gl_FragColor=vec4(color,1.);
}`;
function compile(type,code){const shader=gl.createShader(type);gl.shaderSource(shader,code);gl.compileShader(shader);if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)){gl.deleteShader(shader);return null;}return shader;}
function initGL(){
 try{
 gl=canvas.getContext("webgl",{alpha:false,antialias:false,preserveDrawingBuffer:false,powerPreference:"low-power"});
 if(!gl)return false;
 const v=compile(gl.VERTEX_SHADER,vert),f=compile(gl.FRAGMENT_SHADER,frag);if(!v||!f)return false;
 program=gl.createProgram();gl.attachShader(program,v);gl.attachShader(program,f);gl.linkProgram(program);gl.deleteShader(v);gl.deleteShader(f);
 if(!gl.getProgramParameter(program,gl.LINK_STATUS))return false;
 gl.useProgram(program);const buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
 const attr=gl.getAttribLocation(program,"a");gl.enableVertexAttribArray(attr);gl.vertexAttribPointer(attr,2,gl.FLOAT,false,0,0);
 uniforms=Object.fromEntries(["res","mouse","vel","t","light","impulse"].map(k=>[k,gl.getUniformLocation(program,k)]));
 return true;
 }catch{return false;}
}
function initFallback(){
 // A WebGL context cannot be replaced by 2D on the same canvas.
 const replacement=canvas.cloneNode(true);canvas.replaceWith(replacement);placement=replacement;
 try{ctx=replacement.getContext("2d");}catch{ctx=null;}
 gl=null;program=null;
}
if(!initGL())initFallback();else placement=canvas;
function resize(){
 const scale=Math.min(.7,1200/Math.max(innerWidth,1),800/Math.max(innerHeight,1));
 const w=Math.max(1,Math.round(innerWidth*scale)),h=Math.max(1,Math.round(innerHeight*scale));
 if(placement.width!==w||placement.height!==h){placement.width=w;placement.height=h;}
 if(gl&&program)gl.viewport(0,0,w,h);paint();
}
function paint(){
 if(!placement||lost)return;
 const w=placement.width,h=placement.height;if(!w||!h)return;
 if(gl&&program){
 gl.useProgram(program);gl.uniform2f(uniforms.res,w,h);gl.uniform2f(uniforms.mouse,point.x,point.y);gl.uniform2f(uniforms.vel,point.vx,point.vy);
 gl.uniform1f(uniforms.t,time);gl.uniform1f(uniforms.light,theme==="light"?1:0);gl.uniform1f(uniforms.impulse,point.pulse);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
 }else if(ctx){
 ctx.fillStyle=theme==="light"?"#dce5da":"#0d1723";ctx.fillRect(0,0,w,h);
 const palette=theme==="light"?["#b3d2b8","#d8dbad","#9abac1"]:["#2c635b","#526638","#263d65"];
 for(let i=0;i<3;i++){
 const x=w*(.58+.28*Math.sin(time*.16+i*2.1)),y=h*(.5+.38*Math.cos(time*.13+i*2.1)),r=Math.max(w,h)*.76;
 const g=ctx.createRadialGradient(x+(point.x-.5)*w*.14,y+(.5-point.y)*h*.14,0,x,y,r);g.addColorStop(0,palette[i]);g.addColorStop(1,palette[i]+"00");ctx.fillStyle=g;ctx.fillRect(0,0,w,h);
 }
 const x=point.x*w,y=(1-point.y)*h,r=Math.max(w,h)*.24,g=ctx.createRadialGradient(x,y,0,x,y,r);g.addColorStop(0,theme==="light"?"#e5f5c38c":"#a5f5c22d");g.addColorStop(1,"#00000000");ctx.fillStyle=g;ctx.fillRect(0,0,w,h);
 }
}
function frame(now){
 raf=0;if(!enabled||document.hidden||lost)return;
 if(!last)last=now;
 const elapsed=now-last;
 if(elapsed>=32){const dt=Math.min(elapsed/1000,.1);last=now;time+=dt;
 const ease=1-Math.exp(-dt*8),oldx=point.x,oldy=point.y;point.x+=(point.tx-point.x)*ease;point.y+=(point.ty-point.y)*ease;
 point.vx+=(Math.min(1,Math.max(-1,(point.x-oldx)/Math.max(dt,.001)))-point.vx)*ease;
 point.vy+=(Math.min(1,Math.max(-1,(point.y-oldy)/Math.max(dt,.001)))-point.vy)*ease;
 point.pulse*=Math.exp(-dt*2.5);root.style.setProperty("--pointer-x",(point.x*100).toFixed(1)+"%");root.style.setProperty("--pointer-y",((1-point.y)*100).toFixed(1)+"%");
 root.style.setProperty("--parallax-x",((point.x-.5)*22).toFixed(1)+"px");root.style.setProperty("--parallax-y",((.5-point.y)*16).toFixed(1)+"px");paint();}
 raf=requestAnimationFrame(frame);
}
let highlighted=null;
document.addEventListener("pointermove",e=>{
 if(!enabled||touch.matches)return;
 point.tx=Math.min(1,Math.max(0,e.clientX/Math.max(innerWidth,1)));point.ty=1-Math.min(1,Math.max(0,e.clientY/Math.max(innerHeight,1)));
 const card=e.target.closest?.(".panel,.metric");if(highlighted&&highlighted!==card){highlighted.style.removeProperty("--mx");highlighted.style.removeProperty("--my");}
 if(card){const r=card.getBoundingClientRect();card.style.setProperty("--mx",(e.clientX-r.left)+"px");card.style.setProperty("--my",(e.clientY-r.top)+"px");}highlighted=card;
},{passive:true});
document.addEventListener("pointerdown",e=>{if(enabled&&!touch.matches){point.tx=e.clientX/innerWidth;point.ty=1-e.clientY/innerHeight;point.pulse=1;}},{passive:true});
document.addEventListener("pointerleave",()=>{point.tx=.74;point.ty=.62;});
document.addEventListener("visibilitychange",()=>{if(document.hidden){cancelAnimationFrame(raf);raf=0;last=0;}else if(enabled&&!raf&&!lost){last=0;raf=requestAnimationFrame(frame);}});
canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();lost=true;cancelAnimationFrame(raf);raf=0;});
canvas.addEventListener("webglcontextrestored",()=>{lost=false;if(!initGL())initFallback();else placement=canvas;resize();controls();});
window.addEventListener("resize",resize,{passive:true});resize();controls();
})();
