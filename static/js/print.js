const printTriggers = document.querySelectorAll('[data-print-trigger]');

printTriggers.forEach((button) => {
  button.addEventListener('click', () => window.print());
});
