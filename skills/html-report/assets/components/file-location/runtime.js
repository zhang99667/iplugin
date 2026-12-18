/* HTML_REPORT_FILE_LOCATION_RUNTIME_START */
(() => {
  "use strict";

  const RUNTIME_NAME = "HtmlReportFileLocation";
  if (window[RUNTIME_NAME]?.installed) return;

  let toastTimer = 0;

  function showToast(message) {
    let toast = document.querySelector(".toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.className = "toast";
      toast.setAttribute("role", "status");
      toast.setAttribute("aria-live", "polite");
      document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add("show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toast.classList.remove("show"), 1500);
  }

  function fallbackCopy(text) {
    const input = document.createElement("textarea");
    input.value = text;
    input.setAttribute("readonly", "");
    input.style.position = "fixed";
    input.style.opacity = "0";
    document.body.appendChild(input);
    input.select();
    const copied = document.execCommand("copy");
    input.remove();
    return copied;
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (_error) {
        // file:// 页面经常没有 Clipboard API 权限，回退到选区复制。
      }
    }
    return fallbackCopy(text);
  }

  document.addEventListener("click", async event => {
    const button = event.target.closest("button.file-copy[data-copy-command]");
    if (!button || button.closest("[data-review-workspace]")) return;
    const command = button.dataset.copyCommand || "";
    if (!command) return;
    const copied = await copyText(command);
    showToast(copied ? "已复制 xed 命令" : "复制失败，请从按钮提示里手动复制");
  });

  window[RUNTIME_NAME] = { installed: true };
})();
/* HTML_REPORT_FILE_LOCATION_RUNTIME_END */
