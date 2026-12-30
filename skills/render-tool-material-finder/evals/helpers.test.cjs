// 离线回归只加载本地页内函数和虚构数据，不提供网络、浏览器会话或真实设备。
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

// 模拟同一页面函数的局部作用域，直接运行交付的脚本，避免测试和脚本各维护一份实现。
const source = ["nativeads", "check-ad", "stub-state", "render-api"]
  .map(name => readFileSync(join(__dirname, "..", "scripts", `${name}.js`), "utf8"))
  .join("\n");
const {nativeAds, checkAd, stubState, renderApi} = vm.runInNewContext(
  `(() => { ${source}\nreturn {nativeAds, checkAd, stubState, renderApi}; })()`, {URL, URLSearchParams},
);
const query = {product: "sample", src: "001", mts: "16518_16545", placeId: "100"};
const row = {...query, _id: "record-7", text: "private", req: {secret: "private"}};

test("列表严格遵守必填关系，禁止丢弃未知筛选项", () => {
  for (const filters of [{text: "ideaId$:11"}, {src: "1", mts: "2"}, {product: "p", feature: "a"},
    {product: "p", src: "1"}, {...query, cmatch: "719"}, {...query, placeId: ["100", "101"]}]) {
    assert.throws(() => nativeAds.list(filters));
  }
  assert.throws(() => nativeAds.list(query, 0));
  assert.throws(() => nativeAds.list({...query, placeId: Number.MAX_SAFE_INTEGER + 1}));
});

test("按特征查询时不强加样式，保留 0 和完整关键字", () => {
  const text = "ideaId$:11#placeId$:100";
  const url = new URL(nativeAds.list({...query, feature: "isVideoMts", mts: "", isDeeplink: 0, text}, 2),
    "https://example.invalid");
  assert.equal(url.hash, "");
  assert.equal(url.searchParams.get("text"), text);
  assert.equal(url.searchParams.get("src"), "001");
  assert.equal(url.searchParams.get("placeId"), "100");
  assert.equal(url.searchParams.get("pn"), "2");
  assert.equal(url.searchParams.get("isDeeplink"), "0");
  assert.equal(url.searchParams.has("mts"), false);
});

test("业务错误、旧页、缺失字段和提前空页不会变成零命中", () => {
  const empty = {errno: 0, info: {current: 1, total: 0}, data: {items: [], total: 0}};
  assert.equal(nativeAds.readPage(empty, 1).total, 0);
  assert.throws(() => nativeAds.readPage({...empty, errno: 1001}, 1));
  assert.throws(() => nativeAds.readPage(empty, 2));
  assert.throws(() => nativeAds.readPage({...empty, info: {}}, 1));
  assert.throws(() => nativeAds.readPage({...empty, info: {current: 1, total: 9}}, 1));
  assert.throws(() => nativeAds.readPage({errno: 0, info: {current: 1, total: 9}, data: {items: [], total: 9}}, 1));
});

test("分页只返回允许的定位字段，保留总数、广告位和零值", () => {
  const response = {errno: 0, info: {current: 1, total: 12}, data: {items: [{...row, isDeeplink: 0}], total: 12}};
  const result = nativeAds.readPage(response, 1);
  assert.equal(result.total, 12);
  assert.equal(result.rows.length, 1);
  assert.equal(result.rows[0].placeId, row.placeId);
  assert.equal(result.rows[0].isDeeplink, "0");
  assert.equal(JSON.stringify(result).includes("private"), false);
});

test("详情 API 同时需要记录 ID 和产品线，页面保留组合样式且不泄露请求", () => {
  assert.throws(() => nativeAds.detail({_id: "only"}));
  assert.throws(() => nativeAds.page(query));
  const detail = new URL(nativeAds.detail(row), "https://example.invalid");
  assert.equal(detail.searchParams.get("mode"), "oneWithExtInfo");
  assert.equal(detail.searchParams.get("product"), row.product);
  assert.equal(detail.searchParams.get("_id"), row._id);
  const page = new URL(nativeAds.page(row));
  assert.equal(page.pathname, "/nativeadsMetimaterial");
  assert.equal(page.searchParams.get("mtId"), row._id);
  assert.equal(page.searchParams.get("mtModalVisible"), "is_1");
  assert.equal(page.searchParams.get("mts"), row.mts);
  assert.equal(page.searchParams.get("placeId"), row.placeId);
  assert.equal(page.href.includes("private"), false);
});

const expected = {ideaId: "11", placeId: "100", cmatch: "719", mts: "16518_16545"};
const ad = {ideaId: 11, placeId: 100, adm: [{ext: {cmatch: 719, mts: "16518_16545"}}]};

