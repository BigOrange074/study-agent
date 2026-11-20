import { getHealth } from "./api.js";

const status = document.querySelector("#status");
try {
  const result = await getHealth();
  status.textContent = result.database === "ok" ? "后端和数据库连接正常" : "数据库连接异常";
} catch (error) {
  status.textContent = "无法连接后端，请检查服务是否启动。";
  console.error(error);
}
