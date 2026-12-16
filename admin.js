const E=id=>document.getElementById(id);let st=null,offset=0;
const url=location.origin+'/'; E('url').textContent=url;
// El QR se genera desde el servidor para apuntar a la dirección real donde está publicado el juego.
function fmt(t){t=Math.max(0,Math.ceil(t));return `${String(Math.floor(t/60)).padStart(2,'0')}:${String(t%60).padStart(2,'0')}`}
async function load(){try{
 const r=await fetch('/api/state');const s=await r.json();st=s;offset=s.server_now-Date.now()/1000;
 E('status').textContent=`Estado: ${s.phase==='lobby'?'Esperando equipos':s.phase==='running'?'¡Competencia en curso!':'Finalizado'} · ${s.teams.length}/4 equipos registrados`;
 const rank=E('ranking');rank.replaceChildren();
 s.teams.forEach(t=>{const d=document.createElement('div');d.className='rank';const a=document.createElement('b');a.textContent=`${s.phase==='ended'?t.place+'º · ':''}${t.name}`;const b=document.createElement('small');b.textContent=`${t.answered}/30 respondidas · ${t.correct} aciertos`;d.append(a,b);rank.append(d)});
 const podium=E('podium'),intro=E('podiumIntro');podium.replaceChildren();
 if(s.phase!=='ended'){intro.classList.remove('hidden');podium.classList.add('hidden');E('winners')?.remove();return}
 intro.classList.add('hidden');podium.classList.remove('hidden');
 const winNames=s.teams.filter(t=>t.winner).map(t=>t.name);
 let existing=E('winners');if(existing)existing.remove();
 let announce=document.createElement('p');announce.id='winners';announce.className='winners';announce.textContent=winNames.length>1?`🏆 ¡EMPATE EN PRIMER LUGAR! ${winNames.join(' y ')} reciben premio.`:`🏆 ¡GANADOR! ${winNames[0]||'—'} recibe el premio.`;podium.before(announce);
 const places=[...new Set(s.teams.map(t=>t.place))].filter(n=>n<=3);
 places.forEach(place=>{const tied=s.teams.filter(t=>t.place===place);let d=document.createElement('div');d.className='place '+(place===1?'gold':place===2?'silver':'bronze');let med=document.createElement('div');med.className='medal';med.textContent=place===1?'🥇':place===2?'🥈':'🥉';let name=document.createElement('strong');name.textContent=tied.map(t=>t.name).join(' + ');let score=document.createElement('small');score.textContent=`Puesto ${place} · ${tied[0].answered} respondidas · ${tied.length>1?'EMPATE':''}`;d.append(med,name,score);podium.append(d)});

}catch(e){E('note').textContent='Conexión fallida: '+e.message}}
async function command(cmd){try{let r=await fetch('/api/admin/'+cmd,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pin:E('pin').value})}),o=await r.json();if(!r.ok)throw new Error(o.detail||'Acceso denegado');E('note').textContent=cmd==='start'?'¡Comenzó la competencia!':cmd==='end'?'¡Terminó! Podio y premios para todos los empatados en primero.':'Nueva partida lista.';await load()}catch(e){E('note').textContent=e.message}}
setInterval(()=>{if(st?.ends_at)E('clock').textContent=fmt(st.ends_at-(Date.now()/1000+offset))},350);setInterval(load,1500);load();
