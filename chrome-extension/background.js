const API_COLLECT_URL = "http://127.0.0.1:8000/collect";

function getErrorMessage(data, fallback) {
  if (!data) return fallback;

  if (typeof data.detail === "string") return data.detail;
  if (typeof data.message === "string") return data.message;

  if (Array.isArray(data.detail)) {
    return data.detail
      .map(item => item.msg || item.detail || JSON.stringify(item))
      .join("；");
  }

  return fallback;
}

chrome.bookmarks.onCreated.addListener(async (id, bookmark) => {
  if (!bookmark.url) return;

  try {
    const response = await fetch(API_COLLECT_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        url: bookmark.url,
        title: bookmark.title || ""
      })
    });

    let data = null;
    try {
      data = await response.json();
    } catch (_) {
      data = null;
    }

    if (!response.ok) {
      const message = getErrorMessage(data, `收集失敗（HTTP ${response.status}）`);
      console.error("收藏夾清道夫收集失敗：", message);
      return;
    }

    chrome.notifications.create({
      type: "basic",
      iconUrl: "",
      title: "跨平台收藏夾清道夫",
      message: "已自動交給清道夫 Agent 摘要！"
    });

    console.log("已自動交給清道夫 Agent 摘要！", data);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    console.error("收藏夾清道夫收集失敗：", message);
  }
});