test("目标位于后续广告和后续素材时能定位到同一处", () => {
  const result = checkAd({ads: [{...ad, ideaId: 110}, {...ad, adm: [{ext: {cmatch: 1501}}, ...ad.adm]}]}, expected);
  assert.equal(result.status, "match");
  assert.equal(result.adIndex, 1);
  assert.equal(result.admIndex, 1);
});

test("禁止将两条广告的创意和广告位拼成命中", () => {
  const ads = [{...ad, placeId: 101}, {...ad, ideaId: 110}];
  assert.equal(checkAd({ads}, expected).status, "mismatch");
});

test("禁止跨素材拼接样式和 cmatch，主样式不能替代完整组合", () => {
  const adm = [{ext: {cmatch: 719, mts: "16518"}}, {ext: {cmatch: 1501, mts: "16518_16545"}}];
  assert.equal(checkAd({ads: [{...ad, adm}]}, expected).status, "mismatch");
});

test("不接受子串、前导零丢失或超出安全精度的 ID", () => {
  assert.equal(checkAd({ads: [ad]}, {ideaId: "011"}).status, "mismatch");
  assert.equal(checkAd({ads: [ad]}, {ideaId: "1"}).status, "mismatch");
  const longId = "9007199254740993";
  assert.equal(checkAd({ads: [{ideaId: longId}]}, {ideaId: longId}).status, "match");
  assert.equal(checkAd({ads: [{ideaId: Number(longId)}]}, {ideaId: longId}).status, "unknown");
});

test("缺字段与多处匹配都不自动选择第一条", () => {
  assert.equal(checkAd({}, expected).status, "unknown");
  assert.equal(checkAd({ads: [{...ad, adm: []}]}, expected).status, "unknown");
  assert.equal(checkAd({ads: [ad, ad]}, expected).status, "ambiguous");
  assert.throws(() => checkAd({ads: [ad]}, {}));
  assert.throws(() => checkAd({ads: [ad]}, {ideaId: 11, eid: 22}));
});

test("设备双标识按渲染返回去重，同时识别其他桩", () => {
  const device = {cuid: "test-a", baiduid: "test-b"};
  const state = stubState({target: ["test-a", "test-b"], other: ["test-b"], ignored: ["test-ab"]}, device, "target");
  assert.equal(state.status, "known");
  assert.equal(state.count, 2);
  assert.equal(state.targetConnected, true);
  assert.deepEqual(Object.keys(state).sort(), ["count", "status", "targetConnected"]);
});

test("丢失状态、设备不明、映射异常与已确认的空映射分开处理", () => {
  const device = {cuid: "test-a"};
  assert.equal(stubState(null, device, "target").status, "unknown");
  assert.equal(stubState({}, {}, "target").status, "unknown");
  assert.equal(stubState({target: ["test-a"], other: null}, device, "target").status, "unknown");
  assert.equal(stubState({}, device, "target").count, 0);
  assert.equal(stubState({other: ["test-a"]}, device, "target").targetConnected, false);
});

// 在离线沙箱中执行生成给 CDP Runtime.evaluate 的表达式，验证真实页内 worker 而不是另写一份投影逻辑。
async function runInPage(expression, {origin = "https://render.baidu-int.com", fetchImpl} = {}) {
  return await vm.runInNewContext(expression, {location: {origin}, fetch: fetchImpl, URLSearchParams});
}

function jsonResponse(body, {status = 200, contentType = "application/json"} = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {get: () => contentType},
    text: async () => (typeof body === "string" ? body : JSON.stringify(body)),
  };
}

// 模拟 CDP 未开启时从同源辅助页读回 JSON 后，在 Node REPL 内复用同一表达式裁剪的路径。
async function projectLocal(expression, payload) {
  const mockFetch = async () => jsonResponse(payload);
  return await new Function("fetch", "location", `return (${expression});`)(mockFetch, {origin: "https://render.baidu-int.com"});
}

const NOW = Date.parse("2026-12-30T12:00:00.000Z"); // 北京时间 2026-12-30 20:00

test("Trace 任务地址使用前端一致的嵌套括号编码并控制 isFcTask", () => {
  const list = renderApi.taskListUrl({page: 2, creator: "张 三", isFcTask: true, now: 12345});
  assert.equal(
    list,
    "/api/trace-task?t=12345&fields%5BparentId%5D%5B%24exists%5D=false&fields%5Bcreator%5D=%E5%BC%A0+%E4%B8%89&page%5BpageNumber%5D=2&isFcTask=true",
  );
  const nonFc = new URL(renderApi.taskListUrl({page: 1, now: 1}), "https://example.invalid");
  assert.equal(nonFc.searchParams.has("isFcTask"), false);
  assert.equal(nonFc.searchParams.get("fields[parentId][$exists]"), "false");

  const detail = new URL(renderApi.taskDetailUrl({id: "task-1", now: 99}), "https://example.invalid");
  assert.equal(detail.searchParams.get("id"), "task-1");
  assert.throws(() => renderApi.taskDetailUrl({id: ""}));
});

