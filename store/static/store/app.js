function csrf(){return decodeURIComponent(document.cookie.split('; ').find(x=>x.startsWith('csrftoken='))?.split('=')[1]||'')}
async function jsonResponse(response){
  const type=response.headers.get('content-type')||'';
  if(!type.includes('application/json')){
    if(response.redirected||response.url.includes('/login/'))throw new Error('La sesión terminó. Vuelva a iniciar sesión.');
    throw new Error('No se pudo completar la operación. Actualice la página e inténtelo nuevamente.');
  }
  return await response.json();
}
function fontSize(delta){let size=parseInt(localStorage.fs||16)+delta;size=Math.max(14,Math.min(22,size));localStorage.fs=size;document.documentElement.style.fontSize=size+'px'}
if(localStorage.fs)document.documentElement.style.fontSize=localStorage.fs+'px';
const toggle=document.querySelector('#menuToggle'),sidebar=document.querySelector('#sidebar'),backdrop=document.querySelector('#backdrop');
function toggleMenu(){sidebar?.classList.toggle('open');backdrop?.classList.toggle('show')}
toggle?.addEventListener('click',toggleMenu);backdrop?.addEventListener('click',toggleMenu);
let purchaseCart=[];
