// Folio mockup: click a field on the right to light its evidence box on the page.
document.querySelectorAll('[data-target]').forEach((b) => {
  b.addEventListener('click', () => {
    document.querySelectorAll('[data-target]').forEach((o) => o.setAttribute('aria-pressed', 'false'));
    document.querySelectorAll('.sheet [data-ev]').forEach((e) => e.classList.remove('on'));
    b.setAttribute('aria-pressed', 'true');
    const t = document.getElementById(b.dataset.target);
    if (t) { t.classList.add('on'); t.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
  });
});
