// 在 Node REPL（非页面上下文）中运行的 Render Tool 同源接口客户端。
// 不读取 Cookie、不调用外部 HTTP 客户端：
// - 路径 A：通过 tab.capabilities.get("cdp").send("Runtime.evaluate", ...) 在页面主世界执行 fetch；
// - 路径 B：CDP 未开启时，仅对只读 GET 用同一 profile 的自有辅助标签页导航到 /api/...，分片读回文本并在本地裁剪；
// - POST/DELETE 在 CDP 不可用时只返回明确状态，由调用方决定是否用最小 UI 完成那一次写操作，绝不自动重发。
// 加载方式（先用同样方式把 render-api.js 的 renderApi 加载到 REPL）：
//   var createRenderClient = vmMod.runInNewContext(clientSrc + "\ncreateRenderClient", {URL, URLSearchParams, renderApi});
//   var rtClient = createRenderClient({tab, browser, vm: vmMod}); // 用 await rtClient.ready 完成初始化
function createRenderClient({tab, browser, vm} = {}) {
  const origin = "https://render.baidu-int.com";
  if (!vm || typeof vm.runInNewContext !== "function") {
    throw new TypeError("createRenderClient 需要传入 node:vm 模块（vmMod）");
  }
  if (typeof renderApi !== "object" || typeof renderApi.buildFetchExpression !== "function") {
    throw new TypeError("沙箱上下文未注入 renderApi，请先加载 render-api.js");
  }

  // cdpCap 只在确认“请求未派发的配置/能力不支持”时清空；单次 GET 传输异常不改永久状态。
  let cdpCap = null;
  // 只跟踪本客户端自己创建的辅助页，close() 绝不触碰用户标签页。
  let ownedHelper = null;

  async function ensureHelper() {
    if (!browser || !browser.tabs || typeof browser.tabs.new !== "function") {
      throw new Error("helper-browser-unavailable");
    }
    if (!ownedHelper) ownedHelper = await browser.tabs.new();
    return ownedHelper;
  }

  // 安全策略或用户拒绝授权的特征；这类错误绝不通过辅助页或其他入口绕过。
  function isSecurityDenial(msg) {
    return /security policy|denied|declined|enterprise policy|approval/i.test(msg);
  }

  // 明确发生在派发前的通道配置/方法白名单拦截；超时或断连不在此列。
  function isBeforeDispatchBlock(msg) {
    return (
      /disabled in browser config|This method is not supported through raw CDP|Full CDP access is currently only available/i.test(msg) ||
      (/capability.*not supported/i.test(msg) && !/timed out|timeout/i.test(msg))
    );
  }

  async function callCdp(opts) {
    const expression = renderApi.buildFetchExpression(opts);
    const raw = await cdpCap.send("Runtime.evaluate", {
      expression, awaitPromise: true, returnByValue: true,
    }, {timeoutMs: 60000});
    if (raw?.exceptionDetails) {
      return {ok: false, stage: "js", error: String(raw.exceptionDetails.text || "eval-error").slice(0, 120)};
    }
    return raw?.result?.value ?? {ok: false, stage: "cdp", error: "empty-evaluation-result"};
  }

  // 路径 B：只读 GET 经自有辅助标签页同源导航读取，分片拼接 textContent 防大 JSON 截断。
  async function readGetViaHelper(url, mode, args) {
    const target = new URL(url, origin);
    if (target.origin !== origin || !target.pathname.startsWith("/api/")) {
      return {ok: false, stage: "guard", error: "non-api-url"};
    }

    for (let attempt = 0; attempt < 2; attempt++) {
      let helper;
      try {
        helper = await ensureHelper();
        try {
          await helper.goto(target.href);
        } catch (_) {
          // Page.navigate 超时可能已加载；下面统一核对实际 URL，不匹配则视为未读到目标响应。
        }
        const actual = new URL((await helper.url()) || "about:blank");
        const sameParams = [...target.searchParams.entries()].every(([k, v]) => actual.searchParams.get(k) === v)
          && [...actual.searchParams.keys()].length === [...target.searchParams.keys()].length;
        if (actual.origin !== origin || actual.pathname !== target.pathname || !sameParams) {
          return {
            ok: false, stage: "helper-url", error: "url-mismatch",
            actualOrigin: actual.origin === "null" ? actual.protocol : actual.origin,
          };
        }

        const loc = helper.playwright.locator("body");
        const totalLen = await loc.evaluate(el => el.textContent.length);
        if (!Number.isSafeInteger(totalLen) || totalLen < 2 || totalLen > 50000000) {
          return {ok: false, stage: "helper-read", error: "invalid-body-length"};
        }
        let text = "";
        for (let pos = 0; pos < totalLen; pos += 150000) {
          const end = Math.min(pos + 150000, totalLen);
          text += await loc.evaluate((el, range) => el.textContent.slice(range[0], range[1]), [pos, end]);
        }
        if (text.length !== totalLen) return {ok: false, stage: "helper-read", error: "length-mismatch"};

        // 把页面返回的文本交给已验证的 pageWorker 解析和裁剪；mock fetch 不发任何网络请求。
        const expression = renderApi.buildFetchExpression({url: target.pathname + target.search, method: "GET", mode, args});
        const mockFetch = async () => ({
          ok: true, status: 200, headers: {get: () => "application/json"},
          text: async () => text,
        });
        return await vm.runInNewContext(expression, {fetch: mockFetch, location: {origin}});
      } catch (_) {
        // 辅助页被外部关闭或句柄失效时关闭并丢弃自有句柄再重试一次，不遗留无主标签页。
        ownedHelper = null;
        try { if (helper && typeof helper.close === "function") await helper.close(); } catch (_) {}
        if (attempt === 1) return {ok: false, stage: "helper", error: "helper-tab-error"};
      }
    }
    return {ok: false, stage: "helper", error: "helper-tab-error"};
  }

  const ready = (async () => {
    if (tab && tab.capabilities && typeof tab.capabilities.get === "function") {
      try { cdpCap = await tab.capabilities.get("cdp"); } catch (_) { cdpCap = null; }
    }
  })();

  async function callApi(opts) {
    await ready;
    const verb = (opts?.method || "GET").toUpperCase();

    if (cdpCap) {
      try {
        return await callCdp(opts);
      } catch (err) {
        const msg = String(err?.message || err);
        if (isSecurityDenial(msg)) {
          return {ok: false, stage: "security-denied", error: msg.slice(0, 140)};
        }
        if (isBeforeDispatchBlock(msg)) {
          cdpCap = null;
        } else if (verb !== "GET") {
          // POST 超时/断连不能证明未受理：状态未知，只允许调用方查列表，不进入任何重发路径。
          return {ok: false, stage: "post-unknown", error: "post-transport-uncertain"};
        }
        // GET 的非安全、非配置类传输异常：本次临时走辅助页，保留 cdpCap 供后续请求继续使用。
      }
    }

    if (verb !== "GET") {
      // CDP 明确未派发（或初始化时就没有 CDP 通道）：确定未发送，调用方可选最小 UI 单步提交或开启 Full CDP。
      return {ok: false, stage: "post-needs-ui-or-cdp", error: "write-not-sent-use-single-ui-submit-or-enable-cdp"};
    }
    return await readGetViaHelper(opts.url, opts.mode || "errno", opts.args || {});
  }

  async function close() {
    const h = ownedHelper;
    ownedHelper = null;
    if (h && typeof h.close === "function") {
      try { await h.close(); } catch (_) {}
    }
  }

  return {ready, callApi, close};
}
