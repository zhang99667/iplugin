// 在页内检查 req 中的精确条件。只返回核验状态和位置，原始请求留在页面里。
function checkAd(req, expected) {
  const keys = Object.keys(expected);
  const supported = ["ideaId", "placeId", "mts", "cmatch"];

  // 禁止截断、子串匹配和隐式对象转换，保留前导零与完整组合样式。
  function asText(value) {
    if (Number.isSafeInteger(value)) return String(value);
    return typeof value === "string" && value.trim() && value === value.trim() ? value : null;
  }

  if (!keys.length || keys.some(key => !supported.includes(key) || asText(expected[key]) === null)) {
    throw new TypeError("需指定受支持的单值精确条件");
  }
  if (!Array.isArray(req?.ads) || !req.ads.length) return {status: "unknown"};

  const needExt = keys.includes("mts") || keys.includes("cmatch");
  let incomplete = false;
  let hit;
  for (const [adIndex, ad] of req.ads.entries()) {
    // 缺失的 adm 也保留一次检查机会，以区分明确冲突的创意和无法核验的扩展字段。
    const entries = needExt && Array.isArray(ad?.adm) && ad.adm.length ? ad.adm : [null];
    for (const [admIndex, adm] of entries.entries()) {
      let missing = false;
      const conflict = keys.some(key => {
        // 创意与广告位来自同一 ads[i]，样式和场景必须同时来自它下面的同一个 adm[j]。
        const owner = key === "mts" || key === "cmatch" ? adm?.ext : ad;
        const actual = asText(owner?.[key]);
        if (actual === null) missing = true;
        return actual !== null && actual !== asText(expected[key]);
      });
      if (conflict) continue;
      if (missing) {
        incomplete = true;
        continue;
      }
      // 多处完全匹配时不代替用户选第一条，保留到详情按其他业务条件区分。
      if (hit) return {status: "ambiguous"};
      hit = {status: "match", adIndex};
      if (needExt) hit.admIndex = admIndex;
    }
  }
  return hit ?? {status: incomplete ? "unknown" : "mismatch"};
}
