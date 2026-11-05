/* HTML_REPORT_TABS_RUNTIME_START */
(() => {
  const panelIdOf = tab => tab.getAttribute('aria-controls') || '';

  // 目录筛选挂在标签页上：只有写了 data-tabs-panel 的链接才跟随当前页，普通目录保持原样。
  const scopeRoot = component => component.closest('.layout-with-toc') || document;
  const ownedLinks = (component, panelIds) => Array.from(
    scopeRoot(component).querySelectorAll('.toc a[data-tabs-panel]')
  ).filter(link => panelIds.has(link.getAttribute('data-tabs-panel') || ''));
  const ownedLabels = (component, panelIds) => Array.from(
    scopeRoot(component).querySelectorAll('.toc [data-tabs-label]')
  ).filter(label => panelIds.has(label.getAttribute('data-tabs-label') || ''));

  document.querySelectorAll('.report-tabs[data-tabs]').forEach(component => {
    if (component.dataset.tabsReady === 'true') return;
    const tabs = Array.from(component.querySelectorAll('[role="tab"]'));
    if (!tabs.length) return;
    component.dataset.tabsReady = 'true';
    const panelIds = new Set(tabs.map(panelIdOf));

    const activate = (nextTab, focusTab = false) => {
      const selectedId = panelIdOf(nextTab);
      tabs.forEach(tab => {
        const selected = tab === nextTab;
        const controlledId = panelIdOf(tab);
        // 用精确 id 比较定位面板，避免 file:// 环境依赖 CSS.escape 的浏览器实现版本。
        const panel = Array.from(component.querySelectorAll('[role="tabpanel"]'))
          .find(item => item.id === controlledId);
        tab.setAttribute('aria-selected', String(selected));
        tab.tabIndex = selected ? 0 : -1;
        if (panel) panel.hidden = !selected;
      });
      ownedLinks(component, panelIds).forEach(link => {
        link.hidden = (link.getAttribute('data-tabs-panel') || '') !== selectedId;
      });
      const selectedLabel = (nextTab.textContent || '').trim();
      ownedLabels(component, panelIds).forEach(label => {
        if (selectedLabel) label.textContent = selectedLabel;
      });
      if (focusTab) nextTab.focus();
    };

    const initial = tabs.find(tab => tab.getAttribute('aria-selected') === 'true') || tabs[0];
    activate(initial);
    component.classList.add('tabs-ready');

    tabs.forEach((tab, index) => {
      tab.addEventListener('click', () => activate(tab));
      tab.addEventListener('keydown', event => {
        let nextIndex = index;
        if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length;
        else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') nextIndex = 0;
        else if (event.key === 'End') nextIndex = tabs.length - 1;
        else return;
        event.preventDefault();
        activate(tabs[nextIndex], true);
      });
    });

    // 点到另一页的目录锚点时先切页，锚点跳转仍交给浏览器。
    ownedLinks(component, panelIds).forEach(link => {
      link.addEventListener('click', () => {
        const panelId = link.getAttribute('data-tabs-panel') || '';
        const tab = tabs.find(item => panelIdOf(item) === panelId);
        if (tab && tab.getAttribute('aria-selected') !== 'true') activate(tab);
      });
    });
  });
})();
/* HTML_REPORT_TABS_RUNTIME_END */
