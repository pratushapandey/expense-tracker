// Reports: the browser's own print window also saves PDFs.
$('print').addEventListener('click', () => { if (!askToSignIn($('xlsx-form'))) window.print(); });
