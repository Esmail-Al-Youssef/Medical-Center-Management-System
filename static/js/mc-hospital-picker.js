/* يفلتر قائمة المشافي بحسب المحافظة المختارة (بدون أي كود مضمّن بسبب CSP). */
document.addEventListener("DOMContentLoaded", function () {
  var gov = document.getElementById("id_governorate");
  var hospital = document.getElementById("id_hospital");
  if (!gov || !hospital) { return; }
  function apply() {
    var value = gov.value;
    var current = hospital.options[hospital.selectedIndex];
    Array.prototype.forEach.call(hospital.options, function (option) {
      if (!option.value) { return; }
      var show = !value || option.getAttribute("data-gov") === value;
      option.hidden = !show;
      option.disabled = !show;
    });
    if (current && current.disabled) { hospital.value = ""; }
  }
  gov.addEventListener("change", apply);
  apply();
});
