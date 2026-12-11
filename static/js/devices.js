'use strict';
const form = document.getElementById('device-form');
const kind = form.elements.namedItem('kind');
const transport = form.elements.namedItem('transport');
const rtuOption = transport.querySelector('option[value="rtu"]');
const transportFields = form.querySelectorAll('[data-transport]');

function updateTransportFields() {
  rtuOption.disabled = kind.value === 'simulator';
  if (rtuOption.disabled) transport.value = 'tcp';
  for (const group of transportFields) {
    group.hidden = group.dataset.transport !== transport.value;
    const field = group.querySelector('input, select');
    if (field) field.disabled = group.hidden;
  }
}

kind.addEventListener('change', updateTransportFields);
transport.addEventListener('change', updateTransportFields);
updateTransportFields();

const confirmBox=form.elements.namedItem('confirmed');
form.addEventListener('input', e=>{if(e.target!==confirmBox)confirmBox.checked=false;});
form.addEventListener('change', e=>{if(e.target!==confirmBox)confirmBox.checked=false;});
document.getElementById('apply-profile').addEventListener('click',()=>{
  const proposal=JSON.parse(document.getElementById('device-proposal').textContent);
  for(const row of form.querySelectorAll('tr[data-key]')){
    const key=row.dataset.key,spec=proposal.mapping[key];
    form.elements.namedItem(key+'_enabled').checked=!!spec;
    for(const field of ['address','fc','type','scale','offset','byteorder','wordorder']){
      form.elements.namedItem(key+'_'+field).value=spec?spec[field]:({address:'',fc:3,type:'uint16',scale:1,offset:0,byteorder:'big',wordorder:'big'})[field];
    }
  }
  for(const field of ['valid_address','heartbeat_address','guard_fc'])form.elements.namedItem(field).value=proposal[field];
  confirmBox.checked=false;
});
