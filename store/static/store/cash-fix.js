async function finishPurchase(url){
  const supplier=document.querySelector('#supplier');
  if(!supplier.value.trim())return alert('Escriba el proveedor.');
  if(!purchaseCart.length)return alert('Agregue al menos un producto.');
  try{
    const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':csrf()},body:JSON.stringify({supplier:supplier.value.trim(),lines:purchaseCart,paid_from_cash:Boolean(document.querySelector('#paidFromCash')?.checked)})});
    const data=await jsonResponse(response);
    if(!response.ok)throw new Error(data.error||'No se pudo registrar la compra.');
    alert(`Compra #${data.id} registrada correctamente. Total: $${Number(data.total).toFixed(2)}`);
    location.reload();
  }catch(error){alert(error.message)}
}
