const dashboard = document.querySelector("[data-dashboard-root]");
const reducedMotion = document.documentElement.dataset.motionActive === "0";

if (dashboard && !reducedMotion && "IntersectionObserver" in window) {
  const revealItems = [...dashboard.querySelectorAll("[data-reveal]")];
  const revealObserver = new IntersectionObserver((entries, observer) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const item = entry.target;
      const index = revealItems.indexOf(item);
      if (typeof item.animate === "function") {
        item.animate(
          [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "translateY(0)" }],
          { duration: 420, delay: Math.max(index, 0) * 40, easing: "cubic-bezier(.2,.7,.2,1)", fill: "both" },
        );
      }
      observer.unobserve(item);
    });
  }, { threshold: 0.08 });
  revealItems.forEach((item) => revealObserver.observe(item));
}
