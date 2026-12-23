/* Formset "add another" helper.
   Usage: <button type="button" data-formset-add data-formset-container="#items"
          data-formset-template="#empty-item" data-formset-max="20"
          [data-formset-total="#id_items-TOTAL_FORMS"]>…</button>
   The <template> holds Django's empty_form markup containing __prefix__. */
(() => {
  document.querySelectorAll('[data-formset-add]').forEach((button) => {
    const container = document.querySelector(button.dataset.formsetContainer);
    const template = document.querySelector(button.dataset.formsetTemplate);
    const total = document.querySelector(button.dataset.formsetTotal || '#id_items-TOTAL_FORMS');
    const max = Number(button.dataset.formsetMax || 20);
    if (!container || !template || !total) return;

    const sync = () => { button.disabled = Number(total.value) >= max; };
    button.addEventListener('click', () => {
      const index = Number(total.value);
      if (index >= max) { sync(); return; }
      container.insertAdjacentHTML('beforeend', template.innerHTML.replace(/__prefix__/g, index));
      total.value = index + 1;
      sync();
    });
    sync();
  });
})();
