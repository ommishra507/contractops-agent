async function upload(){
    const f = document.getElementById('file').files[0];
    if(!f){ alert('select file'); return }
    const fd = new FormData(); fd.append('file', f);
    const res = await fetch('/upload', {method:'POST', body: fd});
    const j = await res.json();
    document.getElementById('out').textContent = JSON.stringify(j, null, 2);
    }