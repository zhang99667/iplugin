// 仅解读已确认是当前完整快照的 updateStubMap。缺少依据时不能把“未知”当作“没连”。
function stubState(snapshot, device, targetId) {
  const identifiers = [device?.cuid, device?.baiduid].filter(value => value != null && value !== "");
  const isId = value => typeof value === "string" && value.trim() !== "" && value.trim() === value;
  if (!identifiers.length || !identifiers.every(isId) || !isId(targetId) ||
      !snapshot || Object.prototype.toString.call(snapshot) !== "[object Object]") {
    return {status: "unknown"};
  }

  let count = 0;
  let targetConnected = false;
  for (const [responseId, devices] of Object.entries(snapshot)) {
    // 任一行无法解析都可能隐藏同设备的其他桩。禁止根据不完整计数决定断开。
    if (!isId(responseId) || !Array.isArray(devices) || !devices.every(isId)) {
      return {status: "unknown"};
    }
    // 一个返回可能同时包含设备的两个标识，按渲染返回去重而非按标识计数。
    if (devices.some(value => identifiers.includes(value))) {
      count += 1;
      if (responseId === targetId) targetConnected = true;
    }
  }
  // 调用者只能看到数量和目标是否已连，不能据此推断用户已授权清理其他桩。
  return {status: "known", count, targetConnected};
}
