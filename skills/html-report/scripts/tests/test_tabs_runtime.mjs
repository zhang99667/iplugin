#!/usr/bin/env node

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";


const runtimeSource = readFileSync(
  new URL("../../assets/components/tabs/runtime.js", import.meta.url),
  "utf8",
);

const executable = runtimeSource
  .replace("/* HTML_REPORT_TABS_RUNTIME_START */", "")
  .replace("/* HTML_REPORT_TABS_RUNTIME_END */", "");


class FakeElement {
  constructor(options = {}) {
    this.tag = options.tag || "div";
    this.id = options.id || "";
    this.dataset = {};
    this.attributes = new Map(Object.entries(options.attributes || {}));
    this.classes = new Set(options.classes || []);
    this.hidden = false;
    this.tabIndex = 0;
    this.focusCount = 0;
    this.text = options.text || "";
    this.children = options.children || [];
    this.parent = null;
    this.handlers = new Map();
    for (const child of this.children) child.parent = this;
  }

  get textContent() {
    return this.text;
  }

  set textContent(value) {
    this.text = String(value);
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  closest(selector) {
    if (selector !== ".layout-with-toc") return null;
    let current = this;
    while (current) {
      if (current.classes.has("layout-with-toc")) return current;
      current = current.parent;
    }
    return null;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  querySelectorAll(selector) {
    const matches = [];
    const visit = node => {
      if (node.matches(selector)) matches.push(node);
      node.children.forEach(visit);
    };
    this.children.forEach(visit);
    return matches;
  }

  matches(selector) {
    if (selector === ".layout-with-toc") return this.classes.has("layout-with-toc");
    if (selector === '.report-tabs[data-tabs]') {
      return this.classes.has("report-tabs") && this.attributes.has("data-tabs");
    }
    if (selector === '[role="tab"]') return this.getAttribute("role") === "tab";
    if (selector === '[role="tabpanel"]') return this.getAttribute("role") === "tabpanel";
    if (selector === '.toc a[data-tabs-panel]') {
      return this.tag === "a" && this.attributes.has("data-tabs-panel");
    }
    if (selector === '.toc [data-tabs-label]') return this.attributes.has("data-tabs-label");
    return false;
  }

  addEventListener(type, handler) {
    const handlers = this.handlers.get(type) || [];
    handlers.push(handler);
    this.handlers.set(type, handlers);
  }

  classList = {
    add: name => this.classes.add(name),
    contains: name => this.classes.has(name),
  };

  click() {
    for (const handler of this.handlers.get("click") || []) handler({});
  }

  keydown(key) {
    for (const handler of this.handlers.get("keydown") || []) {
      handler({
        key,
        preventDefault() {},
      });
    }
  }

  focus() {
    this.focusCount += 1;
  }
}


function buildPage() {
  const label = new FakeElement({
    tag: "p",
    classes: ["toc-group"],
    attributes: { "data-tabs-label": "panel-video" },
    text: "视频广告",
  });
  const videoLink = new FakeElement({
    tag: "a",
    attributes: { href: "#video-summary", "data-tabs-panel": "panel-video" },
    text: "方案",
  });
  const liveLink = new FakeElement({
    tag: "a",
    attributes: { href: "#live-summary", "data-tabs-panel": "panel-live" },
    text: "方案",
  });
  const plainLink = new FakeElement({
    tag: "a",
    attributes: { href: "#shared" },
    text: "共用",
  });
  const toc = new FakeElement({
    tag: "nav",
    classes: ["toc"],
    children: [label, videoLink, liveLink, plainLink],
  });
  const videoTab = new FakeElement({
    tag: "button",
    id: "tab-video",
    classes: ["tab-label"],
    attributes: { role: "tab", "aria-selected": "true", "aria-controls": "panel-video" },
    text: "视频广告",
  });
  const liveTab = new FakeElement({
    tag: "button",
    id: "tab-live",
    classes: ["tab-label"],
    attributes: { role: "tab", "aria-selected": "false", "aria-controls": "panel-live" },
    text: "实况直播",
  });
  const videoPanel = new FakeElement({
    tag: "section",
    id: "panel-video",
    attributes: { role: "tabpanel" },
  });
  const livePanel = new FakeElement({
    tag: "section",
    id: "panel-live",
    attributes: { role: "tabpanel" },
  });
  const tabs = new FakeElement({
    tag: "section",
    classes: ["report-tabs"],
    attributes: { "data-tabs": "" },
    children: [videoTab, liveTab, videoPanel, livePanel],
  });
  const layout = new FakeElement({
    tag: "div",
    classes: ["layout-with-toc"],
    children: [toc, tabs],
  });
  const document = {
    querySelectorAll(selector) {
      return layout.querySelectorAll(selector);
    },
  };
  return { document, label, videoLink, liveLink, plainLink, videoTab, liveTab, videoPanel, livePanel, tabs };
}


const page = buildPage();
const document = page.document;
new Function("document", executable)(document);

assert.equal(page.tabs.classes.has("tabs-ready"), true);
assert.equal(page.videoPanel.hidden, false);
assert.equal(page.livePanel.hidden, true);
assert.equal(page.videoLink.hidden, false);
assert.equal(page.liveLink.hidden, true);
assert.equal(page.plainLink.hidden, false);
assert.equal(page.label.textContent, "视频广告");

page.liveTab.click();
assert.equal(page.liveTab.getAttribute("aria-selected"), "true");
assert.equal(page.videoPanel.hidden, true);
assert.equal(page.livePanel.hidden, false);
assert.equal(page.videoLink.hidden, true);
assert.equal(page.liveLink.hidden, false);
assert.equal(page.label.textContent, "实况直播");

page.liveTab.keydown("ArrowLeft");
assert.equal(page.videoTab.getAttribute("aria-selected"), "true");
assert.equal(page.videoTab.focusCount, 1);
assert.equal(page.liveLink.hidden, true);

page.liveLink.click();
assert.equal(page.liveTab.getAttribute("aria-selected"), "true");
assert.equal(page.livePanel.hidden, false);

console.log("PASS tabs runtime");