test("创建体只支持普通 newCuid/fragment，拒绝静默清空或拼接条件", () => {
  const windowInput = {startTime: "2026-12-30T08:00:00+08:00", endTime: "2026-12-30T12:00:00+08:00"};
  const cuidBody = renderApi.createTaskBody({scenario: "newCuid", ...windowInput, cuid: "ABC123"}, {creator: "me", now: NOW});
  assert.deepEqual(JSON.parse(JSON.stringify(cuidBody)), {
    fields: {
      startTime: "2026-12-30T00:00:00.000Z",
      endTime: "2026-12-30T04:00:00.000Z",
      adTitle: "", isDeeplink: "", ideaId: "", name: "", userId: "", planId: "",
      transType: "", bidType: "", cuid: "ABC123", mtId: "", placeId: "",
      pattern: "2", mode: "4", creator: "me", createTime: "2026-12-30T12:00:00.000Z", state: 0,
    },
  });

  const frag = renderApi.createTaskBody(
    {scenario: "fragment", ...windowInput, ideaId: "001234567890123", isDeeplink: 0},
    {creator: "me", now: NOW},
  );
  assert.equal(frag.fields.ideaId, "001234567890123");
  assert.equal(frag.fields.isDeeplink, "0");
  assert.equal(frag.fields.cuid, "");
  assert.equal(frag.fields.mode, "1");
  assert.equal(frag.fields.pattern, "1");

  // 任何会被前端清空的字段都必须报错，不能假装已经按条件过滤。
  assert.throws(() => renderApi.createTaskBody({scenario: "newCuid", ...windowInput, cuid: "A", placeId: "100"}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({scenario: "newCuid", ...windowInput, cuid: "A,B"}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({scenario: "fragment", ...windowInput, ideaId: "1", cuid: "A"}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({scenario: "fragment", ...windowInput, adTitle: "x"}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({scenario: "feature", ...windowInput, cuid: "A"}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({scenario: "fragment", ...windowInput, ideaId: "1", featureFetchNumber: 10}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({scenario: "fragment", startTime: "2026-12-28T00:00:00+08:00", endTime: "2026-12-29T00:00:00+08:00", ideaId: "1"}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({scenario: "fragment", startTime: "2026-12-30T12:00:00+08:00", endTime: "2026-12-30T08:00:00+08:00", ideaId: "1"}, {creator: "me", now: NOW}));
  assert.throws(() => renderApi.createTaskBody({
    scenario: "fragment", startTime: "2026-12-30 08:00", endTime: "2026-12-30 12:00", ideaId: "1",
  }, {creator: "me", now: NOW}));
});

test("报告、行直达与原始请求地址区分 reportId、taskId 与样式 mtId 且不带用户标识", () => {
  const report = new URL(renderApi.reportUrl({reportId: "r1"}));
  assert.equal(report.searchParams.get("reportModalVisible"), "is_1");
  assert.equal(report.searchParams.get("mtModalVisible"), "is_0");

  const row = new URL(renderApi.rowUrl({reportId: "r1", traceId: "1798404070929_9336", remote: "10.0.0.1:8001", index: 0}));
  assert.equal(row.searchParams.get("index"), "0");
  assert.equal(row.searchParams.get("mtModalVisible"), "is_1");
  assert.equal(row.searchParams.get("reportModalVisible"), "is_1");
  assert.throws(() => renderApi.rowUrl({reportId: "r1", traceId: "t", remote: "10.0.0.1:8001"}));

  const mt = new URL(renderApi.mtDetailUrl({taskId: "r1", remote: "10.0.0.1:8001", traceId: "t", now: 1}), "https://example.invalid");
  assert.equal(mt.searchParams.get("taskId"), "r1");
  assert.equal(mt.searchParams.get("protocolType"), "common");
  assert.equal(mt.searchParams.get("isFcTask"), "false");
  assert.deepEqual(JSON.parse(JSON.stringify(renderApi.deleteTaskBody({id: "r1", isFcTask: true}))), {
    id: "r1", extendReqBodyField: {isFcTask: true},
  });
});

test("buildFetchExpression 拦截跨源地址、未知参数和危险模式，不拼可执行用户文本", () => {
  for (const url of ["https://evil.example/api/x", "//evil.example/api/x", "/api/x?a=';alert(1)//", "/api/x y"]) {
    assert.throws(() => renderApi.buildFetchExpression({url}));
  }
  assert.throws(() => renderApi.buildFetchExpression({url: "/api/getPlaceMap", method: "GET", body: {a: 1}}));
  assert.throws(() => renderApi.buildFetchExpression({url: "/api/getPlaceMap", mode: "raw"}));
  assert.throws(() => renderApi.buildFetchExpression({url: "/api/trace-task", mode: "task-list", args: {expected: {cuiid: "A"}}}));
  assert.throws(() => renderApi.buildFetchExpression({url: "/api/getPlaceMap", mode: "place-map", args: {}}));
  assert.throws(() => renderApi.buildFetchExpression({url: "/api/feature", mode: "feature", args: {}}));

  // 恶意字符串只作为 JSON 数据存在，运行时不会被当成脚本执行。
  const attack = "x'); globalThis.__pwned = true; ('";
  const expr = renderApi.buildFetchExpression({url: "/api/trace-task?t=1", method: "POST", body: {fields: {ideaId: attack}}, mode: "errno"});
  let sentBody;
  return runInPage(expr, {
    fetchImpl: async (_u, init) => {
      sentBody = JSON.parse(init.body);
      return jsonResponse({errno: 0, data: null});
    },
  }).then(res => {
    assert.equal(res.ok, true);
    assert.equal(sentBody.fields.ideaId, attack);
  });
});

test("页内 worker 强制同源 fetch 并正确处理 HTTP、非 JSON、业务错误与过大结果", async () => {
  const url = renderApi.taskListUrl({page: 1, now: 1});
  const guardExpr = renderApi.buildFetchExpression({url, mode: "task-list"});
  let called = 0;
  const guard = await runInPage(guardExpr, {
    origin: "https://evil.example",
    fetchImpl: async () => { called += 1; return jsonResponse({errno: 0, data: []}); },
  });
  assert.equal(guard.ok, false);
  assert.equal(called, 0);

  let seenInit;
  const createExpr = renderApi.buildFetchExpression({
    url: "/api/trace-task?t=1", method: "POST", body: {fields: {ideaId: "x');alert(1)//"}}, mode: "errno",
  });
  const created = await runInPage(createExpr, {
    fetchImpl: async (u, init) => { seenInit = {u, init}; return jsonResponse({errno: 0, data: {_id: "new-id"}}); },
  });
  assert.equal(seenInit.u, "/api/trace-task?t=1");
  assert.equal(seenInit.init.credentials, "same-origin");
  assert.equal(seenInit.init.redirect, "error");
  assert.equal(seenInit.init.headers["Content-Type"], "application/json");
  assert.equal(JSON.parse(seenInit.init.body).fields.ideaId, "x');alert(1)//");
  assert.equal(created.data.id, "new-id");

  // 业务 errno 非 0、登录页 HTML、401 都不能伪装成“0 个任务/0 条结果”。
  for (const fetchImpl of [
    async () => jsonResponse({errno: 1001, errmsg: "bad filter"}),
    async () => jsonResponse("<html>login</html>", {contentType: "text/html"}),
    async () => jsonResponse({errno: 403}, {status: 403}),
    async () => { throw Object.assign(new Error("network https://secret"), {name: "TypeError"}); },
  ]) {
    const fail = await runInPage(renderApi.buildFetchExpression({url, mode: "task-list"}), {fetchImpl});
    assert.equal(fail.ok, false);
    assert.equal("data" in fail, false);
    assert.equal(JSON.stringify(fail).includes("https://secret"), false);
  }

  const bigExpr = renderApi.buildFetchExpression({
    url: "/api/user-info", mode: "user-info", maxChars: 1000,
  });
  const tooBig = await runInPage(bigExpr, {fetchImpl: async () => jsonResponse({errno: 0, data: {name: "n".repeat(2000)}})});
  assert.equal(tooBig.ok, false);
  assert.equal(tooBig.error, "projected-result-too-large");
});

test("任务列表查重与新建差集在页内完成且不泄露 cuid/userId", async () => {
  const secretCuid = "SECRET_DEVICE_CUID_001";
  const startMs = Date.parse("2026-12-30T08:00:00+08:00");
  const tasks = [
    {_id: "old-match", creator: "me", mode: 4, pattern: "2", startTime: startMs, cuid: secretCuid, userId: "u1", createTime: "2026-12-30T11:00:00.000Z", state: 2},
    {_id: "new-match", creator: "me", mode: "4", pattern: "2", startTime: startMs, cuid: secretCuid, userId: "u2", createTime: NOW, state: 1},
    {_id: "other-cuid", creator: "me", mode: 4, pattern: "2", cuid: "OTHER", userId: "u3", createTime: NOW, state: 2},
  ];
  const expr = renderApi.buildFetchExpression({
    url: renderApi.taskListUrl({page: 1, creator: "me", now: 1}),
    mode: "task-list",
    args: {
      expected: {creator: "me", mode: "4", pattern: "2", startTime: "2026-12-30T00:00:00.000Z", cuid: secretCuid},
      excludeIds: ["old-match"],
      limit: 10,
    },
  });
  const res = await projectLocal(expr, {errno: 0, info: {current: 1, total: 3}, data: tasks});
  assert.equal(res.ok, true);
  // 数据里的 epoch 毫秒与 expected 里的 UTC ISO 字符串是同一时刻，匹配成功即证明跨格式时间对比生效。
  assert.equal(res.data.matchedInPage, 2);
  assert.equal(res.data.newInPage, 1);
  assert.equal(res.data.newMatches[0]._id, "new-match");
  const dumped = JSON.stringify(res);
  assert.equal(dumped.includes(secretCuid), false);
  assert.equal(dumped.includes("u1"), false);
});

test("任务详情区分终态、原始行与去重 traceId，并按 rowExpected 过滤", async () => {
  const payload = {
    errno: 0,
    data: {
      _id: "r1", state: 2, tracedInstanceNumber: 4, instanceListLength: 4, matchedTraceNumber: 99,
      traceResult: [
        {traceId: "t1", remote: "10.0.0.1:1", index: 0, ideaId: "11", placeId: "100", mtId: "16518", cuid: "SECRET", userId: "u1"},
        {traceId: "t1", remote: "10.0.0.1:1", index: 1, ideaId: "12", placeId: "100", mtId: "16518", cuid: "SECRET", userId: "u2"},
        {traceId: "t2", remote: "10.0.0.2:1", index: 0, ideaId: "99", placeId: "200", mtId: "16532", cuid: "SECRET2"},
      ],
    },
  };
  const expr = renderApi.buildFetchExpression({
    url: renderApi.taskDetailUrl({id: "r1", now: 1}), mode: "task-detail",
    args: {rowExpected: {ideaId: "12", placeId: "100"}, limit: 10},
  });
  const res = await runInPage(expr, {fetchImpl: async () => jsonResponse(payload)});
  assert.equal(res.data.done, true);
  assert.equal(res.data.terminal, true);
  assert.equal(res.data.counts.rawRows, 3);
  assert.equal(res.data.counts.distinctTraceIds, 2);
  assert.equal(res.data.filteredCount, 1);
  assert.equal(res.data.rows[0].index, "1");
  assert.equal(JSON.stringify(res).includes("SECRET"), false);
  assert.equal(JSON.stringify(res).includes("u1"), false);

  const running = await projectLocal(expr, {errno: 0, data: {_id: "r1", state: 7, traceResult: []}});
  assert.equal(running.data.terminal, false);
  assert.equal(running.data.done, false);
});

test("原始请求按展平 index 取广告并做同素材核验，不回传完整请求", async () => {
  const ad1 = {ideaId: 101, placeId: 200, adm: [{ext: {cmatch: 1501, mts: "16518"}}]};
  const ad2 = {ideaId: 101, placeId: 100, adm: [{ext: {cmatch: 719, mts: "16518_16545", secretToken: "s"}}], title: "PRIVATE"};
  const expr = renderApi.buildFetchExpression({
    url: renderApi.mtDetailUrl({taskId: "r1", remote: "10.0.0.1:1", traceId: "t1", now: 1}),
    mode: "trace-mt",
    args: {index: 1, expected: {ideaId: "101", placeId: "100", mts: "16518_16545", cmatch: "719"}},
  });
  const res = await runInPage(expr, {fetchImpl: async () => jsonResponse({errno: 0, data: {ads: [ad1, ad2]}})});
  assert.equal(res.data.match.status, "match");
  assert.equal(res.data.ad.placeId, "100");
  assert.equal(JSON.stringify(res).includes("PRIVATE"), false);
  assert.equal(JSON.stringify(res).includes("secretToken"), false);

  // src_list 展平结构也按同一 index 规则取第 1 个广告，不会误取 ads[0]。
  const grouped = await projectLocal(expr, {
    errno: 0,
    data: {channel_page: "x", src_list: [{ad_list: [ad1]}, {ad_list: [ad2]}]},
  });
  assert.equal(grouped.data.match.status, "match");
  const outOfRange = await projectLocal(expr, {errno: 0, data: {ads: [ad1]}});
  assert.equal(outOfRange.data.found, false);
});

test("NativeAds、映射、特征、选项与 user-info 模式只回传白名单字段", async () => {
  const run = async (url, mode, args, payload) => {
    const expr = renderApi.buildFetchExpression({url, mode, args});
    return projectLocal(expr, payload);
  };
  const up = await run("/api/user-info", "user-info", {}, {errno: 0, data: {name: "me", userName: "me2", deviceMap: {secret: "cuid"}}});
  assert.deepEqual(JSON.parse(JSON.stringify(up.data)), {name: "me", userName: "me2"});

  const page = await run("/api/getMtDetail", "nativeads-page", {page: 1}, {
    errno: 0, info: {current: 1, total: 1},
    data: {total: 1, items: [{_id: "m1", product: "shoubaiapp", mts: "16518", req: {private: 1}}]},
  });
  assert.equal(page.data.rows[0]._id, "m1");
  assert.equal(JSON.stringify(page).includes("private"), false);
  const wrongPage = await run("/api/getMtDetail", "nativeads-page", {page: 2}, {
    errno: 0, info: {current: 1, total: 1}, data: {items: []},
  });
  assert.equal(wrongPage.ok, false);

  const pm = await run("/api/getPlaceMap", "place-map", {cmatch: "719", limit: 1}, {
    errno: 0,
    data: {
      p1: {placeId: "p1", mingtouCmatch: "719", srcId: "1306", placeName: "A"},
      p2: {placeId: "p2", mingtouCmatch: "719", srcId: "1306", placeName: "B"},
      p3: {placeId: "p3", mingtouCmatch: "1501", srcId: "1306", placeName: "C"},
    },
  });
  assert.equal(pm.data.totalMatched, 2);
  assert.equal(pm.data.rows.length, 1);
  assert.equal(pm.data.truncated, true);

  const feat = await run("/api/feature", "feature", {keyword: "视频", limit: 5}, {
    errno: 0, data: [{name: "isVideoMts", desc: "是否视频样式"}, {name: "isDeeplink", desc: "是否直达"}],
  });
  assert.equal(feat.data.totalMatched, 1);
  assert.equal(feat.data.rows[0].name, "isVideoMts");

  const opts = await run("/api/nativeads-getMetiMtCat", "options", {limit: 10}, {
    errno: 0, data: {mts: [{value: "16518", label: "大图视频"}], extraObj: {keepOut: true}},
  });
  assert.equal(opts.data.kind, "object");
  assert.equal(opts.data.groups.mts.items[0].value, "16518");
  assert.equal(JSON.stringify(opts).includes("keepOut"), false);
});

// 按文档方式在独立 vm 上下文加载 render-client.js，确保文档给的加载器与实际运行一致。
const renderClientSrc = readFileSync(join(__dirname, "..", "scripts", "render-client.js"), "utf8");
const createRenderClient = vm.runInNewContext(renderClientSrc + "\ncreateRenderClient", {
  URL, URLSearchParams, renderApi,
});

// 构造不依赖真实浏览器的 tab / CDP / browser 模拟对象，记录标签页创建与关闭次数。
function makeMockBrowser(behavior = {}) {
  const state = {created: [], closed: 0};
  const browser = {
    tabs: {
      new: async () => {
        let currentUrl = "about:blank";
        let currentText = "";
        const helper = {
          goto: async url => {
            state.lastRequestedUrl = url;
            if (behavior.onGoto) behavior.onGoto(url);
            currentUrl = behavior.redirectUrl || url;
            currentText = behavior.bodyText !== undefined
              ? behavior.bodyText
              : JSON.stringify(behavior.payload || {errno: 0, data: []});
            if (behavior.gotoThrowsAfterLoad) throw new Error("Timed out after 3000ms waiting for CDP command Page.navigate");
          },
          url: async () => currentUrl,
          playwright: {
            locator: sel => ({
              evaluate: async (fn, arg) => {
                assert.equal(sel, "body");
                return fn({textContent: currentText}, arg);
              },
            }),
          },
          close: async () => { state.closed += 1; },
        };
        state.created.push(helper);
        return helper;
      },
    },
  };
  return {browser, state};
}

test("render-client 路径 A 在主世界执行 fetch 并返回数值 state 与白名单投影", async () => {
  const cdpCalls = [];
  const cdpObj = {
    send: async (method, params, opts) => {
      cdpCalls.push({method, params, opts});
      const value = await runInPage(params.expression, {
        fetchImpl: async () => jsonResponse({
          errno: 0,
          data: {_id: "R1", state: 2, traceResult: [{traceId: "t1", remote: "10.0.0.1:1", index: 0, ideaId: "101", placeId: "100", cuid: "SECRET_C", userId: "u"}]},
        }),
      });
      return {result: {type: "object", value}};
    },
  };
  const tab = {capabilities: {get: async () => cdpObj}};
  const {browser, state} = makeMockBrowser();
  const client = createRenderClient({tab, browser, vm});
  await client.ready;

  const res = await client.callApi({url: renderApi.taskDetailUrl({id: "R1", now: 1}), mode: "task-detail", args: {rowExpected: {ideaId: "101", placeId: "100"}}});
  assert.equal(res.ok, true);
  assert.equal(res.data.task.state, 2);
  assert.equal(typeof res.data.task.state, "number");
  assert.equal(cdpCalls[0].method, "Runtime.evaluate");
  assert.equal(cdpCalls[0].params.awaitPromise, true);
  assert.equal(cdpCalls[0].params.returnByValue, true);
  assert.equal(JSON.stringify(res).includes("SECRET_C"), false);
  assert.equal(state.created.length, 0, "CDP 可用时不应打开辅助标签页");
  await client.close();
});

test("render-client 路径 B 复用单个自有辅助页、分片读取大 JSON、容忍导航超时并在 close 时收尾", async () => {
  const bigPadding = "P".repeat(350000);
  const detailPayload = {
    errno: 0,
    data: {
      _id: "R9", state: 2, creator: "me", padding: bigPadding,
      traceResult: [{traceId: "t9", remote: "10.0.0.9:8001", index: 0, ideaId: "101", placeId: "100", mtId: "16518"}],
    },
  };
  const detailBody = JSON.stringify(detailPayload);
  assert.ok(detailBody.length > 300000);

  // 初始化 get("cdp") 抛错模拟 Full CDP 未开启。
  const tab = {capabilities: {get: async () => { throw new Error("Full CDP access is disabled in browser config."); }}};
  // goto 已加载目标 JSON 但抛导航超时：客户端核对当前 URL 和正文后应正常返回，且只开一个辅助页。
  const {browser, state} = makeMockBrowser({bodyText: detailBody, gotoThrowsAfterLoad: true});

  const client = createRenderClient({tab, browser, vm});
  await client.ready;
  const r1 = await client.callApi({url: renderApi.taskDetailUrl({id: "R9", now: 1}), mode: "task-detail", args: {limit: 10}});
  const r2 = await client.callApi({url: renderApi.taskDetailUrl({id: "R9", now: 2}), mode: "task-detail", args: {limit: 10}});
  assert.equal(r1.ok, true);
  assert.equal(r2.ok, true);
  assert.equal(r1.data.task._id, "R9");
  assert.equal(r1.data.task.state, 2);
  assert.equal(JSON.stringify(r1).includes(bigPadding), false, "超大附加字段应在本地裁剪中丢弃");
  assert.equal(state.created.length, 1, "两次 GET 应复用同一个自有辅助标签页");

  // CDP 未开启时 POST 在客户端本地就判定确定未发送，不进入辅助页也不重发。
  const post = await client.callApi({method: "POST", url: "/api/trace-task?t=1", body: {fields: {state: 0}}, mode: "errno"});
  assert.equal(post.ok, false);
  assert.equal(post.stage, "post-needs-ui-or-cdp");
  assert.equal(state.created.length, 1);

  await client.close();
  await client.close();
  assert.equal(state.closed, 1, "close 幂等且只关闭自己创建的辅助页");
});

test("render-client 辅助页跳转到 SSO 或返回非 JSON 时只报安全摘要，不回传登录链接参数", async () => {
  const {browser} = makeMockBrowser({redirectUrl: "https://sso.example.com/login?token=SECRET_SSO_TICKET"});
  const client = createRenderClient({tab: null, browser, vm});
  const res = await client.callApi({url: "/api/trace-task?id=R1&t=1", mode: "task-detail"});
  assert.equal(res.ok, false);
  assert.equal(res.stage, "helper-url");
  assert.equal(res.actualOrigin, "https://sso.example.com");
  assert.equal(JSON.stringify(res).includes("SECRET_SSO_TICKET"), false);
  await client.close();

  // 匹配 API URL 但正文是 HTML 登录页时，不能解析成功或返回空 data。
  const {browser: htmlBrowser} = makeMockBrowser({bodyText: "<html><title>login</title></html>"});
  const htmlClient = createRenderClient({tab: null, browser: htmlBrowser, vm});
  const htmlRes = await htmlClient.callApi({url: "/api/trace-task?id=R1&t=1", mode: "task-detail"});
  assert.equal(htmlRes.ok, false);
  assert.equal(htmlRes.error, "non-json-response");
  assert.equal("data" in htmlRes, false);
  await htmlClient.close();
});

test("render-client 安全策略拒绝时禁止改用辅助页绕过", async () => {
  const cdpObj = {send: async () => { throw new Error("Browser Use rejected this action due to browser security policy. Reason: denied"); }};
  const tab = {capabilities: {get: async () => cdpObj}};
  const {browser, state} = makeMockBrowser();
  const client = createRenderClient({tab, browser, vm});
  await client.ready;

  for (const opts of [
    {url: "/api/trace-task?id=R1", mode: "task-detail"},
    {method: "POST", url: "/api/trace-task?t=1", body: {fields: {}}, mode: "errno"},
  ]) {
    const res = await client.callApi(opts);
    assert.equal(res.ok, false);
    assert.equal(res.stage, "security-denied");
  }
  assert.equal(state.created.length, 0, "安全拒绝后连一个辅助标签页都不应创建");
  await client.close();
});

test("render-client POST 超时不降级为可重提状态，单次 GET 抖动不永久关闭 CDP", async () => {
  let postAttempts = 0;
  let getCdpCalls = 0;
  const cdpObj = {
    send: async (_method, params) => {
      if (params.expression.includes('"method":"POST"')) {
        postAttempts += 1;
        throw Object.assign(new Error("Browser Use CDP command timed out"), {name: "CdpCommandTimeoutError"});
      }
      getCdpCalls += 1;
      if (getCdpCalls === 1) throw new Error("Temporary transport hiccup");
      const value = await runInPage(params.expression, {
        fetchImpl: async () => jsonResponse({errno: 0, info: {current: 1, total: 0}, data: []}),
      });
      return {result: {type: "object", value}};
    },
  };
  const tab = {capabilities: {get: async () => cdpObj}};
  const {browser, state} = makeMockBrowser();
  const client = createRenderClient({tab, browser, vm});
  await client.ready;

  // 第一次 GET 发生普通传输抖动：本次走辅助页成功，但 cdpCap 保留。
  const g1 = await client.callApi({url: renderApi.taskListUrl({page: 1, now: 1}), mode: "task-list"});
  assert.equal(g1.ok, true);
  assert.equal(state.created.length, 1);
  assert.equal(getCdpCalls, 1);

  // POST 超时返回 post-unknown，不开辅助页、不返回可重提的 post-needs-ui-or-cdp。
  const p1 = await client.callApi({method: "POST", url: "/api/trace-task?t=1", body: {fields: {ideaId: "101"}}, mode: "errno"});
  assert.equal(p1.ok, false);
  assert.equal(p1.stage, "post-unknown");
  assert.equal(postAttempts, 1);
  assert.equal(state.created.length, 1);

  // 下一次 GET 仍走 CDP 通道（证明单次 GET 抖动没有永久关掉 CDP）。
  const g2 = await client.callApi({url: renderApi.taskListUrl({page: 1, now: 2}), mode: "task-list"});
  assert.equal(g2.ok, true);
  assert.equal(getCdpCalls, 2);
  await client.close();
});

test("task-list 的 state 保持数值类型可直接严格等于 2", async () => {
  const expr = renderApi.buildFetchExpression({
    url: renderApi.taskListUrl({page: 1, now: 1}), mode: "task-list",
    args: {expected: {mode: "4"}, limit: 10},
  });
  const res = await projectLocal(expr, {
    errno: 0, info: {current: 1, total: 1},
    data: [{_id: "R1", mode: 4, pattern: "2", state: 2}],
  });
  assert.equal(res.data.matches[0].state, 2);
  assert.equal(res.data.matches[0].state === 2, true);
});

test("公共通道文档里的加载器示例原样可执行", async () => {
  // 直接抽取 render-tool-api.md 中的初始化代码块运行，防止脚本签名变化后文档示例悄悄过期。
  const doc = readFileSync(join(__dirname, "..", "references", "render-tool-api.md"), "utf8");
  const loaderBlock = [...doc.matchAll(/```js\n([\s\S]*?)```/g)]
    .map(m => m[1])
    .find(code => code.includes("createRenderClient") && code.includes("var callApi"));
  assert.ok(loaderBlock, "未找到公共通道加载器代码块");

  const skillDir = join(__dirname, "..");
  const {browser, state} = makeMockBrowser({payload: {errno: 0, data: {name: "me", userName: "me"}}});
  const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
  // 按文档说明把 "<SKILL_DIR>" 占位符替换为实际目录后原样执行。
  const runnableCode = loaderBlock.replaceAll('"<SKILL_DIR>"', JSON.stringify(skillDir));
  const runDocLoader = new AsyncFunction("tab", "browser", runnableCode + "\nreturn {callApi, renderApi};");
  const loaded = await runDocLoader({capabilities: {get: async () => { throw new Error("Full CDP access is disabled in browser config."); }}}, browser);
  const res = await loaded.callApi({url: "/api/user-info?t=1", mode: "user-info"});
  assert.equal(res.ok, true);
  assert.equal(res.data.name, "me");
  assert.equal(typeof loaded.renderApi.rowUrl, "function");
});
