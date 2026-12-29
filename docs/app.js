const english=document.documentElement.lang==='en';
const games = [
  ["GBA", "Alpine Shift", english?"✓ Identical":"✓ Igual", "#6444bc", "#fb968b", "#ffda77"],
  ["PSX", "Black Orbit", english?"→ PC only":"→ Solo PC", "#122a5b", "#3685a9", "#71f4ec"],
  ["SNES", "Cinder Valley", english?"↙ Device only":"↙ Solo consola", "#7d2c64", "#fc705b", "#fcdd8c"]
];
let index = 0;
const el = selector => document.querySelector(selector);
const ctx = el("canvas").getContext("2d");
function draw(direction) {
  index = (index + games.length + direction) % games.length;
  const [platform, name, state, top, bottom, sun] = games[index];
  el("#platform").textContent = platform;
  el("#game").textContent = name;
  el("#position").textContent = "0" + (index + 1) + " / 03";
  el("#status").textContent = state;
  const sky = ctx.createLinearGradient(0,0,0,85);
  sky.addColorStop(0,top);
  sky.addColorStop(1,bottom);
  ctx.fillStyle = sky;
  ctx.fillRect(0,0,192,138);
  ctx.fillStyle = "#fff9";
  for(let i=0;i<35;i++) ctx.fillRect(i*71%192,i*i*13%55,1,1);
  ctx.fillStyle = sun;
  for(let y=-23;y<24;y++){
    const r=Math.round(Math.sqrt(529-y*y));
    if(y<4||y%4) ctx.fillRect(114-r-index*13,54+y,r*2,1);
  }
  ["#513982","#251f53","#101427"].forEach((color,layer)=>{
    for(let x=0;x<192;x++){
      const y=Math.floor(65+12*layer+14*Math.sin(x/22+layer*2+index)+4*Math.sin(x/4)+2*Math.sin(x/2));
      ctx.fillStyle=color;
      ctx.fillRect(x,y,1,138-y);
      if(!layer&&y<55){
        ctx.fillStyle="#ffded7";
        ctx.fillRect(x,y,1,Math.floor((55-y)/2));
      }
    }
  });
  const fade = ctx.createLinearGradient(0,85,0,134);
  fade.addColorStop(0,"#080c1700");
  fade.addColorStop(1,"#080c17");
  ctx.fillStyle=fade;
  ctx.fillRect(0,85,192,53);
}
draw(0);
for(const button of document.querySelectorAll(".next,.prev")){
  button.addEventListener("click",()=>draw(button.classList.contains("next")?1:-1));
}
el("#copy").addEventListener("click", async event => {
  const button = event.currentTarget;
  try {
    await navigator.clipboard.writeText(el("#commands").textContent);
    button.textContent = english?"Copied ✓":"Copiado ✓";
  } catch {
    const range=document.createRange();
    range.selectNodeContents(el("#commands"));
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    button.textContent=english?"Selected":"Seleccionado";
  }
  setTimeout(()=>button.textContent=english?"Copy":"Copiar",2500);
});
const tabs = document.querySelectorAll(".tabs button");
const alt = el(".shot img").alt;
for (const tab of tabs) {
  tab.addEventListener("click", () => {
    for(const t of tabs) {
      t.classList.toggle("active",t===tab);
      t.setAttribute("aria-pressed",String(t===tab));
    }
    const saves=tab.dataset.page==="saves";
    const path="assets/"+tab.dataset.page+(english?"-en":"")+".png";
    const img=el(".shot img");
    img.width=saves?965:1240;
    img.height=saves?570:716;
    img.alt=saves?(english?"RetroArch save slots and backup history":"Slots de RetroArch e historial de copias"):alt;
    img.src=path;
    el(".shot").href=path;
  });
}
el(".see").addEventListener("click",()=>{
  tabs[1].click();
  el(".tabs").scrollIntoView();
});
