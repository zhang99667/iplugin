// 离线回归只加载本地页内函数和虚构数据，不提供网络、浏览器会话或真实设备。
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

// 模拟同一页面函数的局部作用域，直接运行交付的脚本，避免测试和脚本各维护一份实现。
const source = ["nativeads", "check-ad", "stub-state"]
  .map(name => readFileSync(join(__dirname, "..", "scripts", `${name}.js`), "utf8"))
  .join("\n");
const {nativeAds, checkAd, stubState} = vm.runInNewContext(
  `(() => { ${source}\nreturn {nativeAds, checkAd, stubState}; })()`, {URL, URLSearchParams},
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
