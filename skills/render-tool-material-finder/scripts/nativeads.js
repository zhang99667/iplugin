// 作为浏览器页面函数内的局部声明使用。只构造地址，不读取会话或发送请求。
const nativeAds = (() => {
  const fields = ["product", "src", "placeId", "mts", "osType", "mainAppver", "feature", "text", "isDeeplink"];
  const rowFields = ["src", "placeId", "mts", "osType", "mainAppver", "isDeeplink"];

  // 保留字符串前导零、组合样式和数值 0。已丢精度的长 ID 必须从原始字符串重取。
  function scalar(value) {
    if (Number.isSafeInteger(value)) return String(value);
    if (typeof value === "string" && value.trim() && value === value.trim()) return value;
    throw new TypeError("字段应为非空字符串或安全整数");
  }

  // 只接收表单筛选项，防止拼写错误或未支持的条件被静默忽略。
  function list(filters, page = 1) {
    if (!Number.isSafeInteger(page) || page < 1) throw new RangeError("页码须从 1 开始");
    const params = new URLSearchParams({mode: "all", collectionName: "nativeads", pn: String(page)});
    for (const [key, value] of Object.entries(filters)) {
      if (!fields.includes(key)) throw new TypeError("未知筛选项，先核对页面字段");
      if (value != null && value !== "") params.set(key, scalar(value));
    }
    if (!params.has("product") || !params.has("src") || !(params.has("mts") || params.has("feature"))) {
      throw new TypeError("缺少 product、src 或 mts/feature");
    }
    // 在编码前保留 text 中的 #，只让 URLSearchParams 编码一次。
    params.set("t", String(Date.now()));
    return `/api/getMtDetail?${params}`;
  }

  // 同一辅助标签页可能还在显示上次的内容。调用前还需核对实际 URL 和本次筛选条件。
  function readPage(payload, requestedPage) {
    const {items, total} = payload?.data ?? {};
    const current = payload?.info?.current;
    if (payload?.errno !== 0 || !Array.isArray(items)) {
      throw new Error("列表业务错误或结构变化，请检查界面");
    }
    // 历史接口的页码和总数为整数。如果格式变化，交给界面确认，不能把缺失值转换成零。
    if (!Number.isSafeInteger(current) || current < 1 || current !== requestedPage ||
        !Number.isSafeInteger(total) || total < items.length || total !== payload.info.total ||
        (current === 1 && total > 0 && !items.length)) {
      throw new Error("列表页码或总数不一致，请核对当前响应");
    }
    // 仅投影用于定位和复核的标量。req、text、用户字段和未知对象均不得离开页面。
    const rows = items.map(item => {
      const row = {_id: scalar(item._id), product: scalar(item.product)};
      for (const key of rowFields) {
        if (item[key] != null && item[key] !== "") row[key] = scalar(item[key]);
      }
      return row;
    });
    return {current, total, rows};
  }

  // 详情必须沿用同一行的产品线与记录 ID。绝不从样式或创意 ID 推导记录 ID。
  function detail(row) {
    const params = new URLSearchParams({
      mode: "oneWithExtInfo", collectionName: "nativeads",
      product: scalar(row.product), _id: scalar(row._id), t: String(Date.now()),
    });
    return `/api/getMtDetail?${params}`;
  }

  // 只把核验过的行字段带入工具页面。text、请求体、实况地址等不能拼入交付链接。
  function page(row) {
    const url = new URL("https://render.baidu-int.com/nativeadsMetimaterial");
    const params = url.searchParams;
    params.set("collectionName", "nativeads");
    for (const key of ["product", "src", "mts"]) params.set(key, scalar(row[key]));
    for (const key of ["placeId", "osType", "mainAppver", "isDeeplink"]) {
      if (row[key] != null && row[key] !== "") params.set(key, scalar(row[key]));
    }
    params.set("mtModalVisible", "is_1");
    params.set("mtId", scalar(row._id));
    return url.href;
  }

  return {list, readPage, detail, page};
})();
