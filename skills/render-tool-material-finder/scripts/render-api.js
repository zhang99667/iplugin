// 构造 Render Tool 同源接口地址、请求体和主世界 fetch 表达式。
// 本文件本身不读取 Cookie、不发送请求；表达式只在已确认的 render.baidu-int.com 页面主世界执行。
const renderApi = (() => {
  const origin = "https://render.baidu-int.com";
  const modes = new Set([
    "errno", "user-info", "options", "nativeads-page", "nativeads-detail",
    "task-list", "task-detail", "trace-mt", "place-map", "feature",
  ]);
  const taskExpectedKeys = new Set([
    "_id", "creator", "mode", "pattern", "state", "cuid", "ideaId", "placeId",
    "mtId", "adTitle", "startTime", "endTime", "minCreateTimeMs",
  ]);
  const rowExpectedKeys = new Set(["traceId", "ideaId", "placeId", "mtId", "adTitle", "index"]);
  const adExpectedKeys = ["ideaId", "placeId", "mts", "cmatch"];
  const filterFields = ["ideaId", "placeId", "mtId", "adTitle", "isDeeplink", "name", "userId", "planId", "transType", "bidType"];

  // 保留字符串前导零和组合样式；超出安全精度的数字拒绝隐式转换，避免长 ID 串号。
  function scalar(value, label = "字段") {
    if (Number.isSafeInteger(value)) return String(value);
    if (typeof value === "string" && value.trim() && value === value.trim()) return value;
    throw new TypeError(`${label}应为非空字符串或安全整数`);
  }

  function plainObject(value, label) {
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      throw new TypeError(`${label}应为普通对象`);
    }
  }

  function assertLimit(value, fallback, max) {
    const limit = value === undefined ? fallback : value;
    if (!Number.isSafeInteger(limit) || limit < 1 || limit > max) {
      throw new RangeError(`limit 须为 1..${max} 的整数`);
    }
    return limit;
  }

  // 调用方构造时间必须显式带时区（或传 Date/毫秒时间戳），避免不同运行时本地时区不同导致窗口偏移。
  function explicitTimeMs(value, label) {
    if (value !== null && typeof value === "object" && Object.prototype.toString.call(value) === "[object Date]") {
      const ms = value.getTime();
      if (Number.isFinite(ms)) return ms;
    } else if (Number.isSafeInteger(value) && value > 0) {
      return value;
    } else if (typeof value === "string" && value.trim() === value && value) {
      if (/^\d{10,13}$/.test(value)) {
        const n = Number(value);
        return n < 1e12 ? n * 1000 : n;
      }
      if (/([zZ]|[+-]\d{2}:?\d{2})$/.test(value)) {
        const ms = Date.parse(value);
        if (Number.isFinite(ms)) return ms;
      }
    }
    throw new TypeError(`${label}须为带时区的 ISO 字符串（如 2026-12-30T08:00:00+08:00）、Date 或毫秒时间戳`);
  }

  function taskListUrl({page = 1, creator, isFcTask, now} = {}) {
    if (!Number.isSafeInteger(page) || page < 1) throw new RangeError("页码须从 1 开始");
    // 与前端 superagent .query() 的嵌套括号编码保持一致；非凤巢查询省略 isFcTask，避免空串语义差异。
    const params = new URLSearchParams();
    params.set("t", String(now === undefined ? Date.now() : now));
    params.set("fields[parentId][$exists]", "false");
    if (creator !== undefined && creator !== "") params.set("fields[creator]", scalar(creator, "creator"));
    params.set("page[pageNumber]", String(page));
    if (isFcTask === true) params.set("isFcTask", "true");
    return `/api/trace-task?${params}`;
  }

  function taskDetailUrl({id, isFcTask, now} = {}) {
    const params = new URLSearchParams({
      t: String(now === undefined ? Date.now() : now),
      id: scalar(id, "任务 _id"),
    });
    if (isFcTask === true) params.set("isFcTask", "true");
    return `/api/trace-task?${params}`;
  }

  // 只构造普通（非凤巢）newCuid / fragment 创建体。前端会静默清空不适用字段，这里改为直接报错保护范围。
  function createTaskBody(input, context) {
    plainObject(input, "创建参数");
    plainObject(context, "创建上下文");
    const scenario = input.scenario;
    if (scenario !== "newCuid" && scenario !== "fragment") {
      throw new TypeError("只支持 scenario=newCuid 或 fragment；禁用 feature 特征抓取及自动改窗口的旧 cuid 模式");
    }
    const allowed = new Set(["scenario", "startTime", "endTime", ...(scenario === "newCuid" ? ["cuid"] : filterFields)]);
    for (const key of Object.keys(input)) {
      if (!allowed.has(key)) {
        throw new TypeError(`${scenario} 不支持字段 ${key}；会被接口或前端清空的条件不能静默丢弃，请改用结果核对`);
      }
    }

    const creator = scalar(context.creator, "creator");
    const nowMs = context.now === undefined ? Date.now() : context.now;
    if (!Number.isSafeInteger(nowMs) || nowMs <= 0) throw new RangeError("context.now 应为毫秒时间戳");
    const startMs = explicitTimeMs(input.startTime, "startTime");
    const endMs = explicitTimeMs(input.endTime, "endTime");
    if (startMs >= endMs) throw new RangeError("startTime 必须早于 endTime");
    // 页面承诺可查最近 48 小时且不能查未来时段；提前拦截避免建出必然为空或报错的任务。
    if (startMs < nowMs - 48 * 3600 * 1000) throw new RangeError("Trace 仅支持最近 48 小时，禁止用更早窗口替代");
    if (endMs > nowMs + 5 * 60 * 1000) throw new RangeError("endTime 超出当前时间（仅允许 5 分钟时钟误差）");

    const startTime = new Date(startMs).toISOString();
    const endTime = new Date(endMs).toISOString();
    const createTime = new Date(nowMs).toISOString();
    let fields;
    if (scenario === "newCuid") {
      const cuid = scalar(input.cuid, "cuid");
      if (/[,#\s]/.test(cuid)) throw new TypeError("cuid 必须是单个值，不能含逗号、# 或空白拼接多个设备");
      fields = {
        startTime, endTime, adTitle: "", isDeeplink: "", ideaId: "", name: "", userId: "", planId: "",
        transType: "", bidType: "", cuid, mtId: "", placeId: "", pattern: "2", mode: "4",
        creator, createTime, state: 0,
      };
    } else {
      const fieldsInput = {};
      for (const key of filterFields) {
        if (input[key] === undefined || input[key] === null || input[key] === "") continue;
        if (key === "isDeeplink" && input[key] !== 0 && input[key] !== 1 && input[key] !== "0" && input[key] !== "1") {
          throw new TypeError("isDeeplink 只接受 0/1 或 '0'/'1'");
        }
        fieldsInput[key] = scalar(input[key], key);
      }
      if (!fieldsInput.ideaId && !fieldsInput.placeId && !fieldsInput.mtId) {
        throw new TypeError("片段信息查询至少需要一个精确条件：ideaId、placeId 或 mtId");
      }
      fields = {
        startTime, endTime, ...fieldsInput, cuid: "", pattern: "1", mode: "1",
        creator, createTime, state: 0,
      };
    }
    // 前端 makeReducer 的 createFunction 实际提交 { fields } 外层包裹，不是裸 fields。
    return {fields};
  }

  function deleteTaskBody({id, isFcTask} = {}) {
    return {id: scalar(id, "任务 _id"), ...(isFcTask === true ? {extendReqBodyField: {isFcTask: true}} : {})};
  }

  function mtDetailUrl({taskId, remote, traceId, protocolType = "common", isFcTask = false, instanceName = "", now} = {}) {
    // 参数名是 taskId，但值必须是任务 _id（reportId），不能填数字 traceId。与页面默认请求参数保持一致。
    const params = new URLSearchParams({
      t: String(now === undefined ? Date.now() : now),
      taskId: scalar(taskId, "taskId（任务 _id）"),
      remote: scalar(remote, "remote"),
      traceId: scalar(traceId, "traceId"),
      protocolType: protocolType === undefined || protocolType === null || protocolType === "" ? "common" : scalar(protocolType, "protocolType"),
      isFcTask: isFcTask === true ? "true" : "false",
      instanceName: instanceName === undefined || instanceName === null ? "" : String(instanceName),
    });
    return `/api/getTraceMtDetail?${params}`;
  }

  function reportUrl({reportId} = {}) {
    const params = new URLSearchParams({
      reportId: scalar(reportId, "reportId"),
      reportModalVisible: "is_1",
      mtModalVisible: "is_0",
    });
    return `${origin}/trace?${params}`;
  }

  function rowUrl({reportId, traceId, remote, index} = {}) {
    if (!((Number.isSafeInteger(index) && index >= 0) || (typeof index === "string" && /^\d+$/.test(index)))) {
      throw new TypeError("index 必须是非负整数，index=0 是有效行");
    }
    // 与页面 setStorage("trace", ...) 写入地址栏的参数一致；不把 cuid/userId 等设备或用户标识拼进链接。
    const params = new URLSearchParams({
      mtModalVisible: "is_1",
      reportId: scalar(reportId, "reportId"),
      reportModalVisible: "is_1",
      traceId: scalar(traceId, "traceId"),
      remote: scalar(remote, "remote"),
      index: String(index),
    });
    return `${origin}/trace?${params}`;
  }

  function checkExpected(value, allowedKeys, label, allowEmpty = false) {
    if (value === undefined) return;
    plainObject(value, label);
    const keys = Object.keys(value);
    if (!allowEmpty && !keys.length) throw new TypeError(`${label}不能为空对象`);
    for (const key of keys) {
      if (!allowedKeys.includes(key)) throw new TypeError(`${label}含不支持的键 ${key}，拒绝静默忽略拼写错误`);
      if (key === "minCreateTimeMs") {
        if (!Number.isSafeInteger(value[key]) || value[key] <= 0) throw new TypeError("minCreateTimeMs 须为正整数毫秒时间戳");
      } else {
        scalar(value[key], `${label}.${key}`);
      }
    }
  }

  function validateArgs(mode, args) {
    plainObject(args, "args");
    if (mode === "nativeads-page" && (!Number.isSafeInteger(args.page) || args.page < 1)) {
      throw new TypeError("nativeads-page 需要 args.page >= 1");
    }
    if (mode === "nativeads-detail" || mode === "trace-mt") {
      checkExpected(args.expected, adExpectedKeys, "args.expected");
    }
    if (mode === "trace-mt" && args.index !== undefined && (!Number.isSafeInteger(args.index) || args.index < 0)) {
      throw new TypeError("trace-mt 的 args.index 必须是非负整数");
    }
    if (mode === "task-list") {
      checkExpected(args.expected, [...taskExpectedKeys], "args.expected", true);
      if (args.excludeIds !== undefined && (!Array.isArray(args.excludeIds) || args.excludeIds.some(v => typeof v !== "string"))) {
        throw new TypeError("args.excludeIds 必须是字符串数组");
      }
      assertLimit(args.limit, 20, 200);
    }
    if (mode === "task-detail") {
      checkExpected(args.rowExpected, [...rowExpectedKeys], "args.rowExpected");
      assertLimit(args.limit, 50, 500);
    }
    if (mode === "place-map") {
      const allowed = ["placeId", "cmatch", "srcId", "productId", "limit"];
      for (const key of Object.keys(args)) if (!allowed.includes(key)) throw new TypeError(`place-map 不支持 args.${key}`);
      if (!["placeId", "cmatch", "srcId", "productId"].some(k => args[k] !== undefined && args[k] !== "")) {
        throw new TypeError("place-map 必须至少提供一个过滤条件，防止拉回全量广告位映射");
      }
      assertLimit(args.limit, 20, 100);
    }
    if (mode === "feature") {
      scalar(args.keyword, "args.keyword");
      assertLimit(args.limit, 20, 100);
    }
    if (mode === "options") assertLimit(args.limit, 50, 200);
  }

  // 以下函数体会通过 .toString() 原样嵌入 CDP Runtime.evaluate，在页面主世界执行。
  // 因此内部所有辅助函数都必须定义在函数体内部，不能依赖外层闭包变量。
  async function pageWorker(cfg) {
    function str(value) {
      if (typeof value === "string") return value;
      if (Number.isSafeInteger(value)) return String(value);
      return undefined;
    }

    // 后端 Mongo 日期多为 ISO 或 epoch；无时区的 "YYYY-MM-DD HH:mm[:ss]" 按站点本地时间 Asia/Shanghai 对齐。
    function toMs(value) {
      if (typeof value === "number" && Number.isFinite(value)) return value < 1e12 ? value * 1000 : value;
      if (typeof value === "string" && value.trim()) {
        const s = value.trim();
        if (/^\d+(\.\d+)?$/.test(s)) {
          const n = Number(s);
          return n < 1e12 ? n * 1000 : n;
        }
        let text = s;
        if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(s)) text = s.replace(" ", "T") + "+08:00";
        const ms = Date.parse(text);
        return Number.isFinite(ms) ? ms : null;
      }
      return null;
    }

    function shortMsg(value) {
      return typeof value === "string" && value ? value.slice(0, 200) : undefined;
    }

    const stateLabels = {0: "待开始", 1: "运行中", 2: "已完成", 3: "失败", 6: "任务配置中", 7: "运行中", 8: "挂起中", 9: "超出重试次数"};

    // 只用于页内比较的字段匹配；cuid 等值绝不写进返回对象。
    function taskMatches(task, expected) {
      for (const [key, value] of Object.entries(expected)) {
        if (value === undefined || value === null || value === "") continue;
        if (key === "minCreateTimeMs") {
          const cm = toMs(task.createTime);
          if (cm === null || cm < Number(value)) return false;
        } else if (key === "startTime" || key === "endTime") {
          const actualMs = toMs(task[key]);
          const expectMs = toMs(value);
          if (actualMs === null || expectMs === null || actualMs !== expectMs) return false;
        } else if (str(task[key]) !== String(value)) {
          return false;
        }
      }
      return true;
    }

    function safeTask(task) {
      const out = {};
      // state 与计数保留数值类型，方便调用方直接 t.state === 2；ID 保留字符串避免前导零或精度丢失。
      for (const key of ["state", "matchedTraceNumber", "tracedInstanceNumber", "instanceListLength"]) {
        if (typeof task[key] === "number" && Number.isFinite(task[key])) out[key] = task[key];
      }
      for (const key of ["_id", "creator", "createTime", "startTime", "endTime", "mode", "pattern", "ideaId", "placeId", "mtId", "isDeeplink"]) {
        const v = typeof task[key] === "boolean" ? task[key] : str(task[key]);
        if (v !== undefined) out[key] = v;
      }
      if (task.adTitle !== undefined && task.adTitle !== "") out.adTitle = String(task.adTitle).slice(0, 120);
      if (task.state !== undefined) out.stateText = stateLabels[task.state] || String(task.state);
      return out;
    }

    function safeRow(row) {
      const out = {};
      for (const key of ["traceId", "remote", "index", "ideaId", "placeId", "channelPage", "mtId", "osType", "isDeeplink", "transType", "bidType", "cached", "searchTime", "freshInfo", "protocolType"]) {
        const v = typeof row[key] === "boolean" ? row[key] : str(row[key]);
        if (v !== undefined) out[key] = v;
      }
      if (row.adTitle !== undefined && row.adTitle !== null) out.adTitle = String(row.adTitle).slice(0, 120);
      return out;
    }

    // 与 scripts/check-ad.js 完全相同的同一广告/同一素材核验规则，内嵌以保证在页面主世界独立执行。
    function matchAds(req, expected) {
      function asText(value) {
        if (Number.isSafeInteger(value)) return String(value);
        return typeof value === "string" && value.trim() && value === value.trim() ? value : null;
      }
      const keys = Object.keys(expected);
      if (!keys.length) return {status: "unknown"};
      if (!Array.isArray(req?.ads) || !req.ads.length) return {status: "unknown"};
      const needExt = keys.includes("mts") || keys.includes("cmatch");
      let incomplete = false;
      let hit;
      for (const [adIndex, ad] of req.ads.entries()) {
        const entries = needExt && Array.isArray(ad?.adm) && ad.adm.length ? ad.adm : [null];
        for (const [admIndex, adm] of entries.entries()) {
          let missing = false;
          const conflict = keys.some(key => {
            const owner = key === "mts" || key === "cmatch" ? adm?.ext : ad;
            const actual = asText(owner?.[key]);
            if (actual === null) missing = true;
            return actual !== null && actual !== String(expected[key]);
          });
          if (conflict) continue;
          if (missing) {
            incomplete = true;
            continue;
          }
          if (hit) return {status: "ambiguous"};
          hit = {status: "match", adIndex};
          if (needExt) hit.admIndex = admIndex;
        }
      }
      return hit ?? {status: incomplete ? "unknown" : "mismatch"};
    }

    function rowMatches(row, expected) {
      for (const [key, value] of Object.entries(expected || {})) {
        if (value === undefined || value === null || value === "") continue;
        if (str(row[key]) !== String(value)) return false;
      }
      return true;
    }

    function parseMaybeJson(value) {
      if (typeof value !== "string") return value;
      try { return JSON.parse(value); } catch (_) { return null; }
    }

    // 所有模式只输出白名单投影；业务错误与网络/解析错误一律 ok:false，绝不伪装成空列表。
    function project(payload, cfg) {
      const data = payload.data;
      const a = cfg.args || {};
      switch (cfg.mode) {
        case "errno": {
          let id;
          if (typeof data === "string" || Number.isSafeInteger(data)) id = String(data);
          else id = str(data?._id) || str(data?.id) || str(payload._id) || str(payload.id);
          return id !== undefined ? {id} : {};
        }
        case "user-info":
          return {name: str(data?.name), userName: str(data?.userName)};
        case "options": {
          const limit = a.limit || 50;
          const shapeItem = item => {
            if (typeof item === "string" || Number.isSafeInteger(item)) return String(item);
            if (!item || typeof item !== "object") return null;
            const out = {};
            for (const k of ["value", "label", "text", "name", "id", "key"]) {
              const v = str(item[k]);
              if (v !== undefined) out[k] = v;
            }
            return Object.keys(out).length ? out : null;
          };
          if (Array.isArray(data)) {
            return {kind: "array", total: data.length, items: data.slice(0, limit).map(shapeItem).filter(Boolean), truncated: data.length > limit};
          }
          if (data && typeof data === "object") {
            const groups = {};
            for (const [key, val] of Object.entries(data).slice(0, 12)) {
              if (Array.isArray(val)) groups[key] = {total: val.length, items: val.slice(0, limit).map(shapeItem).filter(Boolean)};
            }
            return {kind: "object", dataKeys: Object.keys(data).slice(0, 30), groups};
          }
          return {kind: typeof data, dataKeys: []};
        }
        case "nativeads-page": {
          if (!Array.isArray(data?.items) || !Number.isSafeInteger(payload.info?.total) || payload.info?.current !== a.page) {
            throw new Error("列表分页或结构不一致");
          }
          const rows = data.items.map(item => {
            const row = {_id: str(item?._id), product: str(item?.product)};
            for (const key of ["src", "placeId", "mts", "osType", "mainAppver", "isDeeplink"]) {
              const v = str(item?.[key]);
              if (v !== undefined) row[key] = v;
            }
            return row;
          });
          return {current: payload.info.current, total: payload.info.total, rows};
        }
        case "nativeads-detail": {
          const item = Array.isArray(data) ? data[0] : data;
          if (!item || typeof item !== "object") throw new Error("详情结构不一致");
          const out = {};
          for (const key of ["_id", "product", "src", "placeId", "mts", "osType", "mainAppver"]) {
            const v = str(item[key]);
            if (v !== undefined) out[key] = v;
          }
          if (a.expected) {
            const req = parseMaybeJson(item.req);
            out.match = matchAds(req, a.expected);
          }
          return out;
        }
        case "task-list": {
          if (!Array.isArray(data)) throw new Error("任务列表 data 不是数组");
          const limit = a.limit || 20;
          const hasExpected = a.expected && Object.keys(a.expected).length > 0;
          const exclude = new Set(Array.isArray(a.excludeIds) ? a.excludeIds : []);
          const byTimeDesc = (x, y) => (toMs(y.createTime) ?? 0) - (toMs(x.createTime) ?? 0);
          const matchedAll = hasExpected ? data.filter(t => t && taskMatches(t, a.expected)).sort(byTimeDesc) : [];
          const newAll = hasExpected ? matchedAll.filter(t => !exclude.has(str(t._id) || "")) : [];
          return {
            current: payload.info?.current ?? null,
            total: payload.info?.total ?? null,
            pageCount: data.length,
            tasks: data.slice(0, limit).map(safeTask),
            matchedInPage: hasExpected ? matchedAll.length : null,
            matches: matchedAll.slice(0, limit).map(safeTask),
            newInPage: hasExpected && Array.isArray(a.excludeIds) ? newAll.length : null,
            newMatches: newAll.slice(0, limit).map(safeTask),
            truncated: data.length > limit || matchedAll.length > limit || newAll.length > limit,
          };
        }
        case "task-detail": {
          if (!data || typeof data !== "object") throw new Error("任务详情 data 不是对象");
          const raw = Array.isArray(data.traceResult) ? data.traceResult : [];
          const filtered = a.rowExpected ? raw.filter(r => r && rowMatches(r, a.rowExpected)) : raw;
          const limit = a.limit || 50;
          const traceIds = new Set(raw.map(r => str(r?.traceId)).filter(Boolean));
          const traced = typeof data.tracedInstanceNumber === "number" ? data.tracedInstanceNumber : null;
          const totalInst = typeof data.instanceListLength === "number" && data.instanceListLength > 0 ? data.instanceListLength : null;
          return {
            task: safeTask(data),
            state: data.state ?? null,
            stateText: stateLabels[data.state] || (data.state !== undefined ? String(data.state) : "未知"),
            done: data.state === 2,
            failed: data.state === 3 || data.state === 9,
            terminal: data.state === 2 || data.state === 3 || data.state === 9,
            progress: {traced, total: totalInst, percent: traced !== null && totalInst !== null ? Math.floor(traced / totalInst * 100) : null},
            counts: {rawRows: raw.length, distinctTraceIds: traceIds.size, matchedTraceNumber: data.matchedTraceNumber ?? null},
            filteredCount: filtered.length,
            returnedRows: Math.min(filtered.length, limit),
            truncated: filtered.length > limit,
            rows: filtered.slice(0, limit).map(safeRow),
          };
        }
        case "trace-mt": {
          if (!data || typeof data !== "object") throw new Error("原始请求结构不一致");
          let flat = [];
          if (data.request_info || data.channel_page) {
            if (Array.isArray(data.src_list)) {
              for (const src of data.src_list) for (const ad of src?.ad_list || []) flat.push(ad);
            } else if (Array.isArray(data.ads)) {
              flat = data.ads.slice();
            }
          } else if (Array.isArray(data.ads)) {
            flat = data.ads.slice();
          }
          const index = a.index || 0;
          const ad = flat[index];
          if (!ad || typeof ad !== "object") return {found: false, adCount: flat.length, index};
          const adInfo = {};
          for (const [key, value] of [["ideaId", ad.ideaId], ["placeId", ad.placeId], ["planId", ad.planId], ["unitId", ad.unitId], ["mts", ad.ext?.mts ?? ad.mts], ["cmatch", ad.ext?.cmatch ?? ad.cmatch]]) {
            const v = str(value);
            if (v !== undefined) adInfo[key] = v;
          }
          const out = {found: true, adCount: flat.length, index, ad: adInfo};
          if (a.expected) out.match = matchAds({ads: [ad]}, a.expected);
          return out;
        }
        case "place-map": {
          if (!data || typeof data !== "object") throw new Error("getPlaceMap data 不是对象");
          const limit = a.limit || 20;
          const all = Object.values(data).filter(item => {
            if (!item || typeof item !== "object") return false;
            if (a.placeId !== undefined && a.placeId !== "" && str(item.placeId) !== String(a.placeId)) return false;
            if (a.cmatch !== undefined && a.cmatch !== "" && str(item.mingtouCmatch) !== String(a.cmatch)) return false;
            if (a.srcId !== undefined && a.srcId !== "" && str(item.srcId) !== String(a.srcId)) return false;
            if (a.productId !== undefined && a.productId !== "" && str(item.productId) !== String(a.productId)) return false;
            return true;
          });
          const keys = ["placeId", "srcId", "mingtouCmatch", "productId", "productName", "osType", "shortPlaceName", "placeName"];
          const rows = all.slice(0, limit).map(item => {
            const out = {};
            for (const k of keys) {
              const v = str(item[k]);
              if (v !== undefined) out[k] = v;
            }
            return out;
          });
          return {totalMatched: all.length, returned: rows.length, truncated: all.length > rows.length, rows};
        }
        case "feature": {
          if (!Array.isArray(data)) throw new Error("feature data 不是数组");
          const kw = String(a.keyword).toLowerCase();
          const limit = a.limit || 20;
          const all = data.filter(item => item && (String(item.name || "").toLowerCase().includes(kw) || String(item.desc || "").toLowerCase().includes(kw)));
          return {
            totalMatched: all.length,
            returned: Math.min(all.length, limit),
            truncated: all.length > limit,
            rows: all.slice(0, limit).map(item => ({name: str(item.name), desc: str(item.desc)})).map(r => {
              if (r.name === undefined) delete r.name;
              if (r.desc === undefined) delete r.desc;
              return r;
            }),
          };
        }
        default:
          throw new Error("未知裁剪模式");
      }
    }

    if (location.origin !== "https://render.baidu-int.com") {
      return {ok: false, stage: "guard", error: "wrong-origin"};
    }
    const headers = {Accept: "application/json"};
    const init = {method: cfg.method, credentials: "same-origin", redirect: "error", headers};
    if (cfg.hasBody) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(cfg.body);
    }

    let response;
    try {
      response = await fetch(cfg.url, init);
    } catch (error) {
      // 不回传可能带完整 URL 的 error.message；POST 超时也由外层按“可能已受理”处理。
      return {ok: false, stage: "fetch", error: error?.name || "fetch-error"};
    }
    const httpStatus = response.status;
    const contentType = response.headers.get("content-type") || "";
    let text = "";
    try {
      text = await response.text();
    } catch (_) {
      return {ok: false, httpStatus, stage: "read", error: "read-failed"};
    }
    let payload = null;
    try {
      payload = text ? JSON.parse(text) : null;
    } catch (_) {
      return {ok: false, httpStatus, stage: "parse", error: "non-json-response", contentType: contentType.slice(0, 80)};
    }
    if (!response.ok || !payload || typeof payload !== "object" || payload.errno !== 0) {
      return {
        ok: false, httpStatus, stage: response.ok ? "business" : "http",
        errno: payload?.errno ?? null, errmsg: shortMsg(payload?.errmsg),
      };
    }
    try {
      const projected = project(payload, cfg);
      const serialized = JSON.stringify(projected);
      if (serialized.length > cfg.maxChars) {
        return {ok: false, httpStatus, stage: "project", error: "projected-result-too-large", size: serialized.length};
      }
      return {ok: true, httpStatus, data: projected};
    } catch (error) {
      return {ok: false, httpStatus, stage: "project", error: String(error?.message || "projection-failed").slice(0, 160)};
    }
  }

  function buildFetchExpression({method = "GET", url, body, mode = "errno", args = {}, maxChars = 120000} = {}) {
    if (typeof url !== "string" || !url.startsWith("/api/") || url.startsWith("//") || url.includes("://") || /[\s\\"'<>]/.test(url)) {
      throw new TypeError("url 必须是无空白、引号和反斜杠的相对同源 /api/... 地址");
    }
    const verb = String(method).toUpperCase();
    if (!["GET", "POST", "DELETE"].includes(verb)) throw new TypeError("只支持 GET、POST、DELETE");
    if (verb === "GET" && body !== undefined && body !== null) throw new TypeError("GET 请求不应携带 body，请改用查询参数");
    if (!modes.has(mode)) throw new TypeError(`未知 mode: ${mode}`);
    if (!Number.isSafeInteger(maxChars) || maxChars < 1000 || maxChars > 500000) {
      throw new RangeError("maxChars 须在 1000..500000 之间");
    }
    validateArgs(mode, args);
    const cfg = {method: verb, url, body: body === undefined ? null : body, hasBody: body !== undefined && body !== null, mode, args, maxChars};
    // 所有动态数据只经 JSON.stringify 作为数据参数传入，用户文本不会成为可执行代码。
    return `(${pageWorker.toString()})(${JSON.stringify(cfg)})`;
  }

  return {
    taskListUrl, taskDetailUrl, createTaskBody, deleteTaskBody,
    mtDetailUrl, reportUrl, rowUrl, buildFetchExpression,
  };
})();
