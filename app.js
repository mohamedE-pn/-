(() => {
  const HOME = "https://sprix-portal.com/";
  const address = document.getElementById("address");
  const form = document.getElementById("addressForm");
  const viewer = document.getElementById("viewer");
  const welcome = document.getElementById("welcome");
  const frame = document.getElementById("page");
  const blocked = document.getElementById("blocked");
  const directLink = document.getElementById("directLink");
  const directOpen = document.getElementById("directOpen");
  let historyStack = [];
  let historyIndex = -1;
  let loadTimer;

  function normalize(value) {
    let url = value.trim();
    if (!url) return null;
    if (!/^[a-zA-Z][a-zA-Z\d+.-]*:\/\//.test(url)) {
      url = url.includes(".") && !url.includes(" ") ? "https://" + url : "https://www.google.com/search?q=" + encodeURIComponent(url);
    }
    try {
      const parsed = new URL(url);
      if (!["http:", "https:"].includes(parsed.protocol)) return null;
      return parsed.href;
    } catch { return null; }
  }

  function navigate(value, addHistory = true) {
    const url = normalize(value);
    if (!url) { address.focus(); address.setCustomValidity("اكتب عنوان موقع صحيح"); address.reportValidity(); return; }
    address.setCustomValidity("");
    welcome.hidden = true;
    viewer.hidden = false;
    blocked.hidden = true;
    address.value = url;
    directLink.href = url;
    directOpen.href = url;
    if (addHistory) {
      historyStack = historyStack.slice(0, historyIndex + 1);
      historyStack.push(url);
      historyIndex = historyStack.length - 1;
    }
    clearTimeout(loadTimer);
    frame.src = url;
    // Browsers intentionally do not expose iframe navigation failures to the parent page.
    // Offer a direct-open fallback after a short delay without claiming the frame is blocked.
    loadTimer = setTimeout(() => {
      if (!frame.dataset.loaded) blocked.hidden = false;
    }, 12000);
    frame.dataset.loaded = "";
  }

  frame.addEventListener("load", () => {
    frame.dataset.loaded = "yes";
    clearTimeout(loadTimer);
    blocked.hidden = true;
  });
  form.addEventListener("submit", event => { event.preventDefault(); navigate(address.value); });
  document.getElementById("openSprix").addEventListener("click", () => navigate(HOME));
  document.getElementById("homeBtn").addEventListener("click", () => {
    welcome.hidden = false; viewer.hidden = true; frame.src = "about:blank"; address.value = "";
  });
  document.getElementById("reloadBtn").addEventListener("click", () => {
    if (historyIndex >= 0) navigate(historyStack[historyIndex], false);
  });
  document.getElementById("backBtn").addEventListener("click", () => {
    if (historyIndex > 0) { historyIndex--; navigate(historyStack[historyIndex], false); }
  });
  document.getElementById("forwardBtn").addEventListener("click", () => {
    if (historyIndex < historyStack.length - 1) { historyIndex++; navigate(historyStack[historyIndex], false); }
  });
  if ("serviceWorker" in navigator) window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
})();