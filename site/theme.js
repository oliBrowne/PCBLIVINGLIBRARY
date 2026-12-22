/* Light or dark, shared by every page. Loaded in <head>, before the stylesheets and not as a module, so a saved choice
   is in place before the first paint: when it ran at the end of the page, a returning visitor saw the other theme first. */
(() => {
  const KEY = "ecadlib-theme", root = document.documentElement, system = matchMedia("(prefers-color-scheme: dark)");
  const saved = () => { try { const t = localStorage.getItem(KEY); if (t === "light" || t === "dark") root.dataset.theme = t; } catch { /* no storage: follow the system */ } };
  const dark = () => (root.dataset.theme ? root.dataset.theme === "dark" : system.matches);
  saved();
  root.classList.add("themes");                       // site.css shows the button only now that it works
  addEventListener("DOMContentLoaded", () => {
    const button = document.getElementById("themebtn");
    if (!button) return;
    const label = () => { button.textContent = dark() ? "light" : "dark"; };
    label();
    system.addEventListener("change", label);
    // the back button can bring a page back as it was left: take over a choice made on another page since
    addEventListener("pageshow", (e) => { if (e.persisted) { saved(); label(); } });
    button.addEventListener("click", () => {
      root.dataset.theme = dark() ? "light" : "dark";
      try { localStorage.setItem(KEY, root.dataset.theme); } catch { /* the choice lasts as long as this page */ }
      label();
    });
  });
})();
