'use strict';

const MENU_ID = 'adcheck-selection';

function createMenu() {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU_ID,
      title: '用广告法检测器检查选中文字',
      contexts: ['selection']
    });
  });
}

chrome.runtime.onInstalled.addListener(createMenu);
chrome.runtime.onStartup.addListener(createMenu);

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU_ID || !tab || tab.id == null) return;
  const text = (info.selectionText || '').trim();
  if (!text) return;
  chrome.tabs.sendMessage(
    tab.id,
    { type: 'ADCHECK_CHECK_TEXT', text: text, source: 'context-menu' },
    () => {
      // 页面未注入时给出提示，而不是静默失败
      if (chrome.runtime.lastError) {
        chrome.action.setBadgeText({ tabId: tab.id, text: '↻' });
        chrome.action.setBadgeBackgroundColor({ tabId: tab.id, color: '#b91c1c' });
        chrome.action.setTitle({ tabId: tab.id, title: '请刷新当前网页后重试（扩展更新后需刷新）' });
      }
    }
  );
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === 'loading') {
    chrome.action.setBadgeText({ tabId: tabId, text: '' }, () => void chrome.runtime.lastError);
  }
});